"""
Canonical product catalog and pricing utilities for OrderFlow backend Lambdas.

Authoritative product prices and simulated initial inventory levels live here so
validation, inventory checks, and pricing calculations share one source of truth.
"""

CURRENCY = "INR"
PAYMENT_TRANSACTION_LIMIT = 100000

PRODUCT_CATALOG = {
    "LAPTOP001": {
        "productId": "LAPTOP001",
        "name": "Laptop",
        "unitPrice": 65000,
        "initialStock": 10,
    },
    "MONITOR001": {
        "productId": "MONITOR001",
        "name": "Monitor",
        "unitPrice": 18000,
        "initialStock": 5,
    },
    "KEYBOARD001": {
        "productId": "KEYBOARD001",
        "name": "Keyboard",
        "unitPrice": 3500,
        "initialStock": 15,
    },
    "HEADPHONE001": {
        "productId": "HEADPHONE001",
        "name": "Headphones",
        "unitPrice": 4500,
        "initialStock": 20,
    },
    "MOUSE001": {
        "productId": "MOUSE001",
        "name": "Mouse",
        "unitPrice": 1200,
        "initialStock": 25,
    },
}

INVENTORY = {
    product_id: details["initialStock"]
    for product_id, details in PRODUCT_CATALOG.items()
}


def get_product(product_id):
    """Return catalog metadata for product_id, or None if not found."""
    if not isinstance(product_id, str):
        return None
    return PRODUCT_CATALOG.get(product_id.strip())


def calculate_order_total(items):
    """
    Calculate authoritative order total in INR from catalog unit prices.

    Assumes items have already been validated as dicts with known productId
    and positive integer quantity.
    """
    total = 0
    for item in items:
        product = PRODUCT_CATALOG[item["productId"].strip()]
        total += product["unitPrice"] * item["quantity"]
    return total
