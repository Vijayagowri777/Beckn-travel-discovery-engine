"""Compare the price a traveller saw in search with the provider's final quote."""
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any


def search_total(attempt: dict[str, Any]) -> dict[str, str] | None:
    """Total shown in search results: unit price x quantity (x nights for hotels)."""
    price = attempt.get("snapshotPrice")
    quantity = attempt.get("requestedQuantity")
    if not isinstance(price, dict) or not isinstance(quantity, int):
        return None
    try:
        total = Decimal(str(price["value"])) * quantity
        if attempt.get("kind") == "hotel":
            criteria = attempt.get("criteria") or {}
            total *= (
                date.fromisoformat(criteria["check_out"]) - date.fromisoformat(criteria["check_in"])
            ).days
        return {"currency": price["currency"], "value": f"{total:.2f}"}
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return None


def price_changed(attempt: dict[str, Any], final_price: dict[str, Any]) -> bool:
    """True when the final price differs from the search total or the selected quote."""
    selected = (attempt.get("quote") or {}).get("price")
    for earlier in (search_total(attempt), selected):
        if not isinstance(earlier, dict):
            continue
        try:
            same = (
                earlier.get("currency") == final_price.get("currency")
                and Decimal(str(earlier.get("value"))) == Decimal(str(final_price.get("value")))
            )
        except InvalidOperation:
            same = False
        if not same:
            return True
    return False
