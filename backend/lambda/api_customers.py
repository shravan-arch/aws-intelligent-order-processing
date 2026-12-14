"""
API Gateway handler for Customer Management:
  - GET /customers
  - POST /customers
  - GET /customers/{customerId}
  - PUT /customers/{customerId}
"""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.http import (
    extract_http_method,
    extract_path_param,
    json_response,
    parse_json_body,
    sanitize_order,
)
from shared.repository import (
    AuthenticationError,
    CustomerNotFoundError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


LOGGER = logging.getLogger(__name__)


def _validate_customer_fields(body, require_id=True):
    customer_id = body.get("customerId")
    name = body.get("name")
    email = body.get("email", "")
    phone = body.get("phone", "")
    company = body.get("company", "")
    notes = body.get("notes", "")

    if require_id and not is_non_empty_string(customer_id):
        return None, "customerId is required"
    if not is_non_empty_string(name):
        return None, "Customer name is required"
    for field_name, val in [("email", email), ("phone", phone), ("company", company), ("notes", notes)]:
        if val is not None and not isinstance(val, str):
            return None, f"{field_name} must be a string"

    if email and "@" not in email:
        return None, "Please enter a valid email address"

    data = {
        "name": name.strip(),
        "email": (email or "").strip(),
        "phone": (phone or "").strip(),
        "company": (company or "").strip(),
        "notes": (notes or "").strip(),
    }
    if is_non_empty_string(customer_id):
        data["customerId"] = customer_id.strip()
    return data, None


def lambda_handler(event, context, repository=None):
    """Handle customer listing, details, creation, and editing scoped by owner."""
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]
        actor_label = auth_ctx.get("name") or auth_ctx.get("email") or owner_id

        method = extract_http_method(event)
        customer_id = extract_path_param(event, "customerId")

        if method == "GET" and customer_id:
            result = repo.get_customer(customer_id, owner_id=owner_id)
            if result is None:
                return json_response(404, {"error": f"Customer not found: {customer_id}"})
            return json_response(
                200,
                {
                    "customer": result["customer"],
                    "orders": [sanitize_order(o) for o in result["orders"]],
                },
            )

        if method == "GET":
            customers = repo.list_customers(owner_id=owner_id)
            return json_response(200, {"customers": customers, "count": len(customers)})

        if method == "POST":
            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})
            data, val_err = _validate_customer_fields(body, require_id=True)
            if val_err:
                return json_response(400, {"error": val_err})

            existing = repo.get_customer(data["customerId"], owner_id=owner_id)
            if existing is not None:
                return json_response(
                    409, {"error": f"Customer ID {data['customerId']} already exists"}
                )

            record, _created = repo.upsert_customer(data, owner_id=owner_id, create_only=True)
            try:
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="CUSTOMER_CREATED",
                    actor_id=owner_id,
                    actor_label=actor_label,
                    summary=f"Created customer {record['name']} ({record['customerId']})",
                    related_type="CUSTOMER",
                    related_id=record["customerId"],
                )
            except Exception:  # noqa: BLE001
                LOGGER.warning("Non-blocking activity log failed on customer create")
            enriched = repo.get_customer(record["customerId"], owner_id=owner_id)
            return json_response(201, {"customer": enriched["customer"]})

        if method in ("PUT", "PATCH") and customer_id:
            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})
            data, val_err = _validate_customer_fields(body, require_id=False)
            if val_err:
                return json_response(400, {"error": val_err})
            data["customerId"] = customer_id
            data["requireExisting"] = True

            record, _ = repo.upsert_customer(data, owner_id=owner_id, create_only=False)
            try:
                repo.record_activity(
                    owner_id=owner_id,
                    event_type="CUSTOMER_UPDATED",
                    actor_id=owner_id,
                    actor_label=actor_label,
                    summary=f"Updated customer {record['name']} ({customer_id})",
                    related_type="CUSTOMER",
                    related_id=customer_id,
                )
            except Exception:  # noqa: BLE001
                LOGGER.warning("Non-blocking activity log failed on customer update")
            enriched = repo.get_customer(customer_id, owner_id=owner_id)
            return json_response(200, {"customer": enriched["customer"]})

        return json_response(405, {"error": "Method not allowed"})
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except CustomerNotFoundError as exc:
        return json_response(404, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in customers API")
        return json_response(503, {"error": "Customer service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in customers API")
        return json_response(500, {"error": "Internal server error"})
