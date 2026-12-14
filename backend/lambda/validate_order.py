"""Order validation AWS Lambda handler for OrderFlow."""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import CURRENCY, PRODUCT_CATALOG, calculate_order_total
from shared.validation import (
    is_non_empty_string,
    is_valid_positive_amount,
    normalize_and_validate_items,
)


def lambda_handler(event, context):
    """
    Validate incoming customer orders and compute authoritative catalog total.
    """
    if not isinstance(event, dict):
        return {
            "status": "REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    required_fields = ["orderId", "customerId", "items"]
    missing_fields = [field for field in required_fields if field not in event]
    if missing_fields:
        return {
            "status": "REJECTED",
            "reason": "Missing required fields",
            "missingFields": missing_fields,
        }

    order_id = event["orderId"]
    customer_id = event["customerId"]

    if not is_non_empty_string(order_id) or not is_non_empty_string(customer_id):
        return {
            "status": "REJECTED",
            "reason": "Invalid orderId or customerId",
        }

    if "totalAmount" in event and not is_valid_positive_amount(event["totalAmount"]):
        return {
            "status": "REJECTED",
            "reason": "Invalid order amount",
        }

    normalized_items, items_error = normalize_and_validate_items(
        event["items"], catalog=PRODUCT_CATALOG
    )
    if items_error:
        return {
            "status": "REJECTED",
            "reason": items_error,
        }

    authoritative_total = calculate_order_total(normalized_items)

    response = {
        "status": "VALIDATED",
        "orderId": order_id.strip(),
        "customerId": customer_id.strip(),
        "items": normalized_items,
        "totalAmount": authoritative_total,
        "currency": CURRENCY,
        "message": "Order validation successful",
    }
    if is_non_empty_string(event.get("customerName")):
        response["customerName"] = event["customerName"].strip()
    if is_non_empty_string(event.get("ownerId")):
        response["ownerId"] = event["ownerId"].strip()
    return response
