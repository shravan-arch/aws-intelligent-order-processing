"""API Gateway handler for GET /orders and GET /orders/{orderId}."""

import logging
import os
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.http import (
    extract_path_param,
    extract_query_params,
    json_response,
    sanitize_order,
)
from shared.repository import (
    AuthenticationError,
    InvalidPaginationTokenError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository
from shared.step_functions import WorkflowClientError, resolve_workflow_client
from update_order_status import VALID_ORDER_STATUSES


LOGGER = logging.getLogger(__name__)


def _safe_describe_workflow_status(execution_arn, workflow_client):
    """Best-effort workflow status lookup; returns None if unavailable or unknown."""
    if not execution_arn:
        return None
    if workflow_client is None and not os.environ.get("STATE_MACHINE_ARN"):
        return None
    try:
        sfn = resolve_workflow_client(workflow_client)
        info = sfn.describe_execution(execution_arn)
        status = info.get("status")
        return None if status in (None, "UNKNOWN") else status
    except WorkflowClientError:
        LOGGER.warning("Unable to describe execution %s", execution_arn)
        return None


def _handle_get_order(order_id, repo, workflow_client, owner_id):
    order = repo.get_order(order_id, owner_id=owner_id)
    exec_meta = repo.get_execution_metadata(order_id)
    execution_arn = (order.get("executionArn") if order else None) or (
        exec_meta.get("executionArn") if exec_meta else None
    )

    if order is None:
        # Ensure we don't expose another owner's order via exec_meta
        unscoped_order = repo.get_order(order_id)
        if unscoped_order is None and exec_meta and execution_arn:
            wf_status = _safe_describe_workflow_status(execution_arn, workflow_client) or "RUNNING"
            derived_order_status = (
                "FAILED" if wf_status in ("FAILED", "TIMED_OUT", "ABORTED") else "PENDING"
            )
            return json_response(
                200,
                {
                    "order": {
                        "orderId": order_id,
                        "status": derived_order_status,
                        "workflowStatus": wf_status,
                        "executionArn": execution_arn,
                    }
                },
            )
        return json_response(404, {"error": "Order not found", "orderId": order_id})

    payment = repo.get_payment_by_order(order_id)
    wf_status = _safe_describe_workflow_status(execution_arn, workflow_client)
    return json_response(
        200,
        {
            "order": sanitize_order(
                order,
                payment=payment,
                execution_arn=execution_arn,
                execution_status=wf_status,
            )
        },
    )


def _handle_list_orders(event, repo, owner_id):
    query = extract_query_params(event)

    status_filter = query.get("status")
    if status_filter is not None:
        status_filter = str(status_filter).strip()
        if not status_filter or status_filter not in VALID_ORDER_STATUSES:
            return json_response(400, {"error": f"Invalid status filter: {status_filter}"})

    limit = 50
    if "limit" in query and query["limit"] is not None:
        raw_limit = query["limit"]
        if isinstance(raw_limit, bool):
            return json_response(400, {"error": "limit must be an integer between 1 and 100"})
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return json_response(400, {"error": "limit must be an integer between 1 and 100"})
        if limit < 1 or limit > 100:
            return json_response(400, {"error": "limit must be an integer between 1 and 100"})

    next_token = query.get("nextToken")
    if next_token is not None:
        next_token = str(next_token).strip()
        if not next_token:
            return json_response(400, {"error": "nextToken must not be empty"})

    try:
        page = repo.list_orders_page(
            status=status_filter, limit=limit, next_token=next_token, owner_id=owner_id
        )
    except InvalidPaginationTokenError:
        return json_response(400, {"error": "Invalid nextToken pagination cursor"})

    sanitized = []
    for order in page["orders"]:
        exec_meta = repo.get_execution_metadata(order["orderId"])
        execution_arn = order.get("executionArn") or (
            exec_meta.get("executionArn") if exec_meta else None
        )
        sanitized.append(sanitize_order(order, execution_arn=execution_arn))

    response_payload = {"orders": sanitized, "count": len(sanitized)}
    if page.get("nextToken"):
        response_payload["nextToken"] = page["nextToken"]
    return json_response(200, response_payload)


def lambda_handler(event, context, repository=None, workflow_client=None):
    """Retrieve a single order by orderId or list persisted orders."""
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]
        path_params = event.get("pathParameters") if isinstance(event, dict) else None
        if isinstance(path_params, dict) and "orderId" in path_params:
            order_id = extract_path_param(event, "orderId")
            if order_id is None:
                return json_response(400, {"error": "orderId must be a non-empty string"})
            return _handle_get_order(order_id, repo, workflow_client, owner_id)
        return _handle_list_orders(event, repo, owner_id)
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in GET /orders")
        return json_response(503, {"error": "Order retrieval service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in GET /orders")
        return json_response(500, {"error": "Internal server error"})
