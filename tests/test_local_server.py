import io
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
LAMBDA_DIR = BACKEND_DIR / "lambda"

for path in (str(BACKEND_DIR), str(LAMBDA_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import local_server
from shared import local_repository
from shared import repository_factory


def _invoke_handler(handler_cls, method, path, body=None, headers=None):
    """Invoke OrderFlowLocalHandler HTTP methods in-memory without binding a TCP socket."""
    raw_bytes = json.dumps(body).encode("utf-8") if body is not None else b""
    req_headers = dict(headers or {})
    if body is not None:
        req_headers.setdefault("Content-Type", "application/json")
        req_headers["Content-Length"] = str(len(raw_bytes))

    instance = handler_cls.__new__(handler_cls)
    instance.path = path
    instance.headers = req_headers
    instance.rfile = io.BytesIO(raw_bytes)
    instance.wfile = io.BytesIO()
    instance._status_code = None
    instance._response_headers = {}

    def _send_response(code, _message=None):
        instance._status_code = code

    def _send_header(key, value):
        instance._response_headers[key] = value

    def _end_headers():
        pass

    instance.send_response = _send_response
    instance.send_header = _send_header
    instance.end_headers = _end_headers
    instance.address_string = lambda: "127.0.0.1"

    getattr(instance, f"do_{method}")()
    raw_resp = instance.wfile.getvalue().decode("utf-8")
    parsed = json.loads(raw_resp) if raw_resp else None
    return instance._status_code, instance._response_headers, parsed


class LocalServerIntegrationTests(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "local-server-test.db"
        self.repo = local_repository.SQLiteOrderRepository(self.db_path)
        repository_factory.set_repository_override(self.repo)
        self.workflow = local_server.LocalWorkflowRunner(async_delay_seconds=0.02)
        self.handler_cls = local_server.create_local_request_handler(
            repository=self.repo,
            workflow_client=self.workflow,
            cors_origin="http://localhost:5173",
        )

    def tearDown(self):
        repository_factory.set_repository_override(None)
        self._tmpdir.cleanup()

    def test_end_to_end_local_http_flow_products_create_poll_and_list(self):
        opt_status, opt_headers, _ = _invoke_handler(self.handler_cls, "OPTIONS", "/orders")
        self.assertEqual(opt_status, 204)
        self.assertEqual(opt_headers.get("Access-Control-Allow-Origin"), "http://localhost:5173")

        status, headers, products_body = _invoke_handler(self.handler_cls, "GET", "/products")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "http://localhost:5173")
        self.assertEqual(len(products_body["products"]), 5)

        post_status, _, post_body = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-HTTP-1",
                "customerId": "CUST-HTTP-1",
                "customerName": "Rohan Kapoor",
                "items": [{"productId": "MONITOR001", "quantity": 1}],
            },
        )
        self.assertEqual(post_status, 202)
        self.assertEqual(post_body["totalAmount"], 18000)

        # Wait deterministically for async local Saga completion
        self.workflow.wait_for_execution(post_body["executionArn"], timeout=5.0)
        get_status, _, get_body = _invoke_handler(
            self.handler_cls, "GET", "/orders/ORD-HTTP-1"
        )
        self.assertEqual(get_status, 200)
        final_order = get_body["order"]

        self.assertIsNotNone(final_order)
        self.assertEqual(final_order["status"], "COMPLETED")
        self.assertEqual(final_order["workflowStatus"], "SUCCEEDED")
        self.assertEqual(final_order["payment"]["status"], "PAYMENT_SUCCESS")

        # Verify GET /orders list, status filter, and reduced inventory
        list_status, _, list_body = _invoke_handler(
            self.handler_cls, "GET", "/orders?status=COMPLETED&limit=10"
        )
        self.assertEqual(list_status, 200)
        self.assertEqual(list_body["count"], 1)

        _, _, products_after = _invoke_handler(self.handler_cls, "GET", "/products")
        monitor = next(p for p in products_after["products"] if p["productId"] == "MONITOR001")
        self.assertEqual(monitor["availableStock"], 4)

        not_found_status, _, _ = _invoke_handler(self.handler_cls, "GET", "/unknown")
        self.assertEqual(not_found_status, 404)

    def test_over_stock_order_reaches_backend_and_persists_out_of_stock(self):
        post_status, _, post_body = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-HTTP-OOS",
                "customerId": "CUST-HTTP-OOS",
                "items": [{"productId": "MONITOR001", "quantity": 99}],
            },
        )
        self.assertEqual(post_status, 202)
        self.workflow.wait_for_execution(post_body["executionArn"], timeout=5.0)

        get_status, _, get_body = _invoke_handler(
            self.handler_cls, "GET", "/orders/ORD-HTTP-OOS"
        )
        self.assertEqual(get_status, 200)
        order = get_body["order"]
        self.assertEqual(order["status"], "OUT_OF_STOCK")
        self.assertEqual(order["workflowStatus"], "FAILED")
        self.assertIsNone(order.get("payment"))

        _, _, products_after = _invoke_handler(self.handler_cls, "GET", "/products")
        monitor = next(p for p in products_after["products"] if p["productId"] == "MONITOR001")
        self.assertEqual(monitor["availableStock"], 5)
        self.assertEqual(monitor["reservedStock"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
