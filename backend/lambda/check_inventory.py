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

from shared.catalog import INVENTORY, PRODUCT_CATALOG, compute_stock_status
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
            repo.ensure_catalog_inventory(aggregated_quantities.keys())
            reservation = repo.reserve_inventory(clean_order_id, aggregated_quantities)
            if reservation["outcome"] == "RESERVED":
                try:
                    existing_order = repo.get_order(clean_order_id)
                    owner_id = (
                        existing_order.get("ownerId", "workspace-default")
                        if existing_order
                        else "workspace-default"
                    )
                    stock_map = repo.get_inventory(aggregated_quantities.keys())
                    for pid, info in stock_map.items():
                        avail = info.get("availableStock", 0)
                        threshold = PRODUCT_CATALOG.get(pid, {}).get("lowStockThreshold", 5)
                        if compute_stock_status(avail, threshold) != "IN_STOCK":
                            name = PRODUCT_CATALOG.get(pid, {}).get("name", pid)
                            repo.create_notification(
                                owner_id=owner_id,
                                event_type="LOW_STOCK",
                                title=f"Low stock alert: {name}",
                                message=f"{name} ({pid}) has {avail} units remaining after order {clean_order_id}.",
                                severity="warning" if avail > 0 else "error",
                                related_type="PRODUCT",
                                related_id=pid,
                            )
                except Exception:  # noqa: BLE001
                    pass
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

    repo.ensure_catalog_inventory(aggregated_quantities.keys())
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
