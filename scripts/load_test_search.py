"""Measure search response time against a running stack, for the 3-second KPI.

    python scripts/load_test_search.py
    python scripts/load_test_search.py --searches 200 --users 20

Phase 1 sends searches that are all different, so none can come from the cache.
Phase 2 repeats one search. Exits with status 1 if any search fails or takes
3 seconds or more. Restart the backend between runs to start with an empty cache.
"""
import argparse
import asyncio
import math
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx

TARGET_SECONDS = 3.0
ROUTES = [("Vijayawada", "Hyderabad"), ("Hyderabad", "Bengaluru"), ("Hyderabad", "Goa")]


def different_searches(count):
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    for index in range(count):
        origin, destination = ROUTES[index // 3 % len(ROUTES)]
        day = today + timedelta(days=1 + index)
        yield [
            {"tab": "travel", "from": origin, "to": destination, "date": day, "travellers": 2},
            {"tab": "stays", "to": destination, "check_in": day, "check_out": day + timedelta(days=2),
             "rooms": 1, "guests": 2},
            {"tab": "experiences", "to": destination, "experience_date": day, "participants": 2},
        ][index % 3]


async def run(client, url, searches, users):
    queue = iter(searches)
    results = []

    async def user():
        for params in queue:
            started = time.perf_counter()
            try:
                response = await client.get(url, params={key: str(value) for key, value in params.items()})
                body = response.json() if response.status_code == 200 else None
            except (httpx.HTTPError, ValueError):
                body = None
            results.append((time.perf_counter() - started, body))

    await asyncio.gather(*(user() for _ in range(users)))
    return results


def report(name, results):
    times = sorted(seconds for seconds, _ in results)
    bodies = [body for _, body in results if body is not None]
    failed = len(results) - len(bodies)
    under = sum(seconds < TARGET_SECONDS for seconds in times)
    print(f"\n{name}: {len(results)} searches")
    print(f"  median {times[len(times) // 2]:.2f} s, "
          f"95th percentile {times[math.ceil(len(times) * 0.95) - 1]:.2f} s, slowest {times[-1]:.2f} s")
    print(f"  under {TARGET_SECONDS:g} s: {under}/{len(times)}, failed: {failed}, "
          f"from cache: {sum(body['cached'] for body in bodies)}, "
          f"missing a provider: {sum(body['partial_results'] for body in bodies)}, "
          f"no offers: {sum(not sum(body['counts'].values()) for body in bodies)}")
    return failed == 0 and under == len(times)


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000/api/search")
    parser.add_argument("--searches", type=int, default=100)
    parser.add_argument("--users", type=int, default=10, help="searches running at the same time")
    args = parser.parse_args()
    if args.searches < 1 or args.users < 1:
        parser.error("--searches and --users must be at least 1")
    limits = httpx.Limits(max_connections=args.users)
    async with httpx.AsyncClient(timeout=15, trust_env=False, limits=limits) as client:
        searches = list(different_searches(args.searches))
        different = await run(client, args.url, searches, args.users)
        passed = report("Different searches", different)
        if any(body and body["cached"] for _, body in different):
            print("  Some answers came from an earlier run's cache. Restart the backend and run this again.")
            passed = False
        # Search once first, so the repeats measure the cache itself.
        await run(client, args.url, searches[:1], 1)
        repeated = await run(client, args.url, searches[:1] * args.searches, args.users)
        passed = report("Repeated search", repeated) and passed
    print("\nPASS" if passed else "\nFAIL", f"- target is under {TARGET_SECONDS:g} seconds")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
