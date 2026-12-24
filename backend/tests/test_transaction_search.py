"""An offer from the cache or index is searched again under its own transaction ID before select."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.core.config import settings
from app.schemas.search import KOLKATA_TZ
from app.services import transaction_search
from app.services.selection_session import finish
from protocol.contracts import ProtocolError, ack

APP = SimpleNamespace(state=SimpleNamespace(http_client=None, beckn_identity=None))


def _day(offset):
    return (datetime.now(KOLKATA_TZ).date() + timedelta(days=offset)).isoformat()


def _snapshot(**changes):
    return {"transaction_id": str(uuid4()), "provider_searched": False,
            "query": {"from": "Vijayawada", "to": "Hyderabad", "date": _day(1), "travellers": 2}, **changes}


class TransactionSearchTests(IsolatedAsyncioTestCase):
    async def _open(self, snapshot, *, kind="transport", reply=True, response=None):
        sent = []

        async def provider(_client, url, message, _identity):
            sent.append((url, message))
            if reply:
                context = message["context"]
                finish(context["transaction_id"], context["message_id"], {})
            return httpx.Response(200, json=response or ack())

        with patch.object(transaction_search, "signed_post", provider), patch.object(settings, "search_timeout_seconds", 0.05):
            await transaction_search.open_transaction(APP, kind=kind, snapshot=snapshot, provider_uri="http://bpp")
        return sent

    async def test_provider_is_searched_with_the_transaction_id_of_the_offer(self):
        stay = {"destination": "Hyderabad", "check_in": _day(1), "check_out": _day(3), "rooms": 1, "guests": 2}
        activity = {"destination": "Hyderabad", "date": _day(1), "participants": 2}
        for kind, snapshot in (("transport", _snapshot()), ("hotel", _snapshot(query=stay)),
                               ("experience", _snapshot(query=activity))):
            with self.subTest(kind=kind):
                (url, message), = await self._open(snapshot, kind=kind)
                self.assertEqual(url, "http://bpp/search")
                self.assertEqual(message["context"]["transaction_id"], snapshot["transaction_id"])

    async def test_provider_that_was_already_searched_is_not_asked_again(self):
        self.assertEqual(await self._open(_snapshot(provider_searched=True)), [])

    async def test_missing_reply_does_not_stop_the_select(self):
        self.assertEqual(len(await self._open(_snapshot(), reply=False)), 1)

    async def test_rejected_search_and_past_date_stop_the_select(self):
        with self.assertRaises(ProtocolError):
            await self._open(_snapshot(), response=ack("not accepted"))
        past = {"from": "Vijayawada", "to": "Hyderabad", "date": _day(-1), "travellers": 2}
        with self.assertRaises(ProtocolError):
            await self._open(_snapshot(query=past))
