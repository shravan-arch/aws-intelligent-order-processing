"""
HTTP and API Gateway event/response utilities for OrderFlow API handlers.

Supports both API Gateway HTTP API (v2.0) and REST API (v1.0) event formats
while ensuring safe error formatting without leaking internals or stack traces.
"""

import base64
import json


SAFE_HEADERS = {
    "Content-Type": "application/json",
    "Cache-Control": "no-store",
}

VALID_WORKFLOW_TERMINAL_STATUSES = {
    "FAILED",
    "REJECTED",
    "OUT_OF_STOCK",
    "PAYMENT_REJECTED",
}


def json_response(status_code, payload):
    """Build a standard API Gateway JSON proxy response."""
    return {
        "statusCode": status_code,
        "headers": dict(SAFE_HEADERS),
        "body": json.dumps(payload),
    }


def _reject_non_finite_json_constant(constant):
    raise ValueError(f"Non-standard JSON constant not allowed: {constant}")


def parse_json_body(event):
    """
    Parse and validate JSON object body from an API Gateway event.

    Returns (data_dict, error_message). On failure, data_dict is None.
    """
    if not isinstance(event, dict):
        return None, "Invalid request event"

    raw_body = event.get("body")
    if raw_body is None:
        return None, "Request body is required"

    if isinstance(raw_body, dict):
        return raw_body, None

    if not isinstance(raw_body, str):
        return None, "Request body must be a JSON object"

    if not raw_body.strip():
        return None, "Request body is required"

    text = raw_body
    if event.get("isBase64Encoded"):
        try:
            text = base64.b64decode(raw_body).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None, "Malformed base64-encoded request body"

    try:
        parsed = json.loads(text, parse_constant=_reject_non_finite_json_constant)
    except (ValueError, TypeError):
        return None, "Malformed JSON in request body"

    if not isinstance(parsed, dict):
        return None, "Request body must be a JSON object"

    return parsed, None


def extract_path_param(event, name):
    """Extract and trim a path parameter from an API Gateway event."""
    if not isinstance(event, dict):
        return None
    params = event.get("pathParameters")
    if not isinstance(params, dict):
        return None
    value = params.get(name)
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def extract_query_params(event):
    """Return queryStringParameters dict safely."""
    if not isinstance(event, dict):
        return {}
    params = event.get("queryStringParameters")
    return params if isinstance(params, dict) else {}


def extract_http_method(event):
    """Extract uppercase HTTP method from API Gateway v1/v2 events."""
    if not isinstance(event, dict):
        return "GET"
    ctx_method = event.get("requestContext", {}).get("http", {}).get("method")
    if isinstance(ctx_method, str) and ctx_method:
        return ctx_method.upper()
    v1_method = event.get("httpMethod")
    if isinstance(v1_method, str) and v1_method:
        return v1_method.upper()
    return "GET"


def extract_raw_path(event):
    """Extract normalized request path from API Gateway v1/v2 events."""
    if not isinstance(event, dict):
        return "/"
    raw_path = (
        event.get("rawPath")
        or event.get("path")
        or event.get("requestContext", {}).get("http", {}).get("path")
        or "/"
    )
    if not isinstance(raw_path, str):
        return "/"
    return raw_path.rstrip("/") or "/"


def derive_workflow_status(order_status):
    """Map an OrderFlow order status to a Step Functions workflow status."""
    if order_status == "COMPLETED":
        return "SUCCEEDED"
    if order_status in VALID_WORKFLOW_TERMINAL_STATUSES:
        return "FAILED"
    if order_status in ("PENDING", "VALIDATED", "PROCESSING"):
        return "RUNNING"
    return "UNKNOWN"


def sanitize_payment(payment):
    """Return a safe payment DTO omitting internal keys."""
    if not isinstance(payment, dict):
        return None
    dto = {
        "transactionId": payment.get("transactionId"),
        "status": payment.get("status"),
        "amount": payment.get("amount"),
        "currency": payment.get("currency"),
        "simulated": bool(payment.get("simulated", True)),
        "createdAt": payment.get("createdAt"),
    }
    if payment.get("reason"):
        dto["reason"] = payment["reason"]
    return dto


def sanitize_order(order, payment=None, execution_arn=None, execution_status=None):
    """Return a clean public order DTO omitting internal persistence attributes."""
    if not isinstance(order, dict):
        return None

    status = order.get("status", "UNKNOWN")
    resolved_execution_arn = execution_arn or order.get("executionArn")
    resolved_wf_status = execution_status or derive_workflow_status(status)

    dto = {
        "orderId": order.get("orderId"),
        "customerId": order.get("customerId"),
        "items": order.get("items", []),
        "totalAmount": order.get("totalAmount"),
        "currency": order.get("currency", "INR"),
        "status": status,
        "workflowStatus": resolved_wf_status,
        "createdAt": order.get("createdAt"),
        "updatedAt": order.get("updatedAt"),
    }
    if order.get("customerName"):
        dto["customerName"] = order["customerName"]
    if resolved_execution_arn:
        dto["executionArn"] = resolved_execution_arn
    if isinstance(order.get("history"), list):
        dto["history"] = order["history"]
    if payment is not None:
        dto["payment"] = sanitize_payment(payment)
    return dto
