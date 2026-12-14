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
        try:
            owner_id = updated.get("ownerId", "workspace-default")
            if clean_status == "COMPLETED":
                repo.create_notification(
                    owner_id=owner_id,
                    event_type="ORDER_COMPLETED",
                    title=f"Order {clean_order_id} completed",
                    message=f"Payment authorized and order {clean_order_id} completed (₹{updated.get('totalAmount', 0):,}).",
                    severity="success",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="ORDER_COMPLETED",
                    actor_id="saga-workflow",
                    actor_label="OrderFlow Saga",
                    summary=f"Order {clean_order_id} completed",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
            elif clean_status == "PAYMENT_REJECTED":
                repo.create_notification(
                    owner_id=owner_id,
                    event_type="PAYMENT_REJECTED",
                    title=f"Payment rejected for {clean_order_id}",
                    message=f"Payment authorization failed for order {clean_order_id}; reserved inventory was released.",
                    severity="error",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="PAYMENT_REJECTED",
                    actor_id="saga-workflow",
                    actor_label="OrderFlow Saga",
                    summary=f"Payment rejected for {clean_order_id} and inventory compensated",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
            elif clean_status == "OUT_OF_STOCK":
                repo.create_notification(
                    owner_id=owner_id,
                    event_type="INSUFFICIENT_STOCK",
                    title=f"Insufficient stock for {clean_order_id}",
                    message=f"Order {clean_order_id} could not reserve requested inventory.",
                    severity="warning",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="ORDER_FAILED",
                    actor_id="saga-workflow",
                    actor_label="OrderFlow Saga",
                    summary=f"Order {clean_order_id} failed due to insufficient inventory",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
            elif clean_status in ("FAILED", "REJECTED"):
                repo.create_notification(
                    owner_id=owner_id,
                    event_type="WORKFLOW_FAILURE",
                    title=f"Workflow failed for {clean_order_id}",
                    message=f"Order {clean_order_id} ended with status {clean_status}.",
                    severity="error",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="WORKFLOW_FAILURE",
                    actor_id="saga-workflow",
                    actor_label="OrderFlow Saga",
                    summary=f"Order {clean_order_id} failed with status {clean_status}",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
        except Exception:  # noqa: BLE001
            pass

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
