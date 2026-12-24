"""Shared reading and writing of Beckn Core 1.1.0 order fields.

Core has no ``order.state``. An order that is only selected or initialized is a
``DRAFT``; a confirmed one is ``ACTIVE``. Bookings saved by earlier versions of
this project still hold ``state`` and ``start``/``end``, so reading accepts both.
"""


class ErrorCode:
    """BPP error codes from BECKN-005."""

    INVALID_REQUEST = "30000"
    PROVIDER_NOT_FOUND = "30001"
    ITEM_NOT_FOUND = "30004"
    FULFILLMENT_UNAVAILABLE = "30008"
    ORDER_NOT_FOUND = "30010"
    INVALID_CANCELLATION_REASON = "30011"
    BUSINESS_ERROR = "40000"
    QUANTITY_UNAVAILABLE = "40002"
    QUOTE_UNAVAILABLE = "40003"
    PAYMENT_NOT_SUPPORTED = "40004"
    CANCELLATION_NOT_POSSIBLE = "50001"


_CORE_FIELDS = {
    "INITIALIZED": {"type": "DRAFT"},
    "CONFIRMED": {"type": "DEFAULT", "status": "ACTIVE"},
    "CANCELLED": {"type": "DEFAULT", "status": "CANCELLED"},
}


def order_state(order):
    """INITIALIZED, CONFIRMED or CANCELLED; None if the order does not say."""
    if order.get("status") == "CANCELLED":
        return "CANCELLED"
    if order.get("status") == "ACTIVE":
        return "CONFIRMED"
    if order.get("type") == "DRAFT":
        return "INITIALIZED"
    return order.get("state")


def set_order_state(order, state):
    for name in ("state", "status", "type"):
        order.pop(name, None)
    order.update(_CORE_FIELDS[state])


def find_stop(fulfillment, kind):
    """The START or END stop of a fulfillment, or an empty dict."""
    if not isinstance(fulfillment, dict):
        return {}
    for stop in fulfillment.get("stops") or []:
        if isinstance(stop, dict) and stop.get("type") == kind:
            return stop
    earlier = fulfillment.get(kind.lower())
    return earlier if isinstance(earlier, dict) else {}


def stop_timestamp(fulfillment, kind):
    return find_stop(fulfillment, kind).get("time", {}).get("timestamp")


def stop_city(fulfillment, kind):
    return find_stop(fulfillment, kind).get("location", {}).get("descriptor", {}).get("name")
