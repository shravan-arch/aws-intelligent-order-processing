"""Order status persistence AWS Lambda handler for OrderFlow Saga workflow."""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.repository import OrderNotFoundError
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


VALID_ORDER_STATUSES = {
    "PENDING",
    "VALIDATED",
    "PROCESSING",
    "COMPLETED",
    "REJECTED",
    "OUT_OF_STOCK",
    "PAYMENT_REJECTED",
    "FAILED",
}


def lambda_handler(event, context):
    """Persist order status transitions and failure/completion metadata."""
    if not isinstance(event, dict):
        return {
            "status": "REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    order_id = event.get("orderId")
    target_status = event.get("status")

    if not is_non_empty_string(order_id):
        return {
            "status": "REJECTED",
            "reason": "Invalid orderId",
        }

    if not is_non_empty_string(target_status) or target_status.strip() not in VALID_ORDER_STATUSES:
        return {
            "status": "REJECTED",
            "orderId": order_id.strip(),
            "reason": f"Unsupported order status: {target_status}",
        }

    clean_order_id = order_id.strip()
    clean_status = target_status.strip()

    details = {}
    if is_non_empty_string(event.get("message")):
        details["message"] = event["message"].strip()
    if is_non_empty_string(event.get("reason")):
        details["reason"] = event["reason"].strip()
    if "details" in event and event["details"] is not None:
        details["payload"] = event["details"]

    repo = get_repository()
    try:
        updated = repo.update_order_status(
            clean_order_id,
            clean_status,
            details=details if details else None,
        )
        return {
            "status": "UPDATED",
            "orderId": clean_order_id,
            "orderStatus": updated["status"],
            "updatedAt": updated["updatedAt"],
            "storageBackend": repo.backend_name,
        }
    except OrderNotFoundError as exc:
        return {
            "status": "NOT_FOUND",
            "orderId": clean_order_id,
            "reason": str(exc),
            "storageBackend": repo.backend_name,
        }
