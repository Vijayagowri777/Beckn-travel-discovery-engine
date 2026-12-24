"""The fulfillment a traveller selects from the bus provider's search results."""
from common.beckn_converter import to_item


def bus_fulfillment(data, travel_date, service_id="BUS-001"):
    service = next(entry for entry in data["services"] if entry["service_id"] == service_id)
    return to_item(service, travel_date)["_fulfillment"]
