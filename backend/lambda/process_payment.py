"""
Payment processing AWS Lambda handler for OrderFlow.

Simulates payment authorization without processing real money or calling a real
payment gateway. Generates unique transaction identifiers and enforces
idempotency and persistent transaction records via OrderFlowRepository.
"""

from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import CURRENCY, PAYMENT_TRANSACTION_LIMIT
from shared.repository import IdempotencyConflictError, compute_request_hash
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string, is_valid_positive_amount


def _evaluate_simulated_payment(_order_id, amount):
    """Evaluate simulated payment rules against the configured transaction limit."""
    if amount > PAYMENT_TRANSACTION_LIMIT:
        return "PAYMENT_REJECTED", "Payment amount exceeds transaction limit"
    return "PAYMENT_SUCCESS", None


def lambda_handler(event, context):
    """Authorize simulated payment idempotently and persist transaction record."""
    if not isinstance(event, dict):
        return {
            "status": "PAYMENT_REJECTED",
            "simulated": True,
            "reason": "Invalid event payload; expected JSON object",
        }

    order_id = event.get("orderId")
    amount = event.get("totalAmount")

    if not is_non_empty_string(order_id) or not is_valid_positive_amount(amount):
        return {
            "status": "PAYMENT_REJECTED",
            "simulated": True,
            "reason": "Invalid order or payment amount",
        }

    clean_order_id = order_id.strip()
    request_hash = compute_request_hash(
        {
            "orderId": clean_order_id,
            "amount": amount,
            "currency": CURRENCY,
        }
    )

    repo = get_repository()
    try:
        result = repo.process_payment_idempotent(
            order_id=clean_order_id,
            amount=amount,
            currency=CURRENCY,
            request_hash=request_hash,
            evaluator=_evaluate_simulated_payment,
        )
        result["storageBackend"] = repo.backend_name
        if not result.get("idempotentReplay"):
            try:
                existing_order = repo.get_order(clean_order_id)
                owner_id = (
                    existing_order.get("ownerId", "workspace-default")
                    if existing_order
                    else "workspace-default"
                )
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="PAYMENT_AUTHORIZED"
                    if result.get("status") == "PAYMENT_SUCCESS"
                    else "PAYMENT_REJECTED",
                    actor_id="payment-simulator",
                    actor_label="Simulated Payment Service",
                    summary=f"Payment {result.get('status')} for {clean_order_id} ({result.get('transactionId')})",
                    related_type="ORDER",
                    related_id=clean_order_id,
                )
            except Exception:  # noqa: BLE001
                pass
        return result
    except IdempotencyConflictError as exc:
        return {
            "status": "PAYMENT_REJECTED",
            "orderId": clean_order_id,
            "simulated": True,
            "reason": str(exc),
            "storageBackend": repo.backend_name,
        }
