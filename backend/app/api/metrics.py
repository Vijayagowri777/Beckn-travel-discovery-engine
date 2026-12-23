from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.errors import PyMongoError

from app.core.config import settings
from app.core.database import get_db
from app.dependencies.auth import get_current_user
from app.repositories.journeys import JourneyRepository
from app.services.journeys import summarize_journeys

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


@router.get("/journeys")
async def journey_metrics(
    days: int = Query(default=30, ge=1, le=90),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Totals only: search-to-booking completion and live search times."""
    now = datetime.now(timezone.utc)
    try:
        journeys, attempts = await JourneyRepository(
            get_db(), settings.journey_retention_days
        ).since(now - timedelta(days=days))
    except PyMongoError as error:
        raise HTTPException(status_code=503, detail="Journey metrics are temporarily unavailable.") from error
    return {
        "days": days,
        "idle_minutes": settings.journey_idle_minutes,
        **summarize_journeys(
            journeys, attempts, now=now, idle=timedelta(minutes=settings.journey_idle_minutes)
        ),
    }
