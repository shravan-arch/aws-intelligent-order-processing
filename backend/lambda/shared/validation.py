"""
Shared input-validation primitives for OrderFlow AWS Lambda handlers.

Guards against common JSON/Python edge cases such as boolean-as-int coercion,
non-finite floats (NaN/Infinity), whitespace-only identifiers, and malformed
nested item objects.
"""

import math


def is_non_empty_string(value):
    """Return True if value is a str containing at least one non-whitespace char."""
    return isinstance(value, str) and bool(value.strip())


def is_valid_positive_int(value):
    """Return True if value is an int > 0 and strictly not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def is_valid_positive_amount(value):
    """Return True if value is a finite int/float > 0 and strictly not a bool."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value > 0


def normalize_and_validate_items(items, catalog=None):
    """
    Validate a list of order item dicts and return (normalized_items, error_reason).

    When catalog is provided, every productId must exist in catalog.
    """
    if not isinstance(items, list) or not items:
        return None, "Order must contain at least one item"

    normalized = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            return None, f"Order item at index {index} must be an object"

        product_id = item.get("productId")
        quantity = item.get("quantity")

        if not is_non_empty_string(product_id):
            return None, "Invalid product ID or quantity"

        clean_product_id = product_id.strip()

        if catalog is not None and clean_product_id not in catalog:
            return None, f"Unknown product ID: {clean_product_id}"

        if not is_valid_positive_int(quantity):
            return None, "Invalid product ID or quantity"

        normalized.append({
            "productId": clean_product_id,
            "quantity": quantity,
        })

    return normalized, None


def aggregate_item_quantities(items):
    """
    Aggregate quantities for duplicate productId entries while preserving order.

    Returns a dict mapping productId -> total requested quantity.
    """
    aggregated = {}
    for item in items:
        product_id = item["productId"]
        aggregated[product_id] = aggregated.get(product_id, 0) + item["quantity"]
    return aggregated
