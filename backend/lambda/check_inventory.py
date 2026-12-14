"""
Inventory checking and atomic reservation AWS Lambda handler for OrderFlow.

When `orderId` is present in the event payload, performs an atomic, idempotent
inventory reservation via the configured OrderFlowRepository. When invoked
without `orderId`, performs a read-only stock availability check.
"""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import INVENTORY
from shared.repository import IdempotencyConflictError, InsufficientStockError
from shared.repository_factory import get_repository
from shared.validation import (
    aggregate_item_quantities,
    is_non_empty_string,
    normalize_and_validate_items,
)


def lambda_handler(event, context):
    """
    Check or atomically reserve inventory after aggregating duplicate SKUs.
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
    repo = get_repository()
    order_id = event.get("orderId")

    if is_non_empty_string(order_id):
        clean_order_id = order_id.strip()
        try:
            reservation = repo.reserve_inventory(clean_order_id, aggregated_quantities)
            return {
                "status": "AVAILABLE",
                "reservationStatus": reservation["outcome"],
                "orderId": clean_order_id,
                "checkedItems": reservation["checkedItems"],
                "idempotentReplay": reservation["outcome"] == "ALREADY_RESERVED",
                "storageBackend": repo.backend_name,
                "message": "All requested products are available",
            }
        except InsufficientStockError as exc:
            return {
                "status": "OUT_OF_STOCK",
                "orderId": clean_order_id,
                "unavailableItems": exc.unavailable_items,
                "checkedItems": exc.checked_items,
                "storageBackend": repo.backend_name,
            }
        except IdempotencyConflictError as exc:
            return {
                "status": "REJECTED",
                "orderId": clean_order_id,
                "reason": str(exc),
                "storageBackend": repo.backend_name,
            }

    availability = repo.check_availability(aggregated_quantities)
    if not availability["available"]:
        return {
            "status": "OUT_OF_STOCK",
            "unavailableItems": availability["unavailableItems"],
            "checkedItems": availability["checkedItems"],
            "storageBackend": repo.backend_name,
        }

    return {
        "status": "AVAILABLE",
        "checkedItems": availability["checkedItems"],
        "storageBackend": repo.backend_name,
        "message": "All requested products are available",
    }
