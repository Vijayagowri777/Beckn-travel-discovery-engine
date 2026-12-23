from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

MAX_SEARCHES_PER_JOURNEY = 100


class JourneyRepository:
    """Anonymous search journeys. No name, email or user ID is stored here."""

    def __init__(self, database: AsyncDatabase, retention_days: int) -> None:
        self._journeys: AsyncCollection[dict[str, Any]] = database["userJourneys"]
        self._attempts: AsyncCollection[dict[str, Any]] = database["transport_selection_attempts"]
        self._retention_days = retention_days

    async def ensure_indexes(self) -> None:
        await self._journeys.create_index(
            [("journeyId", ASCENDING)], unique=True, name="user_journeys_id_unique",
        )
        await self._journeys.create_index(
            [("createdAt", ASCENDING)],
            expireAfterSeconds=self._retention_days * 86400,
            name="user_journeys_retention",
        )
        await self._attempts.create_index(
            [("journeyId", ASCENDING)],
            partialFilterExpression={"journeyId": {"$type": "string"}},
            name="transport_selection_journey",
        )

    async def record_search(self, *, journey_id: str, search: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        update = {
            "$setOnInsert": {"createdAt": now},
            "$set": {"updatedAt": now},
            "$push": {"searches": {"$each": [{**search, "at": now}], "$slice": -MAX_SEARCHES_PER_JOURNEY}},
        }
        try:
            await self._journeys.update_one({"journeyId": journey_id}, update, upsert=True)
        except DuplicateKeyError:
            # The results page starts three searches at once; another one created it first.
            await self._journeys.update_one({"journeyId": journey_id}, update)

    async def since(self, start: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        journeys = await self._journeys.find({"createdAt": {"$gte": start}}).to_list(length=None)
        attempts = await self._attempts.find(
            {"journeyId": {"$in": [journey["journeyId"] for journey in journeys]}},
            {"journeyId": 1, "state": 1, "initState": 1, "confirmState": 1, "updatedAt": 1},
        ).to_list(length=None)
        return journeys, attempts
