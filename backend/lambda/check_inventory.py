
"""
Inventory checking function for the order processing system.

This version uses simulated inventory data.
It will later be deployed and invoked through AWS Lambda.
"""

INVENTORY = {
    "LAPTOP001": 10,
    "MOUSE001": 25,
    "KEYBOARD001": 15,
    "MONITOR001": 5,
    "HEADPHONE001": 20
}


def lambda_handler(event, context):
    """
    Check whether all requested products are available.
    """

    items = event.get("items", [])

    if not isinstance(items, list) or not items:
        return {
            "status": "REJECTED",
            "reason": "No order items provided"
        }

    checked_items = []
    unavailable_items = []

    for item in items:
        product_id = item.get("productId")
        quantity = item.get("quantity")

        if not product_id or not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            return {
                "status": "REJECTED",
                "reason": "Invalid product ID or quantity"
            }

        available_quantity = INVENTORY.get(product_id, 0)

        checked_items.append({
            "productId": product_id,
            "requestedQuantity": quantity,
            "availableQuantity": available_quantity
        })

        if quantity > available_quantity:
            unavailable_items.append(product_id)

    if unavailable_items:
        return {
            "status": "OUT_OF_STOCK",
            "unavailableItems": unavailable_items,
            "checkedItems": checked_items
        }

    return {
        "status": "AVAILABLE",
        "checkedItems": checked_items,
        "message": "All requested products are available"
    }
