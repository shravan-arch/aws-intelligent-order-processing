"""Order persistence AWS Lambda handler for OrderFlow."""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import CURRENCY, PRODUCT_CATALOG, calculate_order_total
from shared.repository import compute_request_hash
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string, normalize_and_validate_items


def lambda_handler(event, context):
    """
    Persist a validated order idempotently with initial PROCESSING status.
    """
    if not isinstance(event, dict):
        return {
            "status": "REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    order_id = event.get("orderId")
    customer_id = event.get("customerId")
    if not is_non_empty_string(order_id) or not is_non_empty_string(customer_id):
        return {
            "status": "REJECTED",
            "reason": "Invalid orderId or customerId",
        }

    normalized_items, items_error = normalize_and_validate_items(
        event.get("items"), catalog=PRODUCT_CATALOG
    )
    if items_error:
        return {
            "status": "REJECTED",
            "reason": items_error,
        }

    clean_order_id = order_id.strip()
    clean_customer_id = customer_id.strip()
    authoritative_total = calculate_order_total(normalized_items)

    order_record = {
        "orderId": clean_order_id,
        "customerId": clean_customer_id,
        "items": normalized_items,
        "totalAmount": authoritative_total,
        "currency": CURRENCY,
        "status": "PROCESSING",
    }
    if is_non_empty_string(event.get("customerName")):
        order_record["customerName"] = event["customerName"].strip()
    if is_non_empty_string(event.get("ownerId")):
        order_record["ownerId"] = event["ownerId"].strip()

    request_hash = compute_request_hash(
        {
            "orderId": clean_order_id,
            "customerId": clean_customer_id,
            "items": normalized_items,
            "totalAmount": authoritative_total,
            "currency": CURRENCY,
        }
    )

    repo = get_repository()
    result = repo.create_order_idempotent(order_record, request_hash)
    outcome = result["outcome"]
    stored_order = result["order"]

    if outcome == "IDEMPOTENCY_CONFLICT":
        return {
            "status": "IDEMPOTENCY_CONFLICT",
            "orderId": clean_order_id,
            "orderStatus": stored_order["status"],
            "reason": "Order ID already exists with different payload",
            "storageBackend": repo.backend_name,
        }

    if outcome == "DUPLICATE_ORDER":
        return {
            "status": "DUPLICATE_ORDER",
            "orderId": clean_order_id,
            "orderStatus": stored_order["status"],
            "totalAmount": stored_order["totalAmount"],
            "currency": stored_order["currency"],
            "idempotentReplay": True,
            "order": stored_order,
            "storageBackend": repo.backend_name,
        }

    try:
        owner_id = stored_order.get("ownerId", "workspace-default")
        repo.record_activity(
            owner_id=owner_id,
            event_type="ORDER_CREATED",
            actor_id=clean_customer_id,
            actor_label=stored_order.get("customerName") or clean_customer_id,
            summary=f"Order {clean_order_id} created (₹{authoritative_total:,} INR)",
            related_type="ORDER",
            related_id=clean_order_id,
        )
    except Exception:  # noqa: BLE001
        pass

    return {
        "status": "CREATED",
        "orderId": clean_order_id,
        "orderStatus": stored_order["status"],
        "totalAmount": stored_order["totalAmount"],
        "currency": stored_order["currency"],
        "createdAt": stored_order["createdAt"],
        "idempotentReplay": False,
        "storageBackend": repo.backend_name,
    }
