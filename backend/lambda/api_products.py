"""API Gateway handler for GET /products."""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.catalog import CURRENCY, PAYMENT_TRANSACTION_LIMIT, PRODUCT_CATALOG
from shared.http import json_response
from shared.repository import RepositoryConfigurationError, RepositoryError
from shared.repository_factory import get_repository


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None):
    """Return canonical product catalogue with persisted available stock."""
    try:
        repo = repository if repository is not None else get_repository()
        stock_map = repo.get_inventory(PRODUCT_CATALOG.keys())
        products = []
        for product_id, details in PRODUCT_CATALOG.items():
            stock_info = stock_map.get(product_id, {})
            products.append(
                {
                    "productId": details["productId"],
                    "name": details["name"],
                    "unitPrice": details["unitPrice"],
                    "currency": CURRENCY,
                    "availableStock": stock_info.get("availableStock", 0),
                }
            )
        return json_response(
            200,
            {
                "currency": CURRENCY,
                "paymentTransactionLimit": PAYMENT_TRANSACTION_LIMIT,
                "products": products,
            },
        )
    except RepositoryConfigurationError:
        LOGGER.exception("Storage backend misconfigured while listing products")
        return json_response(503, {"error": "Product inventory service is unavailable"})
    except RepositoryError:
        LOGGER.exception("Repository failure while listing products")
        return json_response(503, {"error": "Unable to retrieve product catalog"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in GET /products")
        return json_response(500, {"error": "Internal server error"})
