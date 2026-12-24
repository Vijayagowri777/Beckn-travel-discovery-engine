"""Every message of a booking uses only the fields that Beckn Core 1.1.0 defines.

The official schema accepts unknown fields, so schema validation alone would not
notice one. These tests walk each message next to the schema.
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.schemas.search import KOLKATA_TZ, SearchQuery
from app.services.beckn_order_builder import build_transport_init, build_transport_select
from app.services.cancel_order_builder import build_cancel
from app.services.category_order_builder import build_category_init, build_category_select
from app.services.confirm_order_builder import build_confirm
from app.services.discovery import build_search
from app.services.status_order_builder import build_status
from common.beckn_converter import build_on_init, build_on_search, build_on_select
from common.cancellation import build_on_cancel
from common.confirmation import build_on_confirm
from common.order_store import save_initialized_order
from common.status import build_on_status
from mock_experience.experience_converter import (
    build_experience_on_init, build_experience_on_search, build_experience_on_select,
)
from mock_hotel.hotel_converter import build_hotel_on_init, build_hotel_on_search, build_hotel_on_select
from protocol.contracts import schema_document, validate_message
from protocol.orders import find_stop, order_state, stop_timestamp

ROOT = Path(__file__).resolve().parents[2]
BUILDERS = {
    "transport": (build_on_search, build_on_select, build_on_init),
    "hotel": (build_hotel_on_search, build_hotel_on_select, build_hotel_on_init),
    "experience": (build_experience_on_search, build_experience_on_select, build_experience_on_init),
}


def _resolve(schema):
    while "$ref" in schema:
        target = schema_document("core-v1.1.0")
        for name in schema["$ref"][2:].split("/"):
            name = name.replace("~1", "/").replace("~0", "~")
            target = target[int(name)] if isinstance(target, list) else target[name]
        schema = target
    return schema


def _parts(schema):
    """The schema and every schema it combines."""
    schema = _resolve(schema)
    yield schema
    for keyword in ("allOf", "oneOf", "anyOf"):
        for part in schema.get(keyword, []):
            yield from _parts(part)


def unknown_fields(value, schema, path=""):
    parts = list(_parts(schema))
    if isinstance(value, list):
        item = next((part["items"] for part in parts if "items" in part), None)
        return [found for entry in value for found in unknown_fields(entry, item, path + "[]")] if item else []
    if not isinstance(value, dict):
        return []
    properties = {name: child for part in reversed(parts) for name, child in part.get("properties", {}).items()}
    if not properties or any(part.get("additionalProperties") for part in parts):
        return []
    found = []
    for name, child in value.items():
        found += unknown_fields(child, properties[name], f"{path}.{name}") if name in properties else [f"{path}.{name}"]
    return found


def fields_outside_core(message, action):
    operation = schema_document("core-v1.1.0")["paths"]["/" + action]["post"]
    return unknown_fields(message, operation["requestBody"]["content"]["application/json"]["schema"])


def _booking(provider_name, kind):
    """All twelve messages of one booking, keyed by action."""
    data = json.loads((ROOT / "mock_providers" / f"mock_{provider_name}" / "data.json").read_text(encoding="utf-8"))
    provider = {"id": data["provider"]["bpp_id"], "uri": data["provider"]["bpp_uri"]}
    day = datetime.now(KOLKATA_TZ).date() + timedelta(days=10)
    if kind == "transport":
        service = next(entry for entry in data["services"] if entry["seats_available"] >= 2)
        query = {"from": service["from"]["city"], "to": service["to"]["city"], "date": day, "travellers": 2}
        criteria, count = {}, 2
    elif kind == "hotel":
        query = {"tab": "stays", "to": "Hyderabad", "check_in": day, "check_out": day + timedelta(days=2),
                 "rooms": 1, "guests": 2}
        criteria, count = {"destination": "Hyderabad", "check_in": day, "check_out": day + timedelta(days=2),
                           "rooms": 1, "guests": 2}, 1
    else:
        query = {"tab": "experiences", "to": "Hyderabad", "experience_date": day, "participants": 2}
        criteria, count = {"destination": "Hyderabad", "date": day, "participants": 2}, 2
    on_search, on_select, on_init = BUILDERS[kind]
    messages = {"search": build_search(SearchQuery.model_validate(query), str(uuid4()))}
    transaction_id = messages["search"]["context"]["transaction_id"]
    messages["on_search"] = on_search(data, messages["search"])
    catalog = messages["on_search"]["message"]["catalog"]["providers"][0]
    offer = catalog["items"][0]
    fulfillment = next(entry for entry in catalog["fulfillments"] if entry["id"] in offer["fulfillment_ids"])
    if kind != "transport":
        criteria["fulfillment_id"] = fulfillment["id"]

    def ids():
        return {"transaction_id": transaction_id, "message_id": str(uuid4()), "provider": provider}

    selection = {"item": {"id": offer["id"], "provider_id": catalog["id"]}, "fulfillment": fulfillment, "quantity": count}
    names = ({"name": "Asha Rao", "gender": "female"}, {"name": "Ravi Rao", "gender": "male"})
    contact = {"contact_email": "asha@example.com", "contact_phone": "+919876543210"}
    expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    if kind == "transport":
        messages["select"] = build_transport_select(**ids(), **selection)
        messages["on_select"] = on_select(data, messages["select"])
        messages["init"] = build_transport_init(
            **ids(), **selection, quote=messages["on_select"]["message"]["order"]["quote"], quote_expires_at=expires,
            details={"travellers": names, **contact})
    else:
        messages["select"] = build_category_select(kind=kind, **ids(), **selection, criteria=criteria)
        messages["on_select"] = on_select(data, messages["select"])
        details = {"people": names, **contact, **({"room_assignments": [1, 1]} if kind == "hotel" else {})}
        messages["init"] = build_category_init(
            kind=kind, **ids(), **selection, criteria=criteria, details=details, quote_expires_at=expires,
            quote=messages["on_select"]["message"]["order"]["quote"])
    messages["on_init"] = on_init(data, messages["init"])
    order = messages["on_init"]["message"]["order"]
    context = messages["init"]["context"]
    save_initialized_order(provider["id"], transaction_id, context["message_id"], order, context["bap_id"])
    messages["confirm"] = build_confirm(**ids(), order=order, accepted_quote=order["quote"]["price"])
    messages["on_confirm"] = build_on_confirm(data, messages["confirm"], kind)
    messages["status"] = build_status(**ids(), order_id=order["id"])
    messages["on_status"] = build_on_status(data, messages["status"])
    messages["cancel"] = build_cancel(**ids(), order_id=order["id"], reason="Plans changed")
    messages["on_cancel"] = build_on_cancel(data, messages["cancel"], kind)
    return messages


class CoreFieldTests(unittest.TestCase):
    def test_all_five_providers_use_only_core_fields(self):
        for provider_name, kind in (("bus", "transport"), ("train", "transport"), ("flight", "transport"),
                                    ("hotel", "hotel"), ("experience", "experience")):
            with tempfile.TemporaryDirectory() as state, patch.dict(os.environ, {"MOCK_PROVIDER_STATE_DIR": state}):
                messages = _booking(provider_name, kind)
            self.assertEqual(len(messages), 12)
            self.assertEqual(len({message["context"]["transaction_id"] for message in messages.values()}), 1)
            for action, message in messages.items():
                with self.subTest(provider=provider_name, action=action):
                    self.assertNotIn("error", message)
                    validate_message(message, action)
                    self.assertEqual(fields_outside_core(message, action), [])
            states = [order_state(messages[action]["message"]["order"])
                      for action in ("on_init", "on_confirm", "on_status", "on_cancel")]
            self.assertEqual(states, ["INITIALIZED", "CONFIRMED", "CONFIRMED", "CANCELLED"])

    def test_the_check_notices_a_field_that_core_does_not_have(self):
        order = {"id": "1", "state": "CONFIRMED", "items": [{"id": "a", "category_id": "BUS"}]}
        self.assertEqual(fields_outside_core({"message": {"order": order}}, "on_status"),
                         [".message.order.state", ".message.order.items[].category_id"])


class SavedOrderTests(unittest.TestCase):
    def test_orders_saved_by_earlier_versions_can_still_be_read(self):
        self.assertEqual(order_state({"state": "CONFIRMED"}), "CONFIRMED")
        self.assertEqual(order_state({"state": "CONFIRMED", "status": "CANCELLED"}), "CANCELLED")
        self.assertIsNone(order_state({}))
        time = {"timestamp": "2026-11-12T18:30:00Z"}
        self.assertEqual(stop_timestamp({"start": {"time": time}}, "START"), time["timestamp"])
        self.assertEqual(stop_timestamp({"stops": [{"type": "START", "time": time}]}, "START"), time["timestamp"])
        self.assertEqual(find_stop({"stops": [{"type": "START"}]}, "END"), {})
