# Where the travel data comes from

Each provider reads its offers from `mock_providers/mock_<name>/catalog.json`.

| Data | Real or simulated | Source |
| --- | --- | --- |
| Flights: airline, number, times, stops, cabin | Real | "Flight Price Prediction", Shubham Bathwal, Kaggle |
| Flight fares | Real, for travel between 11 February and 31 March 2022 | Same dataset |
| Trains: number, name, stations, times, classes | Real, timetable of about 2016 | [datameet/railways](https://github.com/datameet/railways), CC0 |
| Train fares | Simulated | See below |
| Buses, hotels, experiences | Simulated | See below. The places named in experiences are real |
| Seats, rooms and slots left | Simulated | Fixed starting number per service, reduced by bookings |

## Coverage

- **Flights:** 540 flight and cabin combinations on the 30 routes between Delhi, Mumbai, Bengaluru, Kolkata,
  Hyderabad and Chennai. That is up to 14 economy and 4 business flights per route, direct ones first, from
  the 300,000 rows in the dataset. The dataset has no other cities, so other routes show no flights.
- **Trains:** 551 trains on 106 routes between those six cities and Vijayawada, Visakhapatnam, Goa, Pune and Jaipur.
- **Buses:** routes of up to 1,000 km between the same 11 cities.
- **Hotels and experiences:** four hotels (12 room types) and four experiences in each of the 11 cities.

## How a flight fare is chosen

The dataset gives the fare for each number of days before departure, from 1 to 49. A search for a trip
12 days away shows the fare recorded 12 days before departure. If that day has no fare, the closest day is used,
so trips more than 49 days away show the fare for the earliest day on record.

These are replayed 2022 fares, not live prices and not a price history of one flight. Go First, Vistara and AirAsia
India appear because they were flying in 2022.

## How the rest is simulated

- **Train fares:** 3rd AC costs INR 300 + 1.6 per minute of travel, the same assumption as the paper's experiments.
  Sleeper is 0.4 and Chair Car 0.75 of that. Rajdhani, Duronto and Shatabdi trains follow the official flexi-fare
  rule (10% more for each 10% of berths sold, at most 1.4 times the base fare) with assumed sales.
- **Trains run every day** here. The public timetable has no running days.
- **Buses:** straight-line distance x 1.25, 52 km per hour, and INR 1.2 to 2.4 per km by bus type.
- **Hotels and experiences:** a base price multiplied by an assumed price level for each city.

The same script always produces the same data: `mock_providers/scripts/build_catalogs.py`. Its first lines say how to run
it. Edit the numbers there, not in the catalog files.

## Before you publish

Check on the [Kaggle page](https://www.kaggle.com/datasets/shubhambathwal/flight-price-prediction) that the flight
dataset is CC0. The raw files used here (`economy.csv` and `business.csv`) came from a
[public copy](https://github.com/aimeevu/group-7-project-4/tree/main/Resources); a second copy was identical.
