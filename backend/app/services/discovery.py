"""Search that answers from the provider index and re-checks a few providers live.

The index is filled only by ordinary signed ``on_search`` replies, so providers
need no change. Re-checks go directly to each provider; refreshes go through
the gateway like any search.
"""
import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.schemas.search import SearchQuery
from app.services.beckn_builder import build_experience_search, build_hotel_search, build_transport_search
from app.services.discovery_index import DiscoveryIndex, IndexedOffer
from app.services.experience_normalizer import normalize_experience_callbacks
from app.services.hotel_normalizer import normalize_hotel_callbacks
from app.services.search_cache import SearchResult, search_cache_key
from app.services.search_session import (
    LATE_REPLY_SECONDS,
    collect,
    end_session,
    set_expected_provider_ids,
    start_session,
)
from app.services.transport_normalizer import normalize_transport_callbacks
from protocol.contracts import ProtocolError, require_ack, validate_message
from protocol.signing import signed_post

logger = logging.getLogger(__name__)

discovery_index = DiscoveryIndex(
    max_age_seconds=settings.index_max_age_seconds,
    default_change_rate=0.3 / settings.index_refresh_seconds,
)
# Providers the gateway chose for each kind of search, learned from its last answer.
_providers_by_tab: dict[str, list[str]] = {}


def index_enabled() -> bool:
    return settings.discovery_mode != "broadcast"


def build_search(query: SearchQuery, transaction_id: str) -> dict:
    if query.tab == "stays":
        return build_hotel_search(query, transaction_id)
    if query.tab == "experiences":
        return build_experience_search(query, transaction_id)
    return build_transport_search(query, transaction_id)


def normalize(query: SearchQuery, replies: list[dict], expected_ids: set[str]) -> list[dict[str, Any]]:
    if query.tab == "stays":
        return normalize_hotel_callbacks(replies, query.check_in, query.check_out, query.rooms, expected_ids)
    if query.tab == "experiences":
        return normalize_experience_callbacks(
            replies, query.experience_date, query.participants or query.travellers, expected_ids,
        )
    return normalize_transport_callbacks(replies, query.travellers, expected_ids)


class IndexFeed:
    """Puts one search's replies into the index and notes who replied in time."""

    def __init__(self, query: SearchQuery) -> None:
        self.query = query
        self.key = search_cache_key(query)
        self.replied: set[str] = set()

    def __call__(self, reply: dict, elapsed: float) -> None:
        provider = reply["context"]["bpp_id"]
        self.replied.add(provider)
        learn_replier(self.query.tab, provider)
        discovery_index.record_timing(provider, elapsed, settings.probe_window_seconds)
        if "error" in reply:
            return
        offers = normalize(self.query, [reply], {provider})
        discovery_index.record_reply(self.key, provider, [
            IndexedOffer(offer["id"], float(offer["_beckn"]["price"]["value"]), offer) for offer in offers
        ])

    def expect(self, providers: list[str]) -> None:
        """Note the providers that never reply."""
        def close() -> None:
            for provider in providers:
                if provider not in self.replied:
                    discovery_index.record_timing(provider, None, settings.probe_window_seconds)

        asyncio.get_running_loop().call_later(LATE_REPLY_SECONDS, close)


def learn_providers(tab: str, providers: list[str]) -> None:
    _providers_by_tab[tab] = list(providers)


def learn_replier(tab: str, provider: str) -> None:
    """A standard gateway does not say whom it asked, so remember who answers."""
    known = _providers_by_tab.setdefault(tab, [])
    if provider not in known:
        known.append(provider)


def expected_providers(response: httpx.Response) -> list[str] | None:
    """The providers our own gateway asked, or None from any other Beckn gateway."""
    header = response.headers.get("X-TDE-Expected-Providers")
    if header is None:
        return None
    providers = json.loads(header)
    if not isinstance(providers, list) or not providers:
        raise ProtocolError("Gateway selected no providers")
    return providers


def has_index(query: SearchQuery) -> bool:
    return bool(_providers_by_tab.get(query.tab) and discovery_index.entries(search_cache_key(query)))


