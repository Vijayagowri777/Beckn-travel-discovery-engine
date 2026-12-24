import asyncio
import uuid
import logging
import time

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError
from pymongo.errors import PyMongoError

from app.core.config import settings
from app.core.database import get_db
from app.repositories.transport_snapshots import TransportSnapshotRepository
from app.schemas.search import SearchQuery
from app.services import discovery
from app.services.journeys import JOURNEY_HEADER, parse_journey_id, record_search
from app.services.search_cache import SearchResult, search_cache, search_cache_key
from app.services.search_session import (
    collect,
    distinct_response_provider_ids,
    end_session,
    expected_provider_ids,
    set_expected_provider_ids,
    start_session,
    summarize_providers,
    valid_callbacks,
)
from protocol.contracts import ProtocolError, validate_message, require_ack
from protocol.signing import signed_post

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


@router.get("/search")
async def search(
    request: Request,
    origin: str = Query(default="", alias="from"),
    destination: str = Query(default="", alias="to"),
    date: str | None = None,
    travellers: int = Query(default=1),
    check_in: str | None = None,
    check_out: str | None = None,
    rooms: int | None = None,
    guests: int | None = None,
    experience_date: str | None = None,
    participants: int | None = None,
    tab: str = "travel",
):
    try:
        query = SearchQuery.model_validate({
            "from": origin,
            "to": destination,
            "date": date,
            "travellers": travellers,
            "check_in": check_in,
            "check_out": check_out,
            "rooms": rooms,
            "guests": guests,
            "experience_date": experience_date,
            "participants": participants,
            "tab": tab,
        })
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": list(err.get("loc", ())),
                    "msg": err.get("msg", "").removeprefix("Value error, "),
                    "type": err.get("type", "value_error"),
                }
                for err in error.errors()
            ],
        )

    started_at = time.monotonic()
    journey_id = parse_journey_id(request.headers.get(JOURNEY_HEADER))
    # A cached search still gets its own transaction ID, so bookings never share one.
    # Selecting an offer then sends its provider a search with this ID first.
    transaction_id = str(uuid.uuid4())
    key = search_cache_key(query)
    generation = search_cache.generation
    # The offer index replaces the short-lived result cache when it is on.
    result = None if discovery.index_enabled() else search_cache.get(key)
    cached = result is not None
    succeeded = False
    try:
        if result is None:
            if discovery.index_enabled():
                discovery.discovery_index.touch(key, query)
            if discovery.index_enabled() and discovery.has_index(query):
                result = await discovery.search_index(request.app, query, transaction_id)
            else:
                result = await _search_providers(request, query, transaction_id, started_at)
                if not discovery.index_enabled():
                    search_cache.put(key, result, generation)
        response = await _save_and_build_response(query, transaction_id, result, cached, journey_id)
        succeeded = True
        return response
    finally:
        record_search(
            journey_id,
            tab=query.tab,
            latency_ms=(time.monotonic() - started_at) * 1000,
            offers=len(result.transport) + len(result.stays) + len(result.experiences) if succeeded else 0,
            cached=cached,
            succeeded=succeeded,
        )


