"""Real ASGI HTTP routes and exact signed bytes; no Mongo/service side effects.

Uses in-process HTTP transport, not a claim of browser or TCP port verification.
"""
import asyncio
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

import httpx
from fastapi import FastAPI

from app.api.search import router as search_router
from app.api.on_search import router as callback_router
from app.core.config import settings
from app.services.search_cache import SearchCache
from protocol.signing import Identity, wire_bytes
from scripts.provision_beckn_keys import provision

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mock_providers"))
from common.server import create_app
from mock_gateway.main import app as gateway


def offers(*kinds):
    """How many Vijayawada to Hyderabad services these providers sell."""
    return sum(
        (service["from"]["city"], service["to"]["city"]) == ("Vijayawada", "Hyderabad")
        for kind in kinds
        for service in json.loads(
            (ROOT / "mock_providers" / f"mock_{kind}" / "catalog.json").read_text(encoding="utf-8"))["services"]
    )


class RoutingTransport(httpx.AsyncBaseTransport):
    def __init__(self, apps, down):
        self.apps = apps
        self.down = down
        self.calls = []

    async def handle_async_request(self, request):
        port = request.url.port
        self.calls.append((port, request.url.path))
        if port in self.down or port not in self.apps:
            raise httpx.ConnectError("Simulated unavailable participant", request=request)
        return await httpx.ASGITransport(app=self.apps[port]).handle_async_request(request)


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        home = Path(self.temp.name)
        provision(home, settings.bap_id, settings.bap_uri)
        self.stack = ExitStack()
        self.stack.enter_context(patch.dict("os.environ", {"BECKN_KEYS_DIR": str(home), "DELAY_SECONDS": "0", "FAIL_RATE": "0"}))
        self.stack.enter_context(patch.object(settings, "gateway_url", "http://localhost:9000"))
        self.stack.enter_context(patch.object(settings, "search_window_seconds", 1))
        self.repository = AsyncMock()
        module = importlib.import_module("app.api.search")
        self.stack.enter_context(patch.object(module, "TransportSnapshotRepository", return_value=self.repository))
        self.stack.enter_context(patch.object(module, "get_db", return_value=None))
        self.cache = SearchCache(60)
        self.stack.enter_context(patch.object(module, "search_cache", self.cache))
        bap = FastAPI(); bap.include_router(search_router); bap.include_router(callback_router)
        self.apps = {8000: bap, 9000: gateway}
        for port, name in ((5001, "bus"), (5002, "train"), (5003, "flight")):
            self.apps[port] = create_app(ROOT / "mock_providers" / ("mock_" + name))
        self.down = set()
        self.transport = RoutingTransport(self.apps, self.down)
        self.client = httpx.AsyncClient(transport=self.transport)
        for port, app in self.apps.items():
            identity = settings.bap_id if port == 8000 else "mock-gateway.example.in" if port == 9000 else {5001:"mock-bus.example.in",5002:"mock-train.example.in",5003:"mock-flight.example.in"}[port]
            app.state.beckn_identity = Identity.load(identity)
            app.state.http_client = self.client

    async def asyncTearDown(self):
        await self.client.aclose()
        self.stack.close()
        self.temp.cleanup()

    async def search(self, origin="Vijayawada", travellers=2):
        tomorrow = (datetime.now(timezone(timedelta(hours=5, minutes=30))).date()+timedelta(days=1)).isoformat()
        return await self.client.get("http://localhost:8000/api/search", params={"from":origin,"to":"Hyderabad","date":tomorrow,"travellers":travellers,"tab":"travel"})

    async def test_signed_gateway_three_providers_callbacks_and_snapshot(self):
        for travellers in (2, 2, 3):
            response = await self.search(travellers=travellers)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data["providers_expected"], 3)
            self.assertEqual(data["providers_replied"], 3)
            self.assertFalse(data["partial_results"])
            self.assertEqual(data["counts"]["transport"], offers("bus", "train", "flight"))
            self.assertTrue(all(o["totalPrice"] == o["unitPrice"]*travellers for o in data["transport"]))
        # The repeated search came from the cache but still saved its own snapshot.
        saved = self.repository.save_many.await_args_list
        self.assertEqual(len({call.kwargs["transaction_id"] for call in saved}), 3)
        self.assertEqual(sum(p==8000 and path=="/on_search" for p,path in self.transport.calls), 6)

    async def test_search_works_with_a_gateway_that_does_not_name_the_providers(self):
        def without_header(app):
            async def standard_gateway(scope, receive, send):
                async def reply(message):
                    if message["type"] == "http.response.start":
                        message["headers"] = [h for h in message["headers"] if h[0].lower() != b"x-tde-expected-providers"]
                    await send(message)
                await app(scope, receive, reply)
            return standard_gateway
        self.apps[9000] = without_header(gateway)
        response = await self.search()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["counts"]["transport"], offers("bus", "train", "flight"))

    async def test_bad_gateway_signature_is_reported_as_the_gateways(self):
        from backend.tests.test_protocol_recovery import pair
        request, _ = pair()
        body = wire_bytes(request)
        headers = self.apps[8000].state.beckn_identity.headers(body)
        headers["X-Gateway-Authorization"] = self.apps[5002].state.beckn_identity.headers(body)["Authorization"]
        response = await self.client.post("http://localhost:5001/search", content=body, headers=headers)
        self.assertEqual(response.status_code, 401)
        self.assertIn("proxy-authenticate", response.headers)
        self.assertNotIn("www-authenticate", response.headers)

    async def test_partial_empty_and_zero_provider_recovery(self):
        self.down.add(5001)
        response = await self.search()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["providers_replied"], 2)
        self.assertEqual(response.json()["counts"]["transport"], offers("train", "flight"))
        self.assertTrue(response.json()["partial_results"])
        response = await self.search("Unsupported city")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["counts"]["transport"], 0)
        self.assertTrue(response.json()["partial_results"])
        self.down.update({5002,5003})
        self.assertEqual((await self.search()).status_code, 504)
        self.down.clear()
        self.assertEqual((await self.search()).json()["counts"]["transport"], offers("bus", "train", "flight"))

    async def test_repeated_search_is_cached_until_a_booking_changes_availability(self):
        first = (await self.search("Vijayawada")).json()
        calls = len(self.transport.calls)
        repeat = (await self.search(" vijayawada ")).json()
        self.assertEqual((first["cached"], repeat["cached"]), (False, True))
        self.assertEqual(repeat["transport"], first["transport"])
        self.assertEqual(repeat["prices_checked_at"], first["prices_checked_at"])
        self.assertNotEqual(repeat["transaction_id"], first["transaction_id"])
        self.assertEqual(len(self.transport.calls), calls + 1)  # only the search itself
        self.cache.clear()
        self.assertFalse((await self.search()).json()["cached"])

    async def test_hybrid_search_uses_the_index_and_rechecks_only_the_budget(self):
        from app.services import discovery
        from app.services.discovery_index import DiscoveryIndex
        clock = [0.0]
        index = DiscoveryIndex(max_age_seconds=600, default_change_rate=1 / 60, clock=lambda: clock[0])
        with (patch.object(settings, "discovery_mode", "hybrid"), patch.object(settings, "probe_budget", 1),
              patch.object(settings, "probe_window_seconds", 1), patch.object(discovery, "discovery_index", index),
              patch.object(discovery, "_providers_by_tab", {})):
            first = (await self.search()).json()
            repeat = (await self.search()).json()
            calls = len(self.transport.calls)
            clock[0] = 120
            later = (await self.search()).json()
        self.assertEqual([r["counts"]["transport"] for r in (first, repeat, later)], [offers("bus", "train", "flight")] * 3)
        self.assertEqual({o["id"] for o in later["transport"]}, {o["id"] for o in first["transport"]})
        # Nothing was old enough to check on the repeat; later one provider was asked directly.
        self.assertFalse(any(o["priceConfirmed"] for o in repeat["transport"]))
        ports = [port for port, path in self.transport.calls[calls:] if path == "/search"]
        self.assertEqual(len(ports), 1)
        self.assertNotIn(9000, ports)

    async def test_slow_gateway_cannot_exceed_the_search_window(self):
        async def slow(*_args):
            await asyncio.sleep(5)
        module = importlib.import_module("app.api.search")
        started = asyncio.get_running_loop().time()
        with patch.object(module, "signed_post", slow):
            response = await self.search()
        self.assertEqual(response.status_code, 504)
        self.assertLess(asyncio.get_running_loop().time() - started, 2)

    async def test_unsigned_gateway_provider_and_callback_rejected(self):
        from backend.tests.test_protocol_recovery import pair
        request, callback = pair()
        for port, path, payload in ((9000,"/search",request),(5001,"/search",request),(8000,"/on_search",callback)):
            response = await self.client.post(f"http://localhost:{port}{path}", json=payload)
            self.assertEqual(response.status_code, 401)
            self.assertTrue(response.headers["www-authenticate"].startswith("Signature realm="))
            self.assertEqual(response.json()["message"]["ack"]["status"], "NACK")
            self.assertIn("error", response.json())
