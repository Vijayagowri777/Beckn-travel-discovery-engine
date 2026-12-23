"""Provider-level index of offers, and the rule that picks which providers to re-check.

This is the FreshProbe method. The module does no input or output, so the
running backend and the simulator used in our experiments use
exactly the same code.

For a search ``key`` the index holds the last offers each provider returned.
Before answering, ``plan`` scores each provider by the expected benefit of
asking it again now:

    benefit = P(replies) x sum over its offers of rank weight x P(price changed)

and picks the highest scores within a fixed budget. A late reply cannot help the
current search but still refreshes the index for the next one, so the search
only waits for providers that usually reply in time.
"""
import math
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, NamedTuple


class IndexedOffer(NamedTuple):
    id: str
    price: float
    data: Any


@dataclass
class Entry:
    checked_at: float
    offers: list[IndexedOffer]
    known_changed: bool = False


@dataclass
class ProviderStats:
    change_rate: float
    # Accumulated evidence about change_rate; larger means smaller steps.
    evidence: float = 1.0
    # Counts of replies in time, late and never, starting from a weak prior.
    in_time: float = 1.0
    late: float = 0.5
    lost: float = 0.5

    @property
    def in_time_odds(self) -> float:
        return self.in_time / (self.in_time + self.late + self.lost)

    @property
    def reply_odds(self) -> float:
        return (self.in_time + self.late) / (self.in_time + self.late + self.lost)


@dataclass
class _Key:
    entries: dict[str, Entry] = field(default_factory=dict)
    searched_at: float = -math.inf
    query: Any = None


def change_probability(rate: float, age: float) -> float:
    """P(at least one change in ``age`` seconds) for Poisson changes."""
    return -math.expm1(-rate * max(age, 0.0))


def rank_weight(rank: int) -> float:
    """Travellers look at the cheapest offers first; rank 0 is the cheapest."""
    return 1 / (rank + 1)


class DiscoveryIndex:
    MAX_EVIDENCE = 200.0  # keeps adapting when a provider's behaviour changes
    REPLY_MEMORY = 50.0
    WAIT_ODDS = 0.5  # a search waits only for providers at least this likely to reply in time

    def __init__(
        self,
        max_age_seconds: float = 900,
        default_change_rate: float = 1 / 600,
        max_keys: int = 500,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_age = max_age_seconds
        self._default_rate = default_change_rate
        self._max_keys = max_keys
        self._clock = clock
        self._keys: OrderedDict[tuple, _Key] = OrderedDict()
        self._stats: dict[str, ProviderStats] = {}

    def stats(self, provider: str) -> ProviderStats:
        return self._stats.setdefault(provider, ProviderStats(self._default_rate))

    def entries(self, key: tuple) -> dict[str, Entry]:
        """Usable entries, by provider."""
        known = self._keys.get(key)
        if known is None:
            return {}
        oldest = self._clock() - self._max_age
        return {provider: entry for provider, entry in known.entries.items() if entry.checked_at >= oldest}

    def touch(self, key: tuple, query: Any) -> None:
        """Note that travellers are searching for ``key``, so it is kept fresh."""
        known = self._keys.setdefault(key, _Key())
        known.searched_at, known.query = self._clock(), query
        self._keys.move_to_end(key)
        while len(self._keys) > self._max_keys:
            self._keys.popitem(last=False)

    def recent_queries(self, within_seconds: float) -> list[tuple[tuple, Any]]:
        since = self._clock() - within_seconds
        return [(key, known.query) for key, known in self._keys.items() if known.searched_at >= since]

    def record_reply(self, key: tuple, provider: str, offers: Iterable[IndexedOffer]) -> None:
        now = self._clock()
        offers = list(offers)
        entries = self._keys.setdefault(key, _Key()).entries
        previous = entries.get(provider)
        if previous is not None and not previous.known_changed:
            prices = {offer.id: offer.price for offer in offers}
            for old in previous.offers:
                if old.id in prices:
                    self._learn_rate(provider, now - previous.checked_at, prices[old.id] != old.price)
        entries[provider] = Entry(now, offers)

    def record_timing(self, provider: str, delay: float | None, window: float) -> None:
        """Note how long a reply took; ``None`` means it never came."""
        stats = self.stats(provider)
        if delay is None:
            stats.lost += 1
        elif delay <= window:
            stats.in_time += 1
        else:
            stats.late += 1
        keep = self.REPLY_MEMORY / (stats.in_time + stats.late + stats.lost)
        if keep < 1:
            stats.in_time *= keep
            stats.late *= keep
            stats.lost *= keep

    def mark_changed(self, provider: str) -> None:
        """A booking or cancellation changed this provider's stock, so its offers need checking."""
        for known in self._keys.values():
            if provider in known.entries:
                known.entries[provider].known_changed = True

    def _learn_rate(self, provider: str, gap: float, changed: bool) -> None:
        """One recursive maximum-likelihood step on log(change rate).

        A check only shows whether the price differs, not how often it changed,
        so the likelihood of "changed" is 1 - exp(-rate x gap).
        """
        if gap <= 0:
            return
        stats = self.stats(provider)
        x = min(stats.change_rate * gap, 50.0)
        odds = x / math.expm1(x) if x > 1e-9 else 1.0
        score = odds if changed else -x
        stats.evidence = min(stats.evidence + x * odds, self.MAX_EVIDENCE)
        stats.change_rate *= math.exp(max(-1.0, min(1.0, score / stats.evidence)))

    def benefits(self, key: tuple, providers: Iterable[str]) -> dict[str, float]:
        now = self._clock()
        entries = self.entries(key)
        ranked = sorted(
            (offer.price, provider) for provider, entry in entries.items() for offer in entry.offers
        )
        exposure: dict[str, float] = {}
        for rank, (_, provider) in enumerate(ranked):
            exposure[provider] = exposure.get(provider, 0.0) + rank_weight(rank)
        benefits = {}
        for provider in providers:
            stats = self.stats(provider)
            entry = entries.get(provider)
            if entry is None:
                # Nothing known: its offers are missing, which is as bad as a wrong top offer.
                benefits[provider] = stats.reply_odds
            else:
                benefits[provider] = (
                    stats.reply_odds
                    * exposure.get(provider, 0.0)
                    * (1.0 if entry.known_changed
                       else change_probability(stats.change_rate, now - entry.checked_at))
                )
        return benefits

    def plan(self, key: tuple, providers: Iterable[str], budget: int, threshold: float) -> list[str]:
        """The providers worth asking again now, best first.

        The total benefit is a sum over the chosen providers, so taking the
        largest scores is optimal for a fixed budget.
        """
        scored = sorted(self.benefits(key, providers).items(), key=lambda item: -item[1])
        return [provider for provider, benefit in scored[:max(budget, 0)] if benefit > threshold]

    def worth_waiting_for(self, providers: Iterable[str]) -> list[str]:
        return [provider for provider in providers if self.stats(provider).in_time_odds >= self.WAIT_ODDS]
