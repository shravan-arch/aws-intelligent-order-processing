
def lambda_handler(event, context):
    """
    Validate incoming customer orders.
    """

    required_fields = ["orderId", "customerId", "items", "totalAmount"]

    missing_fields = [
        field for field in required_fields
        if field not in event
    ]

    if missing_fields:
        return {
            "status": "REJECTED",
            "reason": "Missing required fields",
            "missingFields": missing_fields
        }

    if not isinstance(event["items"], list) or not event["items"]:
        return {
            "status": "REJECTED",
            "reason": "Order must contain at least one item"
        }

    if not isinstance(event["totalAmount"], (int, float)) or event["totalAmount"] <= 0:
        return {
            "status": "REJECTED",
            "reason": "Invalid order amount"
        }

    return {
        "status": "VALIDATED",
        "orderId": event["orderId"],
        "customerId": event["customerId"],
        "items": event["items"],
        "totalAmount": event["totalAmount"],
        "message": "Order validation successful"
    }
