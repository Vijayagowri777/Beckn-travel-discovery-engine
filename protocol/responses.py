"""HTTP answer to a request that failed validation or authentication (BECKN-006)."""
from fastapi.responses import JSONResponse

from protocol.contracts import ack
from protocol.signing import GatewaySignatureError, SignatureError


def reject(error, message, identity):
    if not isinstance(error, SignatureError):
        return JSONResponse(ack(message), status_code=400)
    header = "Proxy-Authenticate" if isinstance(error, GatewaySignatureError) else "WWW-Authenticate"
    challenge = f'Signature realm="{identity.subscriber}",headers="(created) (expires) digest"'
    return JSONResponse(ack(message), status_code=401, headers={header: challenge})
