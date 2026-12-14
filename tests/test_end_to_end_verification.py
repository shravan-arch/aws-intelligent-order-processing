from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
LAMBDA_DIR = BACKEND_DIR / "lambda"
TESTS_DIR = ROOT / "tests"

for path in (str(BACKEND_DIR), str(LAMBDA_DIR), str(TESTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import check_inventory
import create_order
import local_server
import process_payment
import release_inventory
import update_order_status
import validate_order
from shared import local_repository
from shared import repository_factory
from test_local_server import _invoke_handler


class SimulatedTransientLambdaError(Exception):
    def __init__(self, error_name, message):
        super().__init__(message)
        self.error_name = error_name


class EndToEndVerificationTests(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "e2e-verification.db"
        self.repo = local_repository.SQLiteOrderRepository(self.db_path)
        repository_factory.set_repository_override(self.repo)
        self.workflow = local_server.LocalWorkflowRunner(async_delay_seconds=0.0)
        self.handler_cls = local_server.create_local_request_handler(
            repository=self.repo,
            workflow_client=self.workflow,
            cors_origin="http://localhost:5173",
        )

    def tearDown(self):
        repository_factory.set_repository_override(None)
        self._tmpdir.cleanup()

    def test_scenario_1_successful_order_processing_e2e(self):
        status, _, body = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-E2E-OK",
                "customerId": "CUST-E2E-1",
                "customerName": "Ananya Iyer",
                "items": [
                    {"productId": "LAPTOP001", "quantity": 1},
                    {"productId": "MOUSE001", "quantity": 2},
                ],
                "totalAmount": 1,  # tampered client total must be overridden
            },
        )
        self.assertEqual(status, 202)
        self.assertEqual(body["totalAmount"], 67400)
        self.workflow.wait_for_execution(body["executionArn"])

        get_status, _, get_body = _invoke_handler(
            self.handler_cls, "GET", "/orders/ORD-E2E-OK"
        )
        self.assertEqual(get_status, 200)
        order = get_body["order"]
        self.assertEqual(order["status"], "COMPLETED")
        self.assertEqual(order["workflowStatus"], "SUCCEEDED")
        self.assertEqual(order["totalAmount"], 67400)
        self.assertEqual(order["payment"]["status"], "PAYMENT_SUCCESS")
        self.assertTrue(order["payment"]["transactionId"].startswith("TXN-"))
        self.assertTrue(order["payment"]["simulated"])

        # Verify persisted inventory decremented accurately
        _, _, prod_body = _invoke_handler(self.handler_cls, "GET", "/products")
        products = {p["productId"]: p for p in prod_body["products"]}
        self.assertEqual(products["LAPTOP001"]["availableStock"], 9)
        self.assertEqual(products["MOUSE001"]["availableStock"], 23)

    def test_scenario_2_payment_failure_triggers_single_compensation_and_retry_safety(self):
        observed_stock_at_payment = {}

        def spying_payment(payload, context):
            observed_stock_at_payment["LAPTOP001"] = self.repo.get_inventory(["LAPTOP001"])[
                "LAPTOP001"
            ]
            return process_payment.lambda_handler(payload, context)

        workflow = local_server.LocalWorkflowRunner(
            handlers={
                "${ValidateOrderLambdaArn}": validate_order.lambda_handler,
                "${CreateOrderLambdaArn}": create_order.lambda_handler,
                "${CheckInventoryLambdaArn}": check_inventory.lambda_handler,
                "${ReleaseInventoryLambdaArn}": release_inventory.lambda_handler,
                "${ProcessPaymentLambdaArn}": spying_payment,
                "${UpdateOrderStatusLambdaArn}": update_order_status.lambda_handler,
            },
            async_delay_seconds=0.0,
        )
        handler_cls = local_server.create_local_request_handler(
            repository=self.repo, workflow_client=workflow
        )

        payload = {
            "orderId": "ORD-E2E-PAYFAIL",
            "customerId": "CUST-E2E-2",
            "items": [{"productId": "LAPTOP001", "quantity": 2}],  # 130,000 > 100,000 limit
        }
        status, _, body = _invoke_handler(handler_cls, "POST", "/orders", body=payload)
        self.assertEqual(status, 202)
        workflow.wait_for_execution(body["executionArn"])

        # Inventory must have been reserved BEFORE payment ran
        self.assertEqual(observed_stock_at_payment["LAPTOP001"]["availableStock"], 8)
        self.assertEqual(observed_stock_at_payment["LAPTOP001"]["reservedStock"], 2)

        # After compensation, inventory is restored and order + payment reflect failure
        _, _, get_body = _invoke_handler(handler_cls, "GET", "/orders/ORD-E2E-PAYFAIL")
        order = get_body["order"]
        self.assertEqual(order["status"], "PAYMENT_REJECTED")
        self.assertEqual(order["workflowStatus"], "FAILED")
        self.assertEqual(order["payment"]["status"], "PAYMENT_REJECTED")

        stock_after = self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]
        self.assertEqual(stock_after["availableStock"], 10)
        self.assertEqual(stock_after["reservedStock"], 0)

        # Retrying POST /orders returns idempotent replay without re-running payment/compensation
        retry_status, _, retry_body = _invoke_handler(
            handler_cls, "POST", "/orders", body=payload
        )
        self.assertEqual(retry_status, 200)
        self.assertTrue(retry_body["idempotentReplay"])
        self.assertEqual(retry_body["status"], "PAYMENT_REJECTED")

        # Calling release_inventory again does not double-release stock
        dup_release = release_inventory.lambda_handler({"orderId": "ORD-E2E-PAYFAIL"}, None)
        self.assertEqual(dup_release["status"], "ALREADY_RELEASED")
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 10)

    def test_scenario_3_insufficient_inventory_leaves_stock_unchanged_and_no_payment(self):
        status, _, body = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-E2E-OOS",
                "customerId": "CUST-E2E-3",
                "items": [{"productId": "MONITOR001", "quantity": 8}],  # stock = 5
            },
        )
        self.assertEqual(status, 202)
        self.workflow.wait_for_execution(body["executionArn"])

        _, _, get_body = _invoke_handler(self.handler_cls, "GET", "/orders/ORD-E2E-OOS")
        order = get_body["order"]
        self.assertEqual(order["status"], "OUT_OF_STOCK")
        self.assertEqual(order["workflowStatus"], "FAILED")
        self.assertNotIn("payment", order)
        self.assertIsNone(self.repo.get_payment_by_order("ORD-E2E-OOS"))

        # Inventory remains completely unchanged
        stock = self.repo.get_inventory(["MONITOR001"])["MONITOR001"]
        self.assertEqual(stock["availableStock"], 5)
        self.assertEqual(stock["reservedStock"], 0)

    def test_scenario_4_sqlite_persistence_and_idempotency_survive_server_restart(self):
        # Create one completed order and one compensated payment-failed order
        _, _, ok_post = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-RESTART-1",
                "customerId": "CUST-R1",
                "items": [{"productId": "KEYBOARD001", "quantity": 3}],
            },
        )
        _, _, fail_post = _invoke_handler(
            self.handler_cls,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-RESTART-2",
                "customerId": "CUST-R2",
                "items": [{"productId": "LAPTOP001", "quantity": 2}],
            },
        )
        self.workflow.wait_for_execution(ok_post["executionArn"])
        self.workflow.wait_for_execution(fail_post["executionArn"])

        # Simulate server restart: brand-new SQLiteOrderRepository, LocalWorkflowRunner, and handler
        restarted_repo = local_repository.SQLiteOrderRepository(self.db_path)
        repository_factory.set_repository_override(restarted_repo)
        restarted_workflow = local_server.LocalWorkflowRunner(async_delay_seconds=0.0)
        restarted_handler = local_server.create_local_request_handler(
            repository=restarted_repo, workflow_client=restarted_workflow
        )

        # Persisted orders, workflowStatus (never UNKNOWN), and payments remain intact
        list_status, _, list_body = _invoke_handler(restarted_handler, "GET", "/orders")
        self.assertEqual(list_status, 200)
        self.assertEqual(list_body["count"], 2)

        _, _, ok_get = _invoke_handler(restarted_handler, "GET", "/orders/ORD-RESTART-1")
        self.assertEqual(ok_get["order"]["status"], "COMPLETED")
        self.assertEqual(ok_get["order"]["workflowStatus"], "SUCCEEDED")
        self.assertEqual(ok_get["order"]["payment"]["status"], "PAYMENT_SUCCESS")

        _, _, fail_get = _invoke_handler(restarted_handler, "GET", "/orders/ORD-RESTART-2")
        self.assertEqual(fail_get["order"]["status"], "PAYMENT_REJECTED")
        self.assertEqual(fail_get["order"]["workflowStatus"], "FAILED")
        self.assertEqual(fail_get["order"]["payment"]["status"], "PAYMENT_REJECTED")

        # Inventory remains consistent after restart
        _, _, prod_body = _invoke_handler(restarted_handler, "GET", "/products")
        products = {p["productId"]: p for p in prod_body["products"]}
        self.assertEqual(products["KEYBOARD001"]["availableStock"], 12)
        self.assertEqual(products["LAPTOP001"]["availableStock"], 10)

        # Re-submitting pre-restart order is caught by idempotency without re-processing
        replay_status, _, replay_body = _invoke_handler(
            restarted_handler,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-RESTART-1",
                "customerId": "CUST-R1",
                "items": [{"productId": "KEYBOARD001", "quantity": 3}],
            },
        )
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay_body["idempotentReplay"])
        self.assertEqual(restarted_repo.get_inventory(["KEYBOARD001"])["KEYBOARD001"]["availableStock"], 12)

    def test_scenario_5_invalid_payloads_concurrency_retries_and_midflight_restart(self):
        # A. Invalid payloads rejected without persisting anything
        bad_payloads = [
            {},
            {"orderId": "ORD-BAD-1", "items": [{"productId": "MOUSE001", "quantity": 1}]},
            {"orderId": "ORD-BAD-2", "customerId": "   ", "items": [{"productId": "MOUSE001", "quantity": 1}]},
            {"orderId": "ORD-BAD-3", "customerId": "C1", "items": [{"productId": "MOUSE001", "quantity": -1}]},
            {"orderId": "ORD-BAD-4", "customerId": "C1", "items": [{"productId": "MOUSE001", "quantity": True}]},
            {"orderId": "ORD-BAD-5", "customerId": "C1", "items": [{"productId": "MOUSE001", "quantity": 1.5}]},
        ]
        for payload in bad_payloads:
            bad_status, _, _ = _invoke_handler(
                self.handler_cls, "POST", "/orders", body=payload
            )
            self.assertEqual(bad_status, 400)
        self.assertEqual(len(self.repo.list_orders()), 0)

        # B. Concurrent inventory reservations via HTTP POST /orders (MONITOR001 stock = 5)
        async_workflow = local_server.LocalWorkflowRunner(async_delay_seconds=0.01)
        async_handler = local_server.create_local_request_handler(
            repository=self.repo, workflow_client=async_workflow
        )

        def submit_monitor_order(idx):
            st, _, res = _invoke_handler(
                async_handler,
                "POST",
                "/orders",
                body={
                    "orderId": f"ORD-HTTP-CONC-{idx}",
                    "customerId": f"CUST-C-{idx}",
                    "items": [{"productId": "MONITOR001", "quantity": 1}],
                },
            )
            self.assertEqual(st, 202)
            async_workflow.wait_for_execution(res["executionArn"], timeout=5.0)
            return res["orderId"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            order_ids = list(pool.map(submit_monitor_order, range(8)))

        statuses = [self.repo.get_order(oid)["status"] for oid in order_ids]
        self.assertEqual(statuses.count("COMPLETED"), 5)
        self.assertEqual(statuses.count("OUT_OF_STOCK"), 3)
        self.assertEqual(self.repo.get_inventory(["MONITOR001"])["MONITOR001"]["availableStock"], 0)

        # C. Payment retry & compensation retry inside LocalWorkflowRunner
        attempts = {"payment": 0, "release": 0}

        def flaky_payment(payload, context):
            attempts["payment"] += 1
            if attempts["payment"] <= 2:
                raise SimulatedTransientLambdaError(
                    "Lambda.TooManyRequestsException", "Throttled"
                )
            return process_payment.lambda_handler(payload, context)

        def flaky_release(payload, context):
            attempts["release"] += 1
            if attempts["release"] == 1:
                raise SimulatedTransientLambdaError("Lambda.ServiceException", "Transient outage")
            return release_inventory.lambda_handler(payload, context)

        retry_workflow = local_server.LocalWorkflowRunner(
            handlers={
                "${ValidateOrderLambdaArn}": validate_order.lambda_handler,
                "${CreateOrderLambdaArn}": create_order.lambda_handler,
                "${CheckInventoryLambdaArn}": check_inventory.lambda_handler,
                "${ReleaseInventoryLambdaArn}": flaky_release,
                "${ProcessPaymentLambdaArn}": flaky_payment,
                "${UpdateOrderStatusLambdaArn}": update_order_status.lambda_handler,
            },
            async_delay_seconds=0.0,
        )
        retry_handler = local_server.create_local_request_handler(
            repository=self.repo, workflow_client=retry_workflow
        )
        # 2 LAPTOP001 -> flaky_payment retries twice, rejects on 3rd; flaky_release retries once & releases
        _, _, retry_post = _invoke_handler(
            retry_handler,
            "POST",
            "/orders",
            body={
                "orderId": "ORD-RETRY-COMP",
                "customerId": "CUST-RETRY",
                "items": [{"productId": "LAPTOP001", "quantity": 2}],
            },
        )
        retry_workflow.wait_for_execution(retry_post["executionArn"])
        self.assertEqual(attempts["payment"], 3)
        self.assertEqual(attempts["release"], 2)
        self.assertEqual(self.repo.get_order("ORD-RETRY-COMP")["status"], "PAYMENT_REJECTED")
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 10)

        # D. Simulated server restart mid-processing (PROCESSING order persists safely)
        self.repo.create_order_idempotent(
            {
                "orderId": "ORD-MIDFLIGHT",
                "customerId": "CUST-MID",
                "items": [{"productId": "MOUSE001", "quantity": 1}],
                "totalAmount": 1200,
                "currency": "INR",
                "status": "PROCESSING",
            },
            "hash-midflight",
        )
        self.repo.save_execution_metadata("ORD-MIDFLIGHT", "local-dev:execution:ORD-MIDFLIGHT")

        fresh_workflow = local_server.LocalWorkflowRunner(async_delay_seconds=0.0)
        fresh_handler = local_server.create_local_request_handler(
            repository=self.repo, workflow_client=fresh_workflow
        )
        mid_status, _, mid_body = _invoke_handler(
            fresh_handler, "GET", "/orders/ORD-MIDFLIGHT"
        )
        self.assertEqual(mid_status, 200)
        self.assertEqual(mid_body["order"]["status"], "PROCESSING")
        self.assertEqual(mid_body["order"]["workflowStatus"], "RUNNING")


if __name__ == "__main__":
    unittest.main(verbosity=2)
