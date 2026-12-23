#!/usr/bin/env python3
"""Build each provider's catalog.json from public Indian data, and simulate the rest.

    python mock_providers/scripts/build_catalogs.py ECONOMY.csv BUSINESS.csv RAILWAYS_FOLDER

ECONOMY.csv, BUSINESS.csv  raw files of "Flight Price Prediction", Kaggle, Shubham Bathwal
RAILWAYS_FOLDER            a clone of https://github.com/datameet/railways (CC0)

The catalogs are already built, so this is only needed to change them. The same
input always gives the same output. docs/data-sources.md lists what is real.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import random
import re
from statistics import median

ROOT = Path(__file__).resolve().parents[1]

# name: (city code, airport, state, gps, price level for simulated services, railway stations)
CITIES = {
    "Vijayawada": ("VJA", "VGA", "Andhra Pradesh", "16.5062,80.6480", 0.8, ["BZA"]),
    "Visakhapatnam": ("VSKP", "VTZ", "Andhra Pradesh", "17.6868,83.2185", 0.9, ["VSKP"]),
    "Hyderabad": ("HYD", "HYD", "Telangana", "17.3850,78.4867", 1.0, ["SC", "HYB", "KCG"]),
    "Chennai": ("MAA", "MAA", "Tamil Nadu", "13.0827,80.2707", 1.05, ["MAS", "MS"]),
    "Bengaluru": ("BLR", "BLR", "Karnataka", "12.9716,77.5946", 1.2, ["SBC", "YPR", "BNC"]),
    "Mumbai": ("BOM", "BOM", "Maharashtra", "19.0760,72.8777", 1.5, ["CSTM", "BCT", "LTT", "BDTS", "DR"]),
    "Delhi": ("DEL", "DEL", "Delhi", "28.6139,77.2090", 1.4, ["NDLS", "NZM", "DLI", "DEE", "ANVT"]),
    "Kolkata": ("CCU", "CCU", "West Bengal", "22.5726,88.3639", 1.0, ["HWH", "SDAH", "KOAA"]),
    "Goa": ("GOI", "GOI", "Goa", "15.4909,73.8278", 1.3, ["MAO", "VSG", "KRMI"]),
    "Pune": ("PNQ", "PNQ", "Maharashtra", "18.5204,73.8567", 1.1, ["PUNE"]),
    "Jaipur": ("JAI", "JAI", "Rajasthan", "26.9124,75.7873", 1.0, ["JP"]),
}

FLIGHT_NOTE = "Real flight and fare from public 2022 data, matched by days before departure. Seats are simulated."
TRAIN_NOTE = "Real train, timings and classes from public data (about 2016). Fare and seats are simulated."
BUS_NOTE = "Simulated bus, timings, fare and seats."


def location(city: str, code: str | None = None) -> dict:
    short, _, state, gps, *_ = CITIES[city]
    return {"code": code or short, "city": city, "state": state, "gps": gps}


def rupees(amount: float, step: int = 1) -> dict:
    return {"amount": int(round(amount / step) * step), "currency": "INR"}


# ---- Flights: public data -------------------------------------------------

COLLECTED = datetime(2022, 2, 10)  # one day before the first departure date in the files
FLIGHTS_PER_ROUTE = {"Economy": 14, "Business": 4}
MIN_DAYS_WITH_FARE = 25
CITY_NAMES = {"Bangalore": "Bengaluru"}
AIRLINES = {"GO FIRST": "Go First", "Indigo": "IndiGo"}


def read_flights(path: Path, cabin: str) -> dict:
    """Fares by days before departure for every flight, grouped by its exact times."""
    flights: dict = defaultdict(dict)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            length = re.fullmatch(r"(\d+)h (\d+)m", row["time_taken"])
            stop = row["stop"].split()[0]
            if not length:
                continue  # 5 rows in 300,000 have an unreadable duration
            days = (datetime.strptime(row["date"], "%d-%m-%Y") - COLLECTED).days
            price = int(row["price"].replace(",", ""))
            airline = AIRLINES.get(row["airline"], row["airline"])
            route = tuple(CITY_NAMES.get(row[end], row[end]) for end in ("from", "to"))
            key = (route, cabin, airline, f"{row['ch_code']}-{row['num_code']}", row["dep_time"],
                   int(length[1]) * 60 + int(length[2]), stop)
            fares = flights[key]
            fares[days] = min(price, fares.get(days, price))
    return flights


def build_flights(economy: Path, business: Path) -> list[dict]:
    services = []
    for cabin, path in (("Economy", economy), ("Business", business)):
        best: dict = {}
        for key, fares in read_flights(path, cabin).items():
            identity = key[:4]
            if len(fares) >= MIN_DAYS_WITH_FARE and len(fares) > len(best.get(identity, (None, {}))[1]):
                best[identity] = (key, fares)
        by_route: dict = defaultdict(lambda: defaultdict(list))
        for key, fares in best.values():
            by_route[key[0]][key[2]].append((key, fares))
        for route in sorted(by_route):
            # Direct flights first, then one airline after another, so every airline appears.
            ranked = []
            for airline, flights in by_route[route].items():
                flights.sort(key=lambda f: (f[0][6] != "non-stop", median(f[1].values()), f[0][3]))
                ranked += [((f[0][6] != "non-stop", place, airline), f) for place, f in enumerate(flights)]
            ranked.sort(key=lambda entry: entry[0])
            for _, (key, fares) in ranked[:FLIGHTS_PER_ROUTE[cabin]]:
                (source, target), _, airline, number, departure, minutes, stop = key
                codes = CITIES[source][1], CITIES[target][1]
                service_id = f"FLT-{number.replace('-', '')}-{codes[0]}-{codes[1]}-{cabin[0]}"
                services.append({
                    "service_id": service_id, "name": f"{airline} {number}", "mode": "FLIGHT",
                    "flight_number": number, "cabin": cabin,
                    "stops": {"non-stop": "Non-stop", "1-stop": "1 stop"}.get(stop, "2+ stops"),
                    "from": location(source, codes[0]), "to": location(target, codes[1]),
                    "departure_time": departure, "duration_minutes": minutes,
                    "price": rupees(fares[max(fares)]),
                    "fare_by_days_left": {str(day): fares[day] for day in sorted(fares)},
                    "seats_available": random.Random(service_id).randint(*((9, 60) if cabin == "Economy" else (2, 12))),
                    "data_note": FLIGHT_NOTE,
                })
    return services


# ---- Trains: public timetable, simulated fares ----------------------------

FLEXI_TYPES = {"Raj", "Drnt", "Shtb"}  # Rajdhani, Duronto, Shatabdi
LOCAL_TYPES = {"Pass", "MEMU", "DEMU", "Toy", "Hyd", "Klkt", "Del"}
# Class: column in the public data, assumed fare compared with 3rd AC, seats
CLASSES = {
    "Sleeper (SL)": ("sleeper", 0.4, (20, 180)),
    "3rd AC (3A)": ("third_ac", 1.0, (10, 90)),
    "AC Chair Car (CC)": ("chair_car", 0.75, (15, 120)),
}
BOOKING_DAYS = 60


def flexi_fares(rng: random.Random, base: int) -> dict:
    """Official flexi-fare rule (10% more per 10% of berths sold, at most 1.4x) with assumed sales."""
    final, shape = rng.uniform(0.5, 1.0), rng.uniform(1.0, 2.5)
    fares = {}
    for ahead in range(BOOKING_DAYS + 1):
        sold = final * (1 - ahead / BOOKING_DAYS) ** (1 / shape)
        fares[str(ahead)] = round(base * min(1 + math.floor(sold * 10) / 10, 1.4))
    return fares


def train_journeys(folder: Path):
    """Yield (train, first stop, last stop, minutes) for each pair of our cities a train serves."""
    details = {t["properties"]["number"]: t["properties"]
               for t in json.loads((folder / "trains.json").read_text(encoding="utf-8"))["features"]}
    city_of = {station: city for city, row in CITIES.items() for station in row[5]}
    stops = defaultdict(list)
    for stop in json.loads((folder / "schedules.json").read_text(encoding="utf-8")):
        if stop["station_code"] in city_of:
            stops[stop["train_number"]].append(stop)

    def clock(text: str) -> int | None:
        return None if text in ("None", "") else int(text[:2]) * 60 + int(text[3:5])

    for number in sorted(stops):
        train = details.get(number, {})
        if train.get("type") in LOCAL_TYPES:
            continue
        places = sorted(stops[number], key=lambda s: ((s["day"] or 1), clock(s["arrival"]) or clock(s["departure"]) or 0))
        seen = set()
        for index, start in enumerate(places):
            for end in places[index + 1:]:
                pair = city_of[start["station_code"]], city_of[end["station_code"]]
                leave, arrive = clock(start["departure"]), clock(end["arrival"])
                if pair[0] == pair[1] or pair in seen or leave is None or arrive is None:
                    continue
                minutes = arrive - leave + 1440 * ((end["day"] or 1) - (start["day"] or 1))
                if minutes > 0:
                    seen.add(pair)
                    yield train, start, end, pair, minutes


def build_trains(folder: Path) -> list[dict]:
    services = []
    for train, start, end, (source, target), minutes in train_journeys(folder):
        base = 300 + 1.6 * minutes  # the 3rd AC base fare assumed in the paper's experiments
        for name, (column, share, seats) in CLASSES.items():
            if not train.get(column):
                continue
            number, code = start["train_number"], name[-3:-1]
            service_id = f"TRN-{number}-{CITIES[source][0]}-{CITIES[target][0]}-{code}"
            rng = random.Random(service_id)
            price = rupees(base * share, 5)
            service = {
                "service_id": service_id, "name": f"{number} {start['train_name']}", "mode": "TRAIN",
                "train_number": number, "class": name,
                "from": location(source, start["station_code"]), "to": location(target, end["station_code"]),
                "departure_time": start["departure"][:5], "duration_minutes": minutes, "price": price,
                "seats_available": rng.randint(*seats), "data_note": TRAIN_NOTE,
            }
            if train.get("type") in FLEXI_TYPES:
                service["fare_by_days_left"] = flexi_fares(rng, price["amount"])
            services.append(service)
    return services


# ---- Buses, hotels and experiences: simulated -----------------------------

# ID, name, INR per km, seats
BUS_TYPES = (("NS", "Non-AC Seater", 1.2, 48), ("AS", "AC Seater", 1.8, 44), ("SL", "AC Sleeper", 2.4, 30))
MAX_BUS_KM, BUS_KM_PER_HOUR, ROAD_FACTOR = 1000, 52, 1.25


def road_km(source: str, target: str) -> float:
    (lat1, lon1), (lat2, lon2) = ([math.radians(float(x)) for x in CITIES[c][3].split(",")] for c in (source, target))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(half)) * ROAD_FACTOR


def build_buses() -> list[dict]:
    services = []
    for source in CITIES:
        for target in CITIES:
            km = road_km(source, target)
            if source == target or km > MAX_BUS_KM:
                continue
            for code, kind, per_km, seats in BUS_TYPES:
                service_id = f"BUS-{CITIES[source][0]}-{CITIES[target][0]}-{code}"
                rng = random.Random(service_id)
                hour = rng.randint(18, 22) if kind == "AC Sleeper" else rng.randint(6, 21)
                services.append({
                    "service_id": service_id, "name": f"{source} to {target} Bus", "mode": "BUS", "bus_type": kind,
                    "from": location(source), "to": location(target),
                    "departure_time": f"{hour:02d}:{rng.choice((0, 15, 30, 45)):02d}",
                    "duration_minutes": round(km / BUS_KM_PER_HOUR * 60 / 5) * 5,
                    "price": rupees(km * per_km * rng.uniform(0.9, 1.15), 10),
                    "seats_available": rng.randint(5, seats), "data_note": BUS_NOTE,
                })
    return services


# Brand, rating, nightly price before the city's price level, amenities
HOTELS = (
    ("Budget Inn", 3.6, 1400, ["wifi", "ac"]),
    ("City Hotel", 4.0, 2600, ["wifi", "ac", "restaurant", "parking"]),
    ("Heritage Stay", 4.3, 3900, ["wifi", "ac", "restaurant", "parking"]),
    ("Grand", 4.6, 6500, ["wifi", "ac", "restaurant", "parking", "pool", "gym"]),
)
ROOMS = (("STD", "Standard", 2, 1.0), ("DLX", "Deluxe", 3, 1.35), ("STE", "Suite", 4, 2.0))


def build_hotels() -> list[dict]:
    hotels = []
    for city, (code, _, _, _, level, _) in CITIES.items():
        for index, (brand, rating, price, amenities) in enumerate(HOTELS, 1):
            hotel_id = f"HTL-{code}-{index}"
            rng = random.Random(hotel_id)
            nightly = price * level * rng.uniform(0.9, 1.1)
            hotels.append({
                "hotel_id": hotel_id, "name": f"StayNest {city} {brand}", "category": "HOTEL",
                "city": location(city), "rating": rating, "amenities": amenities,
                "images": [f"https://picsum.photos/seed/{hotel_id.lower()}/800/600"],
                "rooms": [{
                    "room_id": f"{hotel_id}-{suffix}", "name": name, "capacity": capacity,
                    "price": {**rupees(nightly * factor, 50), "per": "night"}, "availability": rng.randint(3, 14),
                } for suffix, name, capacity, factor in ROOMS],
            })
    return hotels


# Places are real; the operators, prices, timings and slots are simulated.
# City: (name, category, minutes, base price)
EXPERIENCES = {
    "Vijayawada": [("Kanaka Durga Temple and Prakasam Barrage Tour", "SIGHTSEEING", 180, 500),
                   ("Undavalli Caves Guided Walk", "WALKING_TOUR", 150, 450),
                   ("Bhavani Island Boat Trip", "WATER", 180, 700), ("Andhra Meals Food Trail", "FOOD", 150, 800)],
    "Visakhapatnam": [("INS Kursura Submarine Museum and RK Beach Walk", "WALKING_TOUR", 150, 500),
                      ("Kailasagiri Hilltop Tour", "SIGHTSEEING", 180, 600),
                      ("Rushikonda Beach Kayaking", "WATER", 120, 1200), ("Borra Caves and Araku Valley Day Trip", "ADVENTURE", 600, 2200)],
    "Hyderabad": [("Charminar and Laad Bazaar Heritage Walk", "WALKING_TOUR", 180, 600),
                  ("Golconda Fort Guided Tour", "SIGHTSEEING", 180, 700),
                  ("Hyderabadi Biryani and Irani Chai Trail", "FOOD", 150, 1200), ("Hussain Sagar Boat Ride", "WATER", 90, 400)],
    "Chennai": [("Mylapore Temple and Streets Walk", "WALKING_TOUR", 150, 600), ("Mahabalipuram Shore Temple Day Trip", "SIGHTSEEING", 420, 1600),
                ("Filter Coffee and Tiffin Trail", "FOOD", 150, 800), ("Covelong Beach Surf Lesson", "WATER", 120, 1800)],
    "Bengaluru": [("Lalbagh Botanical Garden Walk", "WALKING_TOUR", 120, 500), ("Bangalore Palace and Cubbon Park Tour", "SIGHTSEEING", 180, 700),
                  ("VV Puram Food Street Trail", "FOOD", 150, 800), ("Nandi Hills Sunrise Trek", "ADVENTURE", 360, 1500)],
    "Mumbai": [("Gateway of India and Colaba Walk", "WALKING_TOUR", 150, 700), ("Elephanta Caves Ferry Tour", "SIGHTSEEING", 300, 1500),
               ("Vada Pav and Street Food Trail", "FOOD", 150, 1000), ("Kanheri Caves Hike", "ADVENTURE", 240, 1100)],
    "Delhi": [("Old Delhi and Chandni Chowk Walk", "WALKING_TOUR", 180, 700), ("Qutub Minar and Humayun's Tomb Tour", "SIGHTSEEING", 240, 1100),
              ("Paranthe Wali Gali Food Trail", "FOOD", 150, 900), ("Asola Bhatti Nature Cycling", "ADVENTURE", 180, 1200)],
    "Kolkata": [("Victoria Memorial and Maidan Walk", "WALKING_TOUR", 150, 500), ("Dakshineswar and Belur Math Tour", "SIGHTSEEING", 300, 900),
                ("Kathi Roll and Mishti Trail", "FOOD", 150, 700), ("Hooghly River Sunset Cruise", "WATER", 90, 600)],
    "Goa": [("Old Goa Churches Walk", "WALKING_TOUR", 150, 600), ("Dudhsagar Falls Jeep Trip", "ADVENTURE", 480, 2400),
            ("Grande Island Snorkelling", "WATER", 360, 1800), ("Goan Fish Curry Cooking Class", "FOOD", 180, 1400)],
    "Pune": [("Shaniwar Wada Heritage Walk", "WALKING_TOUR", 150, 500), ("Aga Khan Palace Tour", "SIGHTSEEING", 120, 450),
             ("Misal Pav Food Trail", "FOOD", 120, 600), ("Sinhagad Fort Trek", "ADVENTURE", 300, 1000)],
    "Jaipur": [("Pink City and Hawa Mahal Walk", "WALKING_TOUR", 180, 600), ("Amber Fort Guided Tour", "SIGHTSEEING", 240, 1000),
               ("Rajasthani Thali and Sweets Trail", "FOOD", 150, 900), ("Nahargarh Fort Cycling", "ADVENTURE", 180, 1200)],
}


def build_experiences() -> list[dict]:
    services = []
    for city, activities in EXPERIENCES.items():
        code, level = CITIES[city][0], CITIES[city][4]
        for index, (name, category, minutes, price) in enumerate(activities, 1):
            experience_id = f"EXP-{code}-{index}"
            services.append({
                "experience_id": experience_id, "name": name, "category": category,
                "description": f"{name} in {city}, with a local guide.", "city": location(city),
                "duration_minutes": minutes, "price": rupees(price * level, 50),
                "slots_remaining": random.Random(experience_id).randint(6, 20),
                "highlights": [city.lower(), "local guide"],
                "images": [f"https://picsum.photos/seed/{experience_id.lower()}/800/600"],
            })
    return services


# ---- Output ---------------------------------------------------------------

NAMES = {"flight": "India Flights", "train": "India Trains", "bus": "India Bus Simulator"}


def write(kind: str, field: str, entries: list[dict]) -> None:
    folder = ROOT / f"mock_{kind}"
    provider = json.loads((folder / "data.json").read_text(encoding="utf-8"))["provider"]
    provider["name"] = NAMES.get(kind, provider["name"])
    lines = ",\n".join(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) for entry in entries)
    text = f'{{"provider":{json.dumps(provider)},\n"{field}":[\n{lines}\n]}}\n'
    (folder / "catalog.json").write_text(text, encoding="utf-8")
    ids = Counter(entry.get("service_id") or entry.get("hotel_id") or entry["experience_id"] for entry in entries)
    if max(ids.values()) > 1:
        raise ValueError(f"Duplicate {kind} IDs: {ids.most_common(3)}")
    print(f"{kind}: {len(entries)} {field}, {len(text) // 1024} KB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("economy", type=Path)
    parser.add_argument("business", type=Path)
    parser.add_argument("railways", type=Path)
    args = parser.parse_args()
    write("flight", "services", build_flights(args.economy, args.business))
    write("train", "services", build_trains(args.railways))
    write("bus", "services", build_buses())
    write("hotel", "hotels", build_hotels())
    write("experience", "experiences", build_experiences())


if __name__ == "__main__":
    main()
