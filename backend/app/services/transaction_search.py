"""Keep one Beckn transaction ID from search to confirm.

An offer shown from the cache or the offer index was found under an earlier
transaction ID. Its provider has not seen the current one, so it gets a signed
search with this ID just before the select.
"""
import asyncio
import logging
from typing import Any

from pydantic import ValidationError

from app.core.config import settings
from app.schemas.search import SearchQuery
from app.services.discovery import build_search
from app.services.selection_session import discard, start
from protocol.contracts import ProtocolError, require_ack, validate_message
from protocol.signing import signed_post

logger = logging.getLogger(__name__)


def _search_query(kind: str, query: dict[str, Any]) -> SearchQuery:
    if kind == "hotel":
        return SearchQuery.model_validate({
            "tab": "stays", "to": query["destination"], "check_in": query["check_in"],
            "check_out": query["check_out"], "rooms": query["rooms"], "guests": query["guests"],
        })
    if kind == "experience":
        return SearchQuery.model_validate({
            "tab": "experiences", "to": query["destination"], "experience_date": query["date"],
            "participants": query["participants"],
        })
    return SearchQuery.model_validate({
        "from": query["from"], "to": query["to"], "date": query["date"], "travellers": query["travellers"],
    })


async def open_transaction(app, *, kind: str, snapshot: dict[str, Any], provider_uri: str) -> None:
    """Search this provider under the snapshot's transaction ID, unless it was already asked."""
    if snapshot.get("provider_searched", True):
        return
    transaction_id = snapshot["transaction_id"]
    try:
        query = _search_query(kind, snapshot["query"])
    except ValidationError as error:  # for example, the travel date has passed since
        raise ProtocolError("This search is no longer valid") from error
    message = build_search(query, transaction_id)
    validate_message(message, "search")
    message_id = message["context"]["message_id"]
    reply = start(transaction_id, message_id)
    try:
        response = await signed_post(app.state.http_client, provider_uri + "/search", message, app.state.beckn_identity)
        require_ack(response)
        await asyncio.wait_for(reply, settings.search_timeout_seconds)
    except asyncio.TimeoutError:
        # The provider has the search. The select that follows checks price and stock itself.
        logger.warning("no on_search before select transaction_id=%s", transaction_id)
    finally:
        discard(transaction_id, message_id)
