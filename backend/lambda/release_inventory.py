"""
Inventory compensation (release) AWS Lambda handler for OrderFlow Saga workflow.

Releases previously reserved stock at most once per orderId when downstream
payment authorization or processing fails.
"""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


def lambda_handler(event, context):
    """Release reserved inventory for an order idempotently."""
    if not isinstance(event, dict):
        return {
            "status": "REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    order_id = event.get("orderId")
    if not is_non_empty_string(order_id):
        return {
            "status": "REJECTED",
            "reason": "Invalid orderId",
        }

    clean_order_id = order_id.strip()
    reason = event.get("reason")
    clean_reason = reason.strip() if is_non_empty_string(reason) else "COMPENSATION"

    repo = get_repository()
    result = repo.release_inventory(clean_order_id, reason=clean_reason)
    if result["outcome"] == "RELEASED":
        try:
            existing_order = repo.get_order(clean_order_id)
            owner_id = (
                existing_order.get("ownerId", "workspace-default")
                if existing_order
                else "workspace-default"
            )
            repo.record_activity(
                owner_id=owner_id,
                event_type="INVENTORY_RELEASED",
                actor_id="saga-workflow",
                actor_label="OrderFlow Saga",
                summary=f"Released reserved inventory for {clean_order_id} ({clean_reason})",
                related_type="ORDER",
                related_id=clean_order_id,
            )
        except Exception:  # noqa: BLE001
            pass

    return {
        "status": result["outcome"],
        "orderId": clean_order_id,
        "releasedItems": result["releasedItems"],
        "idempotentReplay": result["outcome"] == "ALREADY_RELEASED",
        "storageBackend": repo.backend_name,
    }
