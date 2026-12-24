import logging
import time

from fastapi import APIRouter, Request
from protocol.contracts import ProtocolError, ack, validate_message
from protocol.responses import reject
import json

from app.services.search_session import add_response, session_elapsed
from app.services.selection_session import finish

router = APIRouter()
logger = logging.getLogger(__name__)

@router.post("/on_search")
async def on_search(request: Request):
    received_at = time.monotonic()
    try:
        body = await request.body()
        payload = json.loads(body)
        validate_message(payload, "on_search")
        identity = request.app.state.beckn_identity
        identity.verify(body, request.headers, payload["context"]["bpp_id"])
        identity.check_address(payload["context"]["bpp_id"], payload["context"]["bpp_uri"])
    except (ProtocolError, ValueError, TypeError, AttributeError, KeyError) as error:
        return reject(error, "Invalid, untrusted or expired callback", request.app.state.beckn_identity)
    transaction_id = payload["context"]["transaction_id"]
    if finish(transaction_id, payload["context"]["message_id"], payload):
        return ack()  # answers the search sent just before a select
    accepted = add_response(transaction_id,payload)
    status = "ACK" if accepted else "NACK"
    elapsed = session_elapsed(transaction_id)
    body = ack(None if accepted else "Unknown, mismatched, duplicate or closed request cycle")
    logger.info(
        "callback %s transaction_id=%s elapsed_ms=%s body=%s",
        "accepted" if accepted else "rejected",
        transaction_id,
        f"{elapsed * 1000:.1f}" if elapsed is not None else "late",
        body,
    )

    return body
