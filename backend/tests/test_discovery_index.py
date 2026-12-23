import math
import random
import unittest

from app.services.discovery_index import DiscoveryIndex, IndexedOffer, change_probability

KEY = ("travel", "pune", "goa")


class DiscoveryIndexTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.index = DiscoveryIndex(max_age_seconds=1000, default_change_rate=0.01, clock=lambda: self.now)

    def reply(self, provider, *prices):
        self.index.record_reply(KEY, provider, [
            IndexedOffer(f"{provider}-{i}", price, None) for i, price in enumerate(prices)])

    def test_plan_prefers_older_cheaper_and_reliable_providers(self):
        for provider, price in (("old", 100), ("new", 100), ("dear", 900), ("slow", 100)):
            self.reply(provider, price)
        self.now = 100
        self.reply("new", 100)
        for _ in range(30):
            self.index.record_timing("slow", 3.0, 1.0)
            for provider in ("old", "new", "dear"):
                self.index.record_timing(provider, 0.2, 1.0)
        benefits = self.index.benefits(KEY, ["old", "new", "dear", "slow"])
        self.assertEqual(benefits["new"], 0)
        self.assertGreater(benefits["old"], benefits["dear"])
        self.assertGreater(benefits["old"], benefits["slow"])
        self.assertEqual(self.index.worth_waiting_for(["old", "slow"]), ["old"])

    def test_plan_respects_budget_and_threshold(self):
        for provider in "abcd":
            self.reply(provider, 100)
        self.now = 200
        self.assertEqual(len(self.index.plan(KEY, "abcd", 2, 0.0)), 2)
        self.assertEqual(self.index.plan(KEY, "abcd", 4, 10.0), [])
        self.assertEqual(self.index.plan(KEY, "abcd", 0, 0.0), [])

    def test_missing_provider_is_worth_asking(self):
        self.reply("a", 100)
        self.assertEqual(self.index.plan(KEY, ["a", "missing"], 1, 0.01), ["missing"])

    def test_booking_makes_the_provider_worth_asking(self):
        self.reply("a", 100)
        self.reply("b", 90)
        self.assertEqual(self.index.plan(KEY, ["a", "b"], 2, 0.01), [])
        self.index.mark_changed("a")
        self.assertEqual(self.index.plan(KEY, ["a", "b"], 2, 0.01), ["a"])
        self.reply("a", 100)
        self.assertEqual(self.index.plan(KEY, ["a", "b"], 2, 0.01), [])

    def test_old_entries_are_not_used(self):
        self.reply("a", 100)
        self.now = 1001
        self.assertEqual(self.index.entries(KEY), {})

    def test_change_rate_is_learned_from_uneven_checks(self):
        for true_rate in (1 / 50, 1 / 2000):
            rng = random.Random(4)
            index = DiscoveryIndex(max_age_seconds=1e9, default_change_rate=0.002, clock=lambda: self.now)
            price = 0
            for _ in range(4000):
                gap = rng.choice([5, 60, 200])
                self.now += gap
                if rng.random() < change_probability(true_rate, gap):
                    price += 1
                index.record_reply(KEY, "a", [IndexedOffer("x", price, None)])
            self.assertLess(abs(math.log(index.stats("a").change_rate / true_rate)), 0.35)


if __name__ == "__main__":
    unittest.main()