async def search_index(app, query: SearchQuery, transaction_id: str) -> SearchResult:
    """Answer from the index, after re-checking the providers that are worth it."""
    key = search_cache_key(query)
    providers = _providers_by_tab[query.tab]
    chosen = (
        discovery_index.plan(key, providers, settings.probe_budget, settings.probe_threshold)
        if settings.discovery_mode == "hybrid" else []
    )
    started = time.monotonic()
    asked: frozenset[str] = frozenset()
    if chosen:
        asked = await _probe(app, query, transaction_id, chosen)
    return _build_result(query, providers, started, asked)


async def _probe(app, query: SearchQuery, transaction_id: str, providers: list[str]) -> frozenset[str]:
    """Ask these providers again; returns those that replied in time."""
    message = build_search(query, transaction_id)
    validate_message(message, "search")
    feed = IndexFeed(query)
    start_session(transaction_id, message["context"], on_reply=feed)
    set_expected_provider_ids(transaction_id, providers, discovery_index.worth_waiting_for(providers))
    feed.expect(providers)

    async def ask(provider: str) -> None:
        try:
            url = f"{app.state.beckn_identity.address(provider)}/search"
            require_ack(await signed_post(app.state.http_client, url, message, app.state.beckn_identity))
        except (httpx.RequestError, ProtocolError) as error:
            logger.warning("probe failed provider=%s reason=%s", provider, type(error).__name__)

    asks = asyncio.gather(*(ask(provider) for provider in providers))
    try:
        await collect(transaction_id, settings.probe_window_seconds)
    finally:
        asks.add_done_callback(lambda task: task.cancelled() or task.exception())
    return frozenset(feed.replied)


def _build_result(
    query: SearchQuery, providers: list[str], started: float, asked: frozenset[str],
) -> SearchResult:
    now, wall = time.monotonic(), datetime.now(timezone.utc)
    entries = discovery_index.entries(search_cache_key(query))
    offers = []
    for provider in providers:
        entry = entries.get(provider)
        for offer in entry.offers if entry else []:
            offers.append({
                **offer.data,
                "priceCheckedAt": (wall - timedelta(seconds=now - entry.checked_at)).isoformat(),
                "priceConfirmed": entry.checked_at >= started,
            })
    ages = [now - entry.checked_at for provider, entry in entries.items() if provider in providers]
    replied = len(ages)
    return SearchResult(
        transport=offers if query.tab == "travel" else [],
        stays=offers if query.tab == "stays" else [],
        experiences=offers if query.tab == "experiences" else [],
        providers_expected=len(providers),
        providers_replied=replied,
        partial=replied < len(providers),
        asked=asked,
        prices_checked_at=wall - timedelta(seconds=max(ages, default=0)),
    )


async def refresh(app, query: SearchQuery) -> None:
    """Ask every provider for one search's offers. Replies arrive on their own time."""
    transaction_id = str(uuid.uuid4())
    message = build_search(query, transaction_id)
    feed = IndexFeed(query)
    start_session(transaction_id, message["context"], on_reply=feed)
    try:
        response = await signed_post(
            app.state.http_client, f"{settings.gateway_url}/search", message, app.state.beckn_identity,
        )
        require_ack(response)
        providers = expected_providers(response)
        if providers is not None:
            learn_providers(query.tab, providers)
            set_expected_provider_ids(transaction_id, providers)
            feed.expect(providers)
    except (httpx.RequestError, ProtocolError, ValueError) as error:
        logger.warning("index refresh failed reason=%s", type(error).__name__)
    finally:
        end_session(transaction_id)


async def refresh_forever(app) -> None:
    """Refresh the searches travellers made recently, spread over each interval."""
    while True:
        interval = settings.index_refresh_seconds
        due = discovery_index.recent_queries(10 * interval)
        for _, query in due:
            await asyncio.gather(refresh(app, query), asyncio.sleep(interval / len(due)))
        if not due:
            await asyncio.sleep(1)
