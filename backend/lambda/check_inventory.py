"""
Inventory checking function for the order processing system.

This version uses simulated inventory data from the shared catalog.
It will later be backed by DynamoDB atomic conditional updates.
"""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import INVENTORY
from shared.validation import (
    aggregate_item_quantities,
    normalize_and_validate_items,
)


def lambda_handler(event, context):
    """
    Check whether all requested products are available, aggregating duplicate SKUs.
    """
    if not isinstance(event, dict):
        return {
            "status": "REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    raw_items = event.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return {
            "status": "REJECTED",
            "reason": "No order items provided",
        }

    normalized_items, items_error = normalize_and_validate_items(raw_items)
    if items_error:
        return {
            "status": "REJECTED",
            "reason": items_error,
        }

    aggregated_quantities = aggregate_item_quantities(normalized_items)

    checked_items = []
    unavailable_items = []

    for product_id, total_quantity in aggregated_quantities.items():
        available_quantity = INVENTORY.get(product_id, 0)

        checked_items.append({
            "productId": product_id,
            "requestedQuantity": total_quantity,
            "availableQuantity": available_quantity,
        })

        if total_quantity > available_quantity:
            unavailable_items.append(product_id)

    if unavailable_items:
        return {
            "status": "OUT_OF_STOCK",
            "unavailableItems": unavailable_items,
            "checkedItems": checked_items,
        }

    return {
        "status": "AVAILABLE",
        "checkedItems": checked_items,
        "message": "All requested products are available",
    }
