"""
API Gateway handler for Products & Inventory workspace:
  - GET /products
  - GET /products/{productId}
  - POST /products/{productId}/adjust-stock
"""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.catalog import (
    CURRENCY,
    PAYMENT_TRANSACTION_LIMIT,
    PRODUCT_CATALOG,
    compute_stock_status,
)
from shared.http import (
    extract_http_method,
    extract_path_param,
    extract_raw_path,
    json_response,
    parse_json_body,
)
from shared.repository import (
    AuthenticationError,
    InsufficientStockError,
    ProductNotFoundError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


LOGGER = logging.getLogger(__name__)


def _build_product_dto(details, stock_info):
    available = stock_info.get("availableStock", 0)
    reserved = stock_info.get("reservedStock", 0)
    threshold = details.get("lowStockThreshold", 5)
    return {
        "productId": details["productId"],
        "name": details["name"],
        "category": details.get("category", "Hardware"),
        "description": details.get("description", ""),
        "imageUrl": details.get("imageUrl", ""),
        "unitPrice": details["unitPrice"],
        "currency": CURRENCY,
        "availableStock": available,
        "reservedStock": reserved,
        "lowStockThreshold": threshold,
        "stockStatus": compute_stock_status(available, threshold),
        "updatedAt": stock_info.get("updatedAt"),
    }


def lambda_handler(event, context, repository=None):
    """Handle product catalog listing, product details, and stock adjustments."""
    try:
        repo = repository if repository is not None else get_repository()
        method = extract_http_method(event)
        raw_path = extract_raw_path(event)
        product_id = extract_path_param(event, "productId")

        # GET /products is readable with optional auth (enforced if ORDERFLOW_AUTH_REQUIRED=true)
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]

        if method == "POST" and product_id and raw_path.endswith("/adjust-stock"):
            if product_id not in PRODUCT_CATALOG:
                return json_response(404, {"error": f"Product not found: {product_id}"})

            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})

            delta = body.get("delta")
            reason = body.get("reason")
            if (
                isinstance(delta, bool)
                or not isinstance(delta, int)
                or delta == 0
                or abs(delta) > 10000
            ):
                return json_response(
                    400, {"error": "delta must be a non-zero integer between -10000 and 10000"}
                )
            if not is_non_empty_string(reason):
                return json_response(400, {"error": "Adjustment reason is required"})

            actor_label = auth_ctx.get("name") or auth_ctx.get("email") or owner_id
            adjusted = repo.adjust_inventory_stock(
                product_id=product_id,
                delta=delta,
                reason=reason.strip(),
                actor_id=owner_id,
                owner_id=owner_id,
            )

            try:
                details = PRODUCT_CATALOG[product_id]
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="INVENTORY_ADJUSTED",
                    actor_id=owner_id,
                    actor_label=actor_label,
                    summary=f"Adjusted {details['name']} ({product_id}) stock by {delta:+d} ({reason.strip()})",
                    related_type="PRODUCT",
                    related_id=product_id,
                    details={"delta": delta, "newStock": adjusted["availableStock"]},
                )
                threshold = details.get("lowStockThreshold", 5)
                if compute_stock_status(adjusted["availableStock"], threshold) != "IN_STOCK":
                    repo.create_notification(
                        owner_id=owner_id,
                        event_type="LOW_STOCK",
                        title=f"Low stock alert: {details['name']}",
                        message=f"{details['name']} ({product_id}) now has {adjusted['availableStock']} units in stock.",
                        severity="warning" if adjusted["availableStock"] > 0 else "error",
                        related_type="PRODUCT",
                        related_id=product_id,
                    )
            except Exception:  # noqa: BLE001
                LOGGER.warning("Non-blocking audit/notification failed after stock adjustment")

            dto = _build_product_dto(
                PRODUCT_CATALOG[product_id],
                {
                    "availableStock": adjusted["availableStock"],
                    "reservedStock": adjusted["reservedStock"],
                    "updatedAt": adjusted["updatedAt"],
                },
            )
            return json_response(200, {"product": dto, "movement": adjusted["movement"]})

        if method == "GET" and product_id:
            if product_id not in PRODUCT_CATALOG:
                return json_response(404, {"error": f"Product not found: {product_id}"})
            repo.ensure_catalog_inventory([product_id])
            stock_map = repo.get_inventory([product_id])
            movements = repo.list_stock_movements(product_id=product_id, limit=30)
            return json_response(
                200,
                {
                    "product": _build_product_dto(
                        PRODUCT_CATALOG[product_id], stock_map.get(product_id, {})
                    ),
                    "movements": movements,
                },
            )

        repo.ensure_catalog_inventory(PRODUCT_CATALOG.keys())
        stock_map = repo.get_inventory(PRODUCT_CATALOG.keys())
        products = [
            _build_product_dto(details, stock_map.get(pid, {}))
            for pid, details in PRODUCT_CATALOG.items()
        ]
        movements = repo.list_stock_movements(limit=20)
        return json_response(
            200,
            {
                "currency": CURRENCY,
                "paymentTransactionLimit": PAYMENT_TRANSACTION_LIMIT,
                "products": products,
                "recentMovements": movements,
            },
        )
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except ProductNotFoundError as exc:
        return json_response(404, {"error": str(exc)})
    except InsufficientStockError as exc:
        return json_response(400, {"error": str(exc)})
    except RepositoryConfigurationError:
        LOGGER.exception("Storage backend misconfigured while handling products")
        return json_response(503, {"error": "Product inventory service is unavailable"})
    except RepositoryError:
        LOGGER.exception("Repository failure while handling products")
        return json_response(503, {"error": "Unable to process product inventory request"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in products API")
        return json_response(500, {"error": "Internal server error"})
