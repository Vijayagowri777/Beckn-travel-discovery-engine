import unittest
from datetime import datetime, timedelta, timezone

from app.services.journeys import parse_journey_id, summarize_journeys
from app.services.price_check import price_changed, search_total

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
IDLE = timedelta(minutes=30)


def journey(name, minutes_ago=60, offers=3, latency=500):
    return {
        "journeyId": name,
        # MongoDB returns UTC datetimes without a timezone.
        "updatedAt": (NOW - timedelta(minutes=minutes_ago)).replace(tzinfo=None),
        "searches": [{"offers": offers, "latencyMs": latency, "cached": False, "succeeded": offers > 0}],
    }


def attempt(name, minutes_ago=60, **state):
    return {"journeyId": name, "updatedAt": NOW - timedelta(minutes=minutes_ago), **state}


class JourneySummaryTests(unittest.TestCase):
    def summarize(self, journeys, attempts=()):
        return summarize_journeys(journeys, list(attempts), now=NOW, idle=IDLE)

    def test_each_journey_counts_once_at_its_furthest_step(self):
        result = self.summarize(
            [journey("none", offers=0), journey("viewed"), journey("selected"), journey("details"), journey("booked")],
            [
                attempt("viewed", state="SELECT_FAILED"),
                attempt("selected", state="SELECTED"),
                attempt("details", state="INITIALIZED", initState="INITIALIZED", confirmState="CONFIRM_FAILED"),
                attempt("booked", state="SELECTED"),
                attempt("booked", state="CANCELLED", initState="INITIALIZED", confirmState="CONFIRMED"),
            ],
        )
        self.assertEqual([step["journeys"] for step in result["steps"]], [5, 4, 3, 2, 1])
        self.assertEqual(result["completion_rate_percent"], 20.0)
        self.assertFalse(result["target_met"])

    def test_active_journeys_are_not_counted_as_abandoned(self):
        result = self.summarize(
            [journey("active", minutes_ago=5), journey("typing"), journey("booked", minutes_ago=1)],
            [
                attempt("typing", minutes_ago=2, state="SELECTED"),
                attempt("booked", minutes_ago=1, state="CONFIRMED", confirmState="CONFIRMED"),
            ],
        )
        self.assertEqual(result["journeys_in_progress"], 2)
        self.assertEqual(result["journeys_finished"], 1)
        self.assertTrue(result["target_met"])

    def test_target_means_above_seventy_percent(self):
        def rate(completed):
            names = [str(index) for index in range(10)]
            return self.summarize(
                [journey(name) for name in names],
                [attempt(name, state="CONFIRMED", confirmState="CONFIRMED") for name in names[:completed]],
            )["target_met"]

        self.assertFalse(rate(7))
        self.assertTrue(rate(8))

    def test_no_data_has_no_rate(self):
        result = self.summarize([])
        self.assertIsNone(result["completion_rate_percent"])
        self.assertIsNone(result["target_met"])
        self.assertIsNone(result["search"]["p95_ms"])

    def test_search_times(self):
        result = self.summarize([journey(str(index), latency=index * 1000) for index in range(1, 5)])
        self.assertEqual(result["search"]["p95_ms"], 4000)
        self.assertEqual(result["search"]["under_target_percent"], 50.0)

    def test_journey_id_must_be_a_uuid(self):
        value = "0F8FAD5B-D9CB-469F-A165-70867728950E"
        self.assertEqual(parse_journey_id(value), value.lower())
        for invalid in (None, "", "guest", {"$ne": None}, value + "0"):
            self.assertIsNone(parse_journey_id(invalid))


class PriceCheckTests(unittest.TestCase):
    attempt = {
        "kind": "transport",
        "requestedQuantity": 2,
        "snapshotPrice": {"currency": "INR", "value": "450.00"},
        "quote": {"price": {"currency": "INR", "value": "1000.00"}},
    }

    def test_price_that_changed_after_the_search_is_flagged(self):
        # The selected and final quotes agree; only the (cached) search price was older.
        self.assertTrue(price_changed(self.attempt, {"currency": "INR", "value": "1000.00"}))

    def test_equal_amounts_are_not_a_change(self):
        attempt = {**self.attempt, "quote": {"price": {"currency": "INR", "value": "900"}}}
        self.assertFalse(price_changed(attempt, {"currency": "INR", "value": "900.0"}))

    def test_hotel_total_includes_nights(self):
        attempt = {
            **self.attempt, "kind": "hotel",
            "criteria": {"check_in": "2026-12-30", "check_out": "2027-01-02"},
        }
        self.assertEqual(search_total(attempt), {"currency": "INR", "value": "2700.00"})
