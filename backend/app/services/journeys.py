"""Journey completion: how many visits that searched ended in a confirmed booking.

The browser sends one random journey ID per visit. The search step is recorded
here; select, init and confirm are read from the booking records themselves, so
the browser cannot claim a step that the providers did not confirm.
"""
import asyncio
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.core.database import get_db
from app.repositories.journeys import JourneyRepository

logger = logging.getLogger(__name__)

JOURNEY_HEADER = "X-Journey-Id"
COMPLETION_TARGET_PERCENT = 70
SEARCH_TARGET_MS = 3000
STEPS = ("search", "view_results", "select", "init", "confirm")

_JOURNEY_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_pending_writes: set[asyncio.Task] = set()


def parse_journey_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    return value if _JOURNEY_ID.fullmatch(value) else None


def record_search(
    journey_id: str | None,
    *,
    tab: str,
    latency_ms: float,
    offers: int,
    cached: bool,
    succeeded: bool,
) -> None:
    """Save the search step in the background so tracking never slows a search."""
    if journey_id is None:
        return

    async def write() -> None:
        try:
            await JourneyRepository(get_db(), settings.journey_retention_days).record_search(
                journey_id=journey_id,
                search={
                    "tab": tab,
                    "latencyMs": round(latency_ms, 1),
                    "offers": offers,
                    "cached": cached,
                    "succeeded": succeeded,
                },
            )
        except Exception:
            logger.exception("journey search step was not saved")

    task = asyncio.create_task(write())
    _pending_writes.add(task)
    task.add_done_callback(_pending_writes.discard)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _attempt_step(attempt: dict[str, Any]) -> int:
    if attempt.get("confirmState") == "CONFIRMED":  # stays CONFIRMED after a later cancellation
        return STEPS.index("confirm")
    if attempt.get("initState") == "INITIALIZED":
        return STEPS.index("init")
    if attempt.get("state") in {"SELECTED", "INITIALIZED"}:
        return STEPS.index("select")
    return STEPS.index("view_results")


def _percent(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def summarize_journeys(
    journeys: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    *,
    now: datetime,
    idle: timedelta,
) -> dict[str, Any]:
    """Build the funnel. Journeys still active are counted apart, not as abandoned."""
    by_journey: dict[str, list[dict[str, Any]]] = {}
    for attempt in attempts:
        by_journey.setdefault(attempt["journeyId"], []).append(attempt)

    reached = [0] * len(STEPS)
    completed = in_progress = 0
    searches: list[dict[str, Any]] = []
    for journey in journeys:
        journey_attempts = by_journey.get(journey["journeyId"], [])
        journey_searches = journey.get("searches", [])
        searches.extend(journey_searches)
        furthest = max(
            [int(any(search["offers"] > 0 for search in journey_searches))]
            + [_attempt_step(attempt) for attempt in journey_attempts]
        )
        last_activity = max(
            _utc(record["updatedAt"]) for record in [journey, *journey_attempts]
        )
        if furthest == STEPS.index("confirm"):
            completed += 1
        elif now - last_activity < idle:
            in_progress += 1
            continue
        for step in range(furthest + 1):
            reached[step] += 1

    finished = reached[0]
    rate = _percent(completed, finished)
    latencies = sorted(search["latencyMs"] for search in searches)
    return {
        "target_percent": COMPLETION_TARGET_PERCENT,
        "completion_rate_percent": rate,
        "target_met": None if rate is None else completed * 100 > COMPLETION_TARGET_PERCENT * finished,
        "journeys_finished": finished,
        "journeys_completed": completed,
        "journeys_in_progress": in_progress,
        "steps": [
            {"step": step, "journeys": count, "percent": _percent(count, finished)}
            for step, count in zip(STEPS, reached)
        ],
        "search": {
            "target_ms": SEARCH_TARGET_MS,
            "searches": len(searches),
            "failed": sum(not search["succeeded"] for search in searches),
            "from_cache": sum(search["cached"] for search in searches),
            "p95_ms": latencies[math.ceil(len(latencies) * 0.95) - 1] if latencies else None,
            "under_target_percent": _percent(
                sum(latency < SEARCH_TARGET_MS for latency in latencies), len(latencies)
            ),
        },
    }