async def _search_providers(
    request: Request,
    query: SearchQuery,
    transaction_id: str,
    started_at: float,
) -> SearchResult:
    is_hotel = query.tab == "stays"
    is_experience = query.tab == "experiences"
    logger.info("search start transaction_id=%s", transaction_id)
    messages = [discovery.build_search(query, transaction_id)]
    feed = discovery.IndexFeed(query) if discovery.index_enabled() else None

    for message in messages:
        validate_message(message, "search")
    start_session(transaction_id, messages[0]["context"], on_reply=feed)
    try:
        for message in messages:
            response = await asyncio.wait_for(
                signed_post(
                    request.app.state.http_client, f"{settings.gateway_url}/search", message,
                    request.app.state.beckn_identity,
                ),
                max(0, settings.search_window_seconds - (time.monotonic() - started_at)),
            )
            logger.info(
                "gateway ACK transaction_id=%s status=%s body=%s elapsed_ms=%.1f",
                transaction_id,
                response.status_code,
                response.text,
                (time.monotonic() - started_at) * 1000,
            )
            require_ack(response)
            gateway_provider_ids = discovery.expected_providers(response)
            if gateway_provider_ids is None:
                continue  # any registered provider may answer until the time is up
            # Only configured trusted mock BPPs can be expected callback senders.
            for subscriber in gateway_provider_ids:
                request.app.state.beckn_identity.address(subscriber)
            set_expected_provider_ids(transaction_id, gateway_provider_ids)
            if feed is not None:
                discovery.learn_providers(query.tab, gateway_provider_ids)
                feed.expect(gateway_provider_ids)
    except asyncio.TimeoutError as error:
        end_session(transaction_id)
        raise HTTPException(status_code=504, detail="The search network did not respond in time. Please retry.") from error
    except (ProtocolError, ValueError) as error:
        end_session(transaction_id)
        raise HTTPException(status_code=502, detail="Gateway returned an invalid or rejected protocol response.") from error
    except httpx.RequestError as error:
        logger.error("gateway request failed transaction_id=%s error=%s", transaction_id, error)
        end_session(transaction_id)
        raise HTTPException(status_code=502, detail="Gateway is not reachable.")

    expected_ids = expected_provider_ids(transaction_id)
    responses = await collect(transaction_id, settings.search_window_seconds)
    valid_responses = valid_callbacks(responses, expected_ids)
    logger.info(
        "search session removed transaction_id=%s callbacks=%s elapsed_ms=%.1f",
        transaction_id,
        len(responses),
        (time.monotonic() - started_at) * 1000,
    )
    if messages and not valid_responses:
        raise HTTPException(
            status_code=504,
            detail="Search providers did not respond in time. Please retry.",
        )
    offers = discovery.normalize(query, valid_responses, expected_ids)
    provider_summary = summarize_providers(
        expected_ids or distinct_response_provider_ids(valid_responses), valid_responses,
    )
    return SearchResult(
        transport=offers if query.tab == "travel" else [],
        stays=offers if is_hotel else [],
        experiences=offers if is_experience else [],
        providers_expected=provider_summary.expected,
        providers_replied=provider_summary.responded,
        partial=provider_summary.partial,
    )


async def _save_and_build_response(
    query: SearchQuery,
    transaction_id: str,
    result: SearchResult,
    cached: bool,
    journey_id: str | None,
) -> dict:
    query_context = {
        "from": query.origin,
        "to": query.destination,
        "date": query.date.isoformat() if query.date else "",
        "travellers": query.travellers,
    }
    hotel_query = {
        "destination": query.destination,
        "check_in": query.check_in.isoformat() if query.check_in else "",
        "check_out": query.check_out.isoformat() if query.check_out else "",
        "rooms": query.rooms or 1,
        "guests": query.guests or query.travellers,
    }
    experience_query = {
        "destination": query.destination,
        "date": (query.experience_date or query.date).isoformat()
        if (query.experience_date or query.date) else "",
        "participants": query.participants or query.travellers,
    }
    if query.tab == "stays":
        snapshot_query, offers = hotel_query, result.stays
    elif query.tab == "experiences":
        snapshot_query, offers = experience_query, result.experiences
    else:
        snapshot_query, offers = query_context, result.transport
    try:
        await TransportSnapshotRepository(
            get_db(),
            settings.transport_snapshot_ttl_seconds,
        ).save_many(
            transaction_id=transaction_id,
            query=snapshot_query,
            offers=offers,
            journey_id=journey_id,
            asked=frozenset() if cached else result.asked,
        )
    except PyMongoError as error:
        logger.exception(
            "transport snapshot persistence failed transaction_id=%s",
            transaction_id,
        )
        raise HTTPException(
            status_code=503,
            detail="Search results could not be saved. Please retry.",
        ) from error
    return {
        "query": query_context,
        "counts": {
            "transport": len(result.transport),
            "stays": len(result.stays),
            "experiences": len(result.experiences),
        },
        "transport": result.transport,
        "stays": result.stays,
        "experiences": result.experiences,
        "transaction_id": transaction_id,
        "providers_expected": result.providers_expected,
        "providers_replied": result.providers_replied,
        "partial_results": result.partial,
        "cached": cached,
        "prices_checked_at": result.prices_checked_at.isoformat(),
    }
