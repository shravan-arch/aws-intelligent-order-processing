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
        "category": "Computing",
        "description": "14-inch business ultrabook with 16GB RAM and 512GB NVMe SSD.",
        "imageUrl": "/products/laptop.svg",
        "unitPrice": 65000,
        "initialStock": 10,
        "lowStockThreshold": 4,
    },
    "MONITOR001": {
        "productId": "MONITOR001",
        "name": "Monitor",
        "category": "Displays",
        "description": "27-inch 4K IPS workstation monitor with USB-C docking.",
        "imageUrl": "/products/monitor.svg",
        "unitPrice": 18000,
        "initialStock": 5,
        "lowStockThreshold": 3,
    },
    "KEYBOARD001": {
        "productId": "KEYBOARD001",
        "name": "Keyboard",
        "category": "Peripherals",
        "description": "Mechanical wireless keyboard with tactile low-profile switches.",
        "imageUrl": "/products/keyboard.svg",
        "unitPrice": 3500,
        "initialStock": 15,
        "lowStockThreshold": 5,
    },
    "HEADPHONE001": {
        "productId": "HEADPHONE001",
        "name": "Headphones",
        "category": "Audio",
        "description": "Active noise-cancelling studio headset for distributed teams.",
        "imageUrl": "/products/headphones.svg",
        "unitPrice": 4500,
        "initialStock": 20,
        "lowStockThreshold": 5,
    },
    "MOUSE001": {
        "productId": "MOUSE001",
        "name": "Mouse",
        "category": "Peripherals",
        "description": "Ergonomic precision wireless mouse with dual-mode connectivity.",
        "imageUrl": "/products/mouse.svg",
        "unitPrice": 1200,
        "initialStock": 25,
        "lowStockThreshold": 6,
    },
}

INVENTORY = {
    product_id: details["initialStock"]
    for product_id, details in PRODUCT_CATALOG.items()
}


def compute_stock_status(available_stock, low_stock_threshold=5):
    """Classify inventory level into IN_STOCK, LOW_STOCK, or OUT_OF_STOCK."""
    if available_stock <= 0:
        return "OUT_OF_STOCK"
    if available_stock <= low_stock_threshold:
        return "LOW_STOCK"
    return "IN_STOCK"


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
