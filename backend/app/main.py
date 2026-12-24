import asyncio
from contextlib import asynccontextmanager

import httpx
import logging
from fastapi import FastAPI

from app.core.database import close_mongo, connect_to_mongo, get_db, initialize_indexes
from app.core.config import settings
from app.services.discovery import index_enabled, refresh_forever
from protocol.signing import Identity
from protocol.contracts import prepare_discovery_validation, prepare_order_validation

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    prepare_discovery_validation()
    prepare_order_validation()
    connect_to_mongo()
    await initialize_indexes()
    # Servers close idle connections after 5 s, so drop ours earlier than that.
    app.state.http_client = httpx.AsyncClient(
        timeout=5, trust_env=False, limits=httpx.Limits(keepalive_expiry=2),
    )
    app.state.beckn_identity = Identity.load(settings.bap_id)
    refresher = asyncio.create_task(refresh_forever(app)) if index_enabled() else None
    yield
    if refresher:
        refresher.cancel()
    await app.state.http_client.aclose()
    await close_mongo()

app = FastAPI(title="Travel Discovery BAP",lifespan=lifespan)


from app.api.search import router as search_router
app.include_router(search_router)

from app.api import on_cancel, on_confirm, on_init, on_search, on_select, on_status
for callback in (on_search, on_select, on_init, on_confirm, on_status, on_cancel):
    # Beckn providers call back at bap_uri/on_search and so on.
    app.include_router(callback.router)
    # The address used by earlier versions of this project's providers.
    app.include_router(callback.router, prefix="/api", include_in_schema=False)

from app.api.selection import router as selection_router
app.include_router(selection_router)

from app.api.category_booking import router as category_booking_router
app.include_router(category_booking_router)

from app.api.transport import router as transport_router
app.include_router(transport_router)

from app.api.itineraries import router as itineraries_router
app.include_router(itineraries_router)

from app.api.bookings import router as bookings_router
app.include_router(bookings_router)

from app.api.trips import router as trips_router
app.include_router(trips_router)

from app.api.metrics import router as metrics_router
app.include_router(metrics_router)

from app.api.auth import router as auth_router
app.include_router(auth_router)


@app.get("/health")
async def health():
    await get_db().command("ping")
    return {"status":"ok","database":"connected"}
