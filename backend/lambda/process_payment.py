
"""
Payment processing function for the order automation system.
Simulates payment authorization without processing real money.
"""

def lambda_handler(event, context):

    order_id = event.get("orderId")
    amount = event.get("totalAmount")

    if not order_id or not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount <= 0:
        return {
            "status": "PAYMENT_REJECTED",
            "reason": "Invalid order or payment amount"
        }

    # Simulated payment authorization
    if amount > 100000:
        return {
            "status": "PAYMENT_REJECTED",
            "orderId": order_id,
            "reason": "Payment amount exceeds transaction limit"
        }

    return {
        "status": "PAYMENT_SUCCESS",
        "orderId": order_id,
        "amount": amount,
        "transactionId": f"TXN-{order_id}",
        "message": "Payment authorized successfully"
    }
