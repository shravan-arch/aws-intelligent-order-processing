"""
Payment processing function for the order automation system.
Simulates payment authorization without processing real money.
"""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import CURRENCY, PAYMENT_TRANSACTION_LIMIT
from shared.validation import is_non_empty_string, is_valid_positive_amount


def lambda_handler(event, context):
    """Authorize simulated payment for a validated order."""
    if not isinstance(event, dict):
        return {
            "status": "PAYMENT_REJECTED",
            "reason": "Invalid event payload; expected JSON object",
        }

    order_id = event.get("orderId")
    amount = event.get("totalAmount")

    if not is_non_empty_string(order_id) or not is_valid_positive_amount(amount):
        return {
            "status": "PAYMENT_REJECTED",
            "reason": "Invalid order or payment amount",
        }

    clean_order_id = order_id.strip()

    # Simulated payment authorization
    if amount > PAYMENT_TRANSACTION_LIMIT:
        return {
            "status": "PAYMENT_REJECTED",
            "orderId": clean_order_id,
            "reason": "Payment amount exceeds transaction limit",
        }

    return {
        "status": "PAYMENT_SUCCESS",
        "orderId": clean_order_id,
        "amount": amount,
        "currency": CURRENCY,
        "transactionId": f"TXN-{clean_order_id}",
        "message": "Payment authorized successfully",
    }
