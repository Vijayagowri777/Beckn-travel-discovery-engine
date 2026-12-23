"""The catalogs the running providers use: real flights and trains, simulated services for the rest."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from common.beckn_converter import build_on_search
from common.inventory import IST, confirmation_requirements, fare_on, with_current_inventory
from common.order_store import _connect

ROOT = Path(__file__).resolve().parents[1]
CATALOGS = {kind: json.loads((ROOT / f"mock_{kind}" / "catalog.json").read_text(encoding="utf-8"))
            for kind in ("flight", "train", "bus", "hotel", "experience")}


def day(offset):
    return datetime.now(IST).date() + timedelta(days=offset)


def search(origin, destination, travel_date):
    return {"context": {"action": "search", "transaction_id": "t", "message_id": "m"}, "message": {"intent": {
        "fulfillment": {"stops": [
            {"type": "START", "location": {"descriptor": {"name": origin}},
             "time": {"range": {"start": f"{travel_date}T00:00:00Z"}}},
            {"type": "END", "location": {"descriptor": {"name": destination}}},
        ]}}}}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        environment = patch.dict(os.environ, {"MOCK_PROVIDER_STATE_DIR": folder.name})
        environment.start()
        self.addCleanup(environment.stop)

    def on_search(self, kind, *args):
        data = CATALOGS[kind]
        live = with_current_inventory(data, data["provider"]["bpp_id"], "transport", search(*args))
        return build_on_search(live, search(*args))["message"]["catalog"]["providers"][0]["items"]

    def test_transport_data_says_what_is_real(self):
        for kind, word in (("flight", "Real flight"), ("train", "Real train"), ("bus", "Simulated bus")):
            for service in CATALOGS[kind]["services"]:
                self.assertTrue(service["data_note"].startswith(word))
                self.assertGreater(service["price"]["amount"], 0)
                self.assertNotEqual(service["from"]["city"], service["to"]["city"])

    def test_a_published_fare_reaches_the_search_reply(self):
        # SpiceJet SG-8157, Delhi to Mumbai, economy: INR 5,953 one day before departure in the public file.
        item = next(item for item in self.on_search("flight", "Delhi", "Mumbai", day(1))
                    if item["id"] == "FLT-SG8157-DEL-BOM-E")
        self.assertEqual(item["price"]["value"], "5953.00")
        self.assertEqual(item["descriptor"]["name"], "SpiceJet SG-8157")

    def test_fare_depends_on_days_before_departure(self):
        service = {"fare_by_days_left": {"1": 900, "10": 500, "49": 300}}
        self.assertEqual([fare_on(service, day(n)) for n in (0, 1, 9, 12, 49, 200)], [900, 900, 500, 500, 300, 300])
        self.assertIsNone(fare_on({}, day(3)))

    def test_search_returns_only_the_route_and_leaves_the_catalog_alone(self):
        before = json.dumps(CATALOGS["train"])
        items = self.on_search("train", "vijayawada", "Hyderabad", day(5))
        expected = [s for s in CATALOGS["train"]["services"]
                    if (s["from"]["city"], s["to"]["city"]) == ("Vijayawada", "Hyderabad")]
        self.assertEqual(len(items), len(expected))
        self.assertGreater(len(items), 0)
        self.assertEqual(json.dumps(CATALOGS["train"]), before)

    def test_hotel_capacity_is_kept_when_one_night_is_partly_booked(self):
        data, hotel = CATALOGS["hotel"], CATALOGS["hotel"]["hotels"][0]
        room, provider = hotel["rooms"][0], CATALOGS["hotel"]["provider"]["bpp_id"]
        with _connect(provider) as database:
            database.execute("INSERT INTO inventory VALUES (?, ?)",
                             (f"hotel:{hotel['hotel_id']}:{room['room_id']}:{day(2)}", 1))
        order = {"items": [{"id": f"{provider}:{hotel['hotel_id']}:{room['room_id']}",
                            "quantity": {"selected": {"count": 1}}}],
                 "tags": [{"descriptor": {"code": "TDE_HOTEL_BOOKING"}, "list": [
                     {"descriptor": {"code": code}, "value": value}
                     for code, value in (("CHECK_IN", str(day(2))), ("CHECK_OUT", str(day(4))))]}]}
        live = with_current_inventory(data, provider, "hotel", {"context": {"action": "confirm"}, "message": {"order": order}})
        self.assertEqual(live["hotels"][0]["rooms"][0]["availability"], 1)
        self.assertEqual({capacity for _, _, capacity in confirmation_requirements(live, "hotel", order)},
                         {room["availability"]})

    def test_every_city_has_hotels_and_experiences(self):
        cities = {hotel["city"]["city"] for hotel in CATALOGS["hotel"]["hotels"]}
        self.assertEqual(len(cities), 11)
        self.assertEqual(cities, {entry["city"]["city"] for entry in CATALOGS["experience"]["experiences"]})


if __name__ == "__main__":
    unittest.main()
