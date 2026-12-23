# Beckn Travel Discovery Engine

## Team Members
- Sriram Dowluru
- Member 2
- Member 3
- Member 4
- Member 5

## Problem Statement
Develop a Beckn-based Travel Discovery Engine that aggregates travel services from multiple providers using the Beckn Protocol.

## Tech Stack

### Frontend
- Next.js
- TypeScript (optional)
- Tailwind CSS (if you plan to use it)

### Backend
- FastAPI
- Python
- Pydantic
- Uvicorn

### Database
- MongoDB

### APIs & Documentation
- REST APIs
- OpenAPI / Swagger

### Version Control
- Git
- GitHub

## Project Status
🚧 Under Development
# Run it on your own computer

You need Windows 11 and three free programs. Each has a normal installer.

1. **[Python 3.14](https://www.python.org/downloads/release/python-31411/)**, "Windows installer (64-bit)". Tick
   **Add python.exe to PATH** on its first screen. Python 3.15 does not work with this project yet.
2. **[Node.js](https://nodejs.org/)**, the LTS version.
3. **[MongoDB Community Server](https://www.mongodb.com/try/download/community)**, the Windows msi. Choose
   **Complete** and keep the other defaults.

Then, from the project folder:

1. Double-click `setup.cmd`. It is needed only once. It installs the project's packages and creates the six
   private `.env` files, and leaves any that already exist alone.
2. Double-click `start-dev.cmd` each time you want to run the app. Your browser opens when it is ready.
3. To stop, close the windows it opened.

Keep the project outside OneDrive, for example in `C:\beckn`, and never share the `.env` files. No database
account is needed: `start-dev.cmd` runs a private MongoDB on port 27018 and keeps its data in
`%LOCALAPPDATA%\beckn-travel-discovery`.

# Local development launcher

Double-click [`start-dev.cmd`](./start-dev.cmd) from File Explorer, or run
`.\start-dev.cmd` from PowerShell. The launcher resolves paths from its own
location, checks ports before starting, opens one terminal per service, waits
for readiness, and opens `http://localhost:3000` only after all services
are ready.

The services use this local topology:

| Service | Address |
| --- | --- |
| Next.js | `http://localhost:3000` |
| FastAPI | `http://localhost:8000` |
| Beckn gateway | `http://localhost:9000` |
| Bus provider | `http://localhost:5001` |
| Train provider | `http://localhost:5002` |
| Flight provider | `http://localhost:5003` |
| Hotel provider | `http://localhost:5004` |
| Experience provider | `http://localhost:5005` |
| MongoDB, if `setup.cmd` wrote the settings | `127.0.0.1:27018` |

BusProvider starts with MongoDB storage using the private
`PROVIDER_MONGO_URL` and `PROVIDER_DB_NAME` settings from
`mock_providers/mock_bus/.env`. These settings are scoped to the BusProvider
process. TrainProvider likewise starts with MongoDB using the private settings
from `mock_providers/mock_train/.env`. FlightProvider, HotelProvider and
ExperienceProvider also start with MongoDB using their own private `.env`
settings. The launcher requires both MongoDB settings for every provider and
does not fall back to SQLite.

After an approved cutover, close all service windows and rerun
`.\start-dev.cmd` (or `.\start-dev.ps1`) to load the provider settings. Do not
start a second copy while the existing ports are occupied.

To stop development, close the service terminal windows. The launcher
never terminates an existing process when a required port is occupied; it
reports the owning PID and stops instead.

**Travel data.** Flights and trains come from public Indian datasets. Buses, hotels, experiences, train fares
and seat counts are simulated. Each result says which. Providers read their offers from
`mock_providers/mock_<name>/catalog.json` when they start, so there is nothing to load into MongoDB, which only
stores bookings and remaining seats. Sources, coverage and limits are in
[`docs/data-sources.md`](./docs/data-sources.md). The older `provider_dataset_seed.py` data and the small
`data.json` samples are no longer shown in the app; the tests still use them.

For a non-starting validation of the launcher, run:

```powershell
.\start-dev.ps1 -DryRun
```

Transport search results are stored as anonymous, callback-derived snapshots
for detail-page retrieval. They expire after 15 minutes by default; the
backend setting `TRANSPORT_SNAPSHOT_TTL_SECONDS` can override that duration.
Snapshots are not user-owned itineraries and are not booking records.

Authenticated users can save the current transport draft to their account.
Saved itineraries copy the authoritative offer and search context and remain
available after the anonymous source snapshot expires. Their prices are saved
estimates and must be revalidated before booking; checkout is not enabled.

## Project KPIs

**Journey completion (target: above 70%).** Sign in and open `/kpi`, or call
`GET /api/metrics/journeys?days=30`. A journey is one visit that searched. The
browser sends a random ID with each search. The later steps come from the
booking records, so only a provider-confirmed booking counts as complete.
Journeys with activity in the last 30 minutes are shown as "in progress" and
left out of the percentage.

**Search time (target: under 3 seconds).** Providers get 2.5 seconds to answer,
and the page shows whatever has arrived by then. To measure it, start all
services, then run:

```powershell
backend\venv\Scripts\python.exe scripts\load_test_search.py
```

**Search cache.** A repeated search within 60 seconds is answered from memory.
Selecting an offer always asks the provider for its current price and
availability, and the review page says so if the price changed. Results with a
missing provider are not cached, and a booking or cancellation clears the cache.

**Discovery mode.** `DISCOVERY_MODE` picks how a search finds offers:

- `broadcast` (default) asks every provider and waits up to 2.5 seconds.
- `index` answers from offers that providers sent earlier, refreshed every
  `INDEX_REFRESH_SECONDS` (60).
- `hybrid` answers from the same index, and first asks up to `PROBE_BUDGET` (5)
  providers again: those whose price most likely changed and matters most. It
  waits at most `PROBE_WINDOW_SECONDS` (1.0). `PROBE_THRESHOLD` (0.01) skips
  re-checks that are not worth a message, and `INDEX_MAX_AGE_SECONDS` (600)
  drops old entries.

In the last two modes each offer says whether its price was confirmed just now
or when it was last checked.

Optional backend settings, with their defaults: `SEARCH_WINDOW_SECONDS` (2.5),
`SEARCH_CACHE_TTL_SECONDS` (60, 0 turns the cache off), `JOURNEY_IDLE_MINUTES`
(30) and `JOURNEY_RETENTION_DAYS` (90). `SEARCH_TIMEOUT_SECONDS` (3) now applies
only to selecting, booking, status and cancelling.

Authentication session configuration uses these variable names:
`MONGO_URL`, `DB_NAME`, `GATEWAY_URL`, `BAP_ID`, `BAP_URI`,
`SESSION_LIFETIME_SECONDS`, and `TRUSTED_ORIGINS`. The frontend BFF uses
`BACKEND_URL`. Keep their values in local environment configuration and do not
commit them.

The pinned Beckn recovery baseline and category limitations are documented in
[`docs/protocol-baseline.md`](./docs/protocol-baseline.md).
