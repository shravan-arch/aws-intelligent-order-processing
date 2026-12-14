"""
Local development HTTP server for OrderFlow (non-AWS, local integration only).

Exposes the OrderFlow API Gateway routes locally over HTTP using Python's
standard library and invokes the exact Lambda handlers and Step Functions ASL
Saga definition against the configured local repository (SQLite or memory).

Usage:
    python backend/local_server.py
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import sys
import threading
from urllib.parse import parse_qs, unquote, urlparse


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
ASL_PATH = ROOT / "step-functions" / "order-workflow.asl.json"

if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import api_account
import api_activity
import api_auth
import api_create_order
import api_customers
import api_get_orders
import api_notifications
import api_products
import check_inventory
import create_order
import process_payment
import release_inventory
import update_order_status
import validate_order
from shared.repository_factory import get_repository
from shared.step_functions import WorkflowExecutionError, build_execution_name


LOGGER = logging.getLogger("orderflow.local_server")


def _resolve_jsonpath(state_data, path):
    if path == "$":
        return state_data
    if not path.startswith("$."):
        raise ValueError(f"Unsupported JSONPath: {path}")
    current = state_data
    for part in path[2:].split("."):
        current = current[part]
    return current


def _resolve_parameters(params, state_data):
    if isinstance(params, dict):
        resolved = {}
        for key, value in params.items():
            if key.endswith(".$"):
                resolved[key[:-2]] = _resolve_jsonpath(state_data, value)
            else:
                resolved[key] = _resolve_parameters(value, state_data)
        return resolved
    if isinstance(params, list):
        return [_resolve_parameters(v, state_data) for v in params]
    return params


def execute_local_asl_saga(asl_definition, initial_input, handler_registry):
    """Execute the local Step Functions ASL state machine against Lambda handlers."""
    states = asl_definition["States"]
    current_name = asl_definition["StartAt"]
    state_data = json.loads(json.dumps(initial_input))

    for _ in range(100):
        state_def = states[current_name]
        state_type = state_def["Type"]

        if state_type == "Succeed":
            return {"status": "SUCCEEDED", "output": state_data}

        if state_type == "Fail":
            return {"status": "FAILED", "error": state_def["Error"], "output": state_data}

        if state_type == "Choice":
            next_state = state_def["Default"]
            for rule in state_def["Choices"]:
                val = _resolve_jsonpath(state_data, rule["Variable"])
                if "StringEquals" in rule and val == rule["StringEquals"]:
                    next_state = rule["Next"]
                    break
            current_name = next_state
            continue

        if state_type == "Task":
            params = _resolve_parameters(state_def["Parameters"], state_data)
            handler = handler_registry[params["FunctionName"]]
            payload = params["Payload"]

            retry_rules = state_def.get("Retry", [])
            max_attempts = 1
            retryable_errors = set()
            if retry_rules:
                max_attempts = retry_rules[0].get("MaxAttempts", 0) + 1
                retryable_errors = set(retry_rules[0].get("ErrorEquals", []))

            attempt = 0
            task_error = None
            task_result = None
            while attempt < max_attempts:
                attempt += 1
                try:
                    task_result = handler(payload, None)
                    task_error = None
                    break
                except Exception as exc:  # noqa: BLE001
                    task_error = exc
                    err_name = getattr(exc, "error_name", type(exc).__name__)
                    if err_name not in retryable_errors or attempt >= max_attempts:
                        break

            if task_error is not None:
                caught = False
                for catch_rule in state_def.get("Catch", []):
                    errs = set(catch_rule["ErrorEquals"])
                    err_name = getattr(task_error, "error_name", type(task_error).__name__)
                    if "States.ALL" in errs or err_name in errs:
                        result_key = catch_rule["ResultPath"].replace("$.", "")
                        state_data[result_key] = {"Error": err_name, "Cause": str(task_error)}
                        current_name = catch_rule["Next"]
                        caught = True
                        break
                if not caught:
                    raise task_error
                continue

            result_path = state_def.get("ResultPath", "$")
            if result_path == "$":
                state_data = {"Payload": task_result}
            elif result_path.startswith("$."):
                state_data[result_path[2:]] = {"Payload": task_result}
            current_name = state_def["Next"]
            continue

        raise RuntimeError(f"Unsupported ASL state type: {state_type}")

    raise RuntimeError("Local ASL workflow exceeded maximum step limit")


class LocalWorkflowRunner:
    """
    Local asynchronous Step Functions Saga runner for development use only.
    Does not connect to AWS Step Functions.
    """

    def __init__(self, asl_definition=None, handlers=None, async_delay_seconds=0.25):
        self._asl = asl_definition or json.loads(ASL_PATH.read_text(encoding="utf-8"))
        self._handlers = handlers or {
            "${ValidateOrderLambdaArn}": validate_order.lambda_handler,
            "${CreateOrderLambdaArn}": create_order.lambda_handler,
            "${CheckInventoryLambdaArn}": check_inventory.lambda_handler,
            "${ReleaseInventoryLambdaArn}": release_inventory.lambda_handler,
            "${ProcessPaymentLambdaArn}": process_payment.lambda_handler,
            "${UpdateOrderStatusLambdaArn}": update_order_status.lambda_handler,
        }
        self._async_delay_seconds = async_delay_seconds
        self._lock = threading.RLock()
        self._executions = {}
        self._events = {}

    def start_execution(self, order_id, payload, request_hash):
        exec_name = build_execution_name(order_id, request_hash)
        execution_arn = f"local-dev:execution:{exec_name}"

        with self._lock:
            if execution_arn in self._executions:
                raise WorkflowExecutionError(
                    "Workflow execution already exists",
                    code="ExecutionAlreadyExists",
                    is_already_exists=True,
                )
            done_event = threading.Event()
            self._executions[execution_arn] = {"executionArn": execution_arn, "status": "RUNNING"}
            self._events[execution_arn] = done_event

        def _run():
            try:
                result = execute_local_asl_saga(self._asl, payload, self._handlers)
                final_status = result["status"]
            except Exception:  # noqa: BLE001
                LOGGER.exception("Local Saga execution failed for %s", execution_arn)
                final_status = "FAILED"
            with self._lock:
                self._executions[execution_arn]["status"] = final_status
                self._events[execution_arn].set()

        if self._async_delay_seconds > 0:
            timer = threading.Timer(self._async_delay_seconds, _run)
            timer.daemon = True
            timer.start()
        else:
            _run()

        return {"executionArn": execution_arn, "startDate": ""}

    def wait_for_execution(self, execution_arn, timeout=5.0):
        """Block deterministically until the given local execution completes."""
        with self._lock:
            done_event = self._events.get(execution_arn)
        if done_event is not None:
            done_event.wait(timeout=timeout)
        return self.describe_execution(execution_arn)

    def describe_execution(self, execution_arn):
        with self._lock:
            info = self._executions.get(execution_arn)
            if info is None:
                return {"executionArn": execution_arn, "status": "UNKNOWN"}
            return dict(info)


def create_local_request_handler(repository=None, workflow_client=None, cors_origin="*"):
    """Create a BaseHTTPRequestHandler subclass bound to repository and workflow runner."""
    active_workflow = workflow_client or LocalWorkflowRunner()

    class OrderFlowLocalHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format_str, *args):
            LOGGER.info("%s - %s", self.address_string(), format_str % args)

        def _send_lambda_response(self, resp):
            status_code = int(resp.get("statusCode", 500))
            body_bytes = resp.get("body", "{}").encode("utf-8")
            self.send_response(status_code)
            for key, value in resp.get("headers", {}).items():
                self.send_header(key, value)
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization, Idempotency-Key",
            )
            self.send_header("Content-Length", str(len(body_bytes)))
            self.end_headers()
            self.wfile.write(body_bytes)

        def _read_body(self):
            try:
                content_length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                return None, "Invalid Content-Length header"
            if content_length < 0 or content_length > 1048576:
                return None, "Invalid request payload size"
            raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
            return raw_body, None

        def _dispatch(self, method):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            raw_query = parse_qs(parsed.query, keep_blank_values=True)
            query_params = {k: v[-1] for k, v in raw_query.items()} if raw_query else None
            headers = {k.lower(): v for k, v in self.headers.items()}
            repo = repository if repository is not None else get_repository()

            raw_body = None
            if method in ("POST", "PUT", "PATCH"):
                raw_body, body_err = self._read_body()
                if body_err:
                    self._send_lambda_response(
                        {
                            "statusCode": 400,
                            "headers": {"Content-Type": "application/json"},
                            "body": json.dumps({"error": body_err}),
                        }
                    )
                    return

            base_event = {
                "httpMethod": method,
                "rawPath": path,
                "headers": headers,
                "queryStringParameters": query_params,
                "body": raw_body,
                "isBase64Encoded": False,
            }

            # Auth endpoints
            if path in ("/auth/register", "/auth/login", "/auth/logout", "/auth/me"):
                resp = api_auth.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return

            # Profile & Settings
            if path in ("/profile", "/profile/password", "/settings"):
                resp = api_account.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return

            # Products & Inventory
            if path == "/products" and method == "GET":
                resp = api_products.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return
            if path.startswith("/products/"):
                rest = path[len("/products/") :]
                if rest.endswith("/adjust-stock") and method == "POST":
                    product_id = unquote(rest[: -len("/adjust-stock")].rstrip("/"))
                    base_event["pathParameters"] = {"productId": product_id}
                    resp = api_products.lambda_handler(base_event, None, repository=repo)
                    self._send_lambda_response(resp)
                    return
                if "/" not in rest and method == "GET":
                    base_event["pathParameters"] = {"productId": unquote(rest)}
                    resp = api_products.lambda_handler(base_event, None, repository=repo)
                    self._send_lambda_response(resp)
                    return

            # Customers
            if path == "/customers":
                resp = api_customers.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return
            if path.startswith("/customers/"):
                customer_id = unquote(path[len("/customers/") :])
                if "/" not in customer_id:
                    base_event["pathParameters"] = {"customerId": customer_id}
                    resp = api_customers.lambda_handler(base_event, None, repository=repo)
                    self._send_lambda_response(resp)
                    return

            # Notifications
            if path == "/notifications" and method == "GET":
                resp = api_notifications.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return
            if path == "/notifications/read-all" and method == "POST":
                resp = api_notifications.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return
            if path.startswith("/notifications/") and path.endswith("/read") and method == "POST":
                notif_id = unquote(
                    path[len("/notifications/") : -len("/read")].rstrip("/")
                )
                base_event["pathParameters"] = {"notificationId": notif_id}
                resp = api_notifications.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return

            # Activity Log
            if path == "/activity" and method == "GET":
                resp = api_activity.lambda_handler(base_event, None, repository=repo)
                self._send_lambda_response(resp)
                return

            # Orders
            if path == "/orders" and method == "GET":
                resp = api_get_orders.lambda_handler(
                    base_event, None, repository=repo, workflow_client=active_workflow
                )
                self._send_lambda_response(resp)
                return
            if path == "/orders" and method == "POST":
                resp = api_create_order.lambda_handler(
                    base_event, None, repository=repo, workflow_client=active_workflow
                )
                self._send_lambda_response(resp)
                return
            if path.startswith("/orders/") and method == "GET":
                order_id = unquote(path[len("/orders/") :])
                base_event["pathParameters"] = {"orderId": order_id}
                resp = api_get_orders.lambda_handler(
                    base_event, None, repository=repo, workflow_client=active_workflow
                )
                self._send_lambda_response(resp)
                return

            self._send_lambda_response(
                {
                    "statusCode": 404,
                    "headers": {"Content-Type": "application/json"},
                    "body": json.dumps({"error": "Route not found"}),
                }
            )

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization, Idempotency-Key",
            )
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_PATCH(self):
            self._dispatch("PATCH")

    return OrderFlowLocalHandler


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not os.environ.get("ORDERFLOW_STORAGE_BACKEND"):
        os.environ["ORDERFLOW_STORAGE_BACKEND"] = "sqlite"
    if not os.environ.get("ORDERFLOW_SQLITE_PATH"):
        os.environ["ORDERFLOW_SQLITE_PATH"] = str(ROOT / ".local" / "orderflow.db")
    if not os.environ.get("ORDERFLOW_AUTH_REQUIRED"):
        os.environ["ORDERFLOW_AUTH_REQUIRED"] = "true"

    host = os.environ.get("ORDERFLOW_LOCAL_HOST", "127.0.0.1")
    port = int(os.environ.get("ORDERFLOW_LOCAL_PORT", "8000"))
    cors_origin = os.environ.get("ORDERFLOW_CORS_ORIGIN", "*")

    repo = get_repository()
    handler_cls = create_local_request_handler(repository=repo, cors_origin=cors_origin)
    server = ThreadingHTTPServer((host, port), handler_cls)
    LOGGER.info(
        "OrderFlow local dev API listening on http://%s:%s (storage=%s, auth_required=%s)",
        host,
        port,
        repo.backend_name,
        os.environ.get("ORDERFLOW_AUTH_REQUIRED"),
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOGGER.info("Shutting down local OrderFlow API server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
