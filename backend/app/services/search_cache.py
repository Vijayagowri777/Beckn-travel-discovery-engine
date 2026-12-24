"""Short-lived, in-process cache of complete search results.

Only discovery results are cached. Every selection still goes to the provider
for a fresh quote and availability check, so a cached price is never booked.
The cache belongs to one backend process and is safe to lose.
"""
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.schemas.search import SearchQuery


@dataclass(frozen=True)
class SearchResult:
    transport: list[dict[str, Any]]
    stays: list[dict[str, Any]]
    experiences: list[dict[str, Any]]
    providers_expected: int
    providers_replied: int
    partial: bool
    # Providers that got this search under its own transaction ID; None means all of them.
    asked: frozenset[str] | None = None
    prices_checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def search_cache_key(query: SearchQuery) -> tuple:
    """Every field that changes the offers, ignoring city case and spacing."""
    def city(value: str) -> str:
        return " ".join(value.split()).casefold()

    if query.tab == "stays":
        return (
            "stays", city(query.destination), query.check_in, query.check_out,
            query.rooms, query.guests,
        )
    if query.tab == "experiences":
        return ("experiences", city(query.destination), query.experience_date, query.participants)
    return ("travel", city(query.origin), city(query.destination), query.date, query.travellers)


class SearchCache:
    def __init__(
        self,
        ttl_seconds: float,
        max_entries: int = 500,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[tuple, tuple[float, SearchResult]] = OrderedDict()
        self.generation = 0

    def get(self, key: tuple) -> SearchResult | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        stored_at, result = entry
        if self._clock() - stored_at >= self._ttl_seconds:
            del self._entries[key]
            return None
        return result

    def put(self, key: tuple, result: SearchResult, generation: int) -> None:
        """Store a complete result.

        ``generation`` is the value read when the search started. If a booking
        cleared the cache since then, the result may show old availability.
        """
        if self._ttl_seconds <= 0 or result.partial or generation != self.generation:
            return
        self._entries.pop(key, None)
        self._entries[key] = (self._clock(), result)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        """Drop everything, because a booking or cancellation changed availability."""
        self._entries.clear()
        self.generation += 1


search_cache = SearchCache(settings.search_cache_ttl_seconds)
