"""API Gateway handler for POST /orders."""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.http import derive_workflow_status, json_response, parse_json_body
from shared.repository import (
    AuthenticationError,
    RepositoryConfigurationError,
    RepositoryError,
    compute_request_hash,
)
from shared.repository_factory import get_repository
from shared.step_functions import (
    WorkflowConfigurationError,
    WorkflowExecutionError,
    resolve_workflow_client,
)
import validate_order


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None, workflow_client=None):
    """
    Authenticate caller, validate incoming order, enforce idempotency, and start Saga.
    """
    order_id = None
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]

        body, parse_error = parse_json_body(event)
        if parse_error:
            return json_response(400, {"error": parse_error})

        # Reuse validate_order directly so validation & catalog pricing live in one place
        validation = validate_order.lambda_handler(body, context)
        if validation.get("status") != "VALIDATED":
            error_payload = {"error": validation.get("reason", "Order validation failed")}
            if "missingFields" in validation:
                error_payload["missingFields"] = validation["missingFields"]
            return json_response(400, error_payload)

        order_id = validation["orderId"]
        request_hash = compute_request_hash(
            {
                "orderId": order_id,
                "customerId": validation["customerId"],
                "items": validation["items"],
                "totalAmount": validation["totalAmount"],
                "currency": validation["currency"],
            }
        )

        existing = repo.get_order(order_id)
        if existing is not None:
            if existing.get("ownerId", "workspace-default") != owner_id:
                return json_response(
                    409,
                    {
                        "error": "Order ID is unavailable",
                        "orderId": order_id,
                    },
                )
            if existing.get("requestHash") != request_hash:
                return json_response(
                    409,
                    {
                        "error": "Order ID already exists with different order details",
                        "orderId": order_id,
                    },
                )
            exec_meta = repo.get_execution_metadata(order_id)
            execution_arn = existing.get("executionArn") or (
                exec_meta.get("executionArn") if exec_meta else None
            )
            replay_payload = {
                "orderId": order_id,
                "status": existing["status"],
                "workflowStatus": derive_workflow_status(existing["status"]),
                "totalAmount": existing["totalAmount"],
                "currency": existing["currency"],
                "idempotentReplay": True,
            }
            if execution_arn:
                replay_payload["executionArn"] = execution_arn
            return json_response(200, replay_payload)

        sfn = resolve_workflow_client(workflow_client)
        # Pass the original client input (minus untrusted totalAmount) or validated payload
        workflow_input = {
            "orderId": order_id,
            "customerId": validation["customerId"],
            "items": validation["items"],
            "ownerId": owner_id,
        }
        if validation.get("customerName"):
            workflow_input["customerName"] = validation["customerName"]

        execution = sfn.start_execution(
            order_id=order_id,
            payload=workflow_input,
            request_hash=request_hash,
        )
        execution_arn = execution["executionArn"]
        try:
            repo.save_execution_metadata(order_id, execution_arn)
        except RepositoryError:
            LOGGER.warning("Unable to persist execution metadata for order %s", order_id)

        return json_response(
            202,
            {
                "orderId": order_id,
                "executionArn": execution_arn,
                "status": "PROCESSING",
                "workflowStatus": "RUNNING",
                "totalAmount": validation["totalAmount"],
                "currency": validation["currency"],
                "idempotentReplay": False,
            },
        )
    except WorkflowExecutionError as exc:
        if exc.is_already_exists:
            existing_order = repo.get_order(order_id)
            exec_meta = repo.get_execution_metadata(order_id)
            resolved_status = existing_order["status"] if existing_order else "PROCESSING"
            replay_payload = {
                "orderId": order_id,
                "status": resolved_status,
                "workflowStatus": derive_workflow_status(resolved_status),
                "totalAmount": existing_order["totalAmount"]
                if existing_order
                else validation["totalAmount"],
                "currency": existing_order["currency"]
                if existing_order
                else validation["currency"],
                "idempotentReplay": True,
            }
            resolved_arn = (
                (existing_order.get("executionArn") if existing_order else None)
                or (exec_meta.get("executionArn") if exec_meta else None)
            )
            if resolved_arn:
                replay_payload["executionArn"] = resolved_arn
            return json_response(200, replay_payload)
        LOGGER.exception("Failed to start Step Functions execution for order %s", order_id)
        return json_response(
            502,
            {
                "error": "Failed to start order processing workflow",
                "orderId": order_id,
            },
        )
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except WorkflowConfigurationError:
        LOGGER.exception("Workflow service misconfigured for POST /orders")
        return json_response(503, {"error": "Order workflow service is unavailable"})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in POST /orders for order %s", order_id)
        return json_response(503, {"error": "Order persistence service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in POST /orders")
        return json_response(500, {"error": "Internal server error"})
