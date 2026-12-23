import unittest
from datetime import date, timedelta

from app.schemas.search import SearchQuery
from app.services.search_cache import SearchCache, SearchResult, search_cache_key


def result(partial=False):
    return SearchResult([], [], [], 3, 2 if partial else 3, partial)


class SearchCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.cache = SearchCache(60, max_entries=2, clock=lambda: self.now)

    def test_entry_expires(self):
        self.cache.put(("a",), result(), self.cache.generation)
        self.now = 59
        self.assertIsNotNone(self.cache.get(("a",)))
        self.now = 60
        self.assertIsNone(self.cache.get(("a",)))

    def test_partial_results_are_never_stored(self):
        self.cache.put(("a",), result(partial=True), self.cache.generation)
        self.assertIsNone(self.cache.get(("a",)))

    def test_search_started_before_a_booking_is_not_stored(self):
        generation = self.cache.generation
        self.cache.clear()
        self.cache.put(("a",), result(), generation)
        self.assertIsNone(self.cache.get(("a",)))

    def test_size_is_limited(self):
        for name in "abc":
            self.cache.put((name,), result(), self.cache.generation)
        self.assertIsNone(self.cache.get(("a",)))
        self.assertIsNotNone(self.cache.get(("c",)))

    def test_key_covers_every_field_that_changes_the_offers(self):
        day = date.today() + timedelta(days=5)
        variants = {
            "travel": ({"from": "Pune", "to": "Goa", "date": day, "travellers": 1},
                       {"from": "Delhi", "to": "Delhi NCR", "date": day + timedelta(days=1), "travellers": 2}),
            "stays": ({"to": "Goa", "check_in": day, "check_out": day + timedelta(days=2), "rooms": 1, "guests": 2},
                      {"to": "Pune", "check_in": day + timedelta(days=1), "check_out": day + timedelta(days=3),
                       "rooms": 2, "guests": 3}),
            "experiences": ({"to": "Goa", "experience_date": day, "participants": 1},
                            {"to": "Pune", "experience_date": day + timedelta(days=1), "participants": 2}),
        }
        for tab, (base, changes) in variants.items():
            def key(**fields):
                return search_cache_key(SearchQuery.model_validate({**base, **fields, "tab": tab}))

            self.assertEqual(key(), key(to=f" {base['to'].upper()} "))
            for field, value in changes.items():
                with self.subTest(tab=tab, field=field):
                    self.assertNotEqual(key(), key(**{field: value}))
