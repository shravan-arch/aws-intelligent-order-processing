import base64
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
TEMPLATE_PATH = ROOT / "infrastructure" / "template.yaml"
ASL_PATH = ROOT / "step-functions" / "order-workflow.asl.json"

if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import api_create_order
import api_get_orders
import api_products
import check_inventory
import create_order
import process_payment
import release_inventory
import update_order_status
import validate_order
from shared import local_repository
from shared import repository
from shared import repository_factory
from shared import step_functions

# Reuse local ASL Saga interpreter from test_persistence_and_saga
TESTS_DIR = ROOT / "tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
from test_persistence_and_saga import run_asl_workflow  # noqa: E402


class MockStepFunctionsClient:
    """Explicit test double for StepFunctionsClient (never claims to be live AWS)."""

    def __init__(self, asl_definition=None, handlers=None, run_sync=True):
        self.asl_definition = asl_definition
        self.handlers = handlers
        self.run_sync = run_sync
        self.started = []
        self.execution_statuses = {}
        self.raise_on_start = None
        self.raise_on_describe = None

    def start_execution(self, order_id, payload, request_hash):
        if self.raise_on_start is not None:
            raise self.raise_on_start
        exec_name = step_functions.build_execution_name(order_id, request_hash)
        execution_arn = f"local-mock:execution:{exec_name}"
        self.started.append(
            {
                "orderId": order_id,
                "payload": payload,
                "requestHash": request_hash,
                "executionArn": execution_arn,
            }
        )
        if self.run_sync and self.asl_definition and self.handlers:
            result = run_asl_workflow(self.asl_definition, payload, self.handlers)
            self.execution_statuses[execution_arn] = result["status"]
        else:
            self.execution_statuses[execution_arn] = "RUNNING"
        return {"executionArn": execution_arn, "startDate": "2026-12-14T00:00:00Z"}

    def describe_execution(self, execution_arn):
        if self.raise_on_describe is not None:
            raise self.raise_on_describe
        return {
            "executionArn": execution_arn,
            "status": self.execution_statuses.get(execution_arn, "RUNNING"),
        }


class ApiAndTemplateTests(unittest.TestCase):

    def setUp(self):
        self.repo = repository_factory.reset_local_repository()
        self.asl = json.loads(ASL_PATH.read_text(encoding="utf-8"))
        self.saga_handlers = {
            "${ValidateOrderLambdaArn}": validate_order.lambda_handler,
            "${CreateOrderLambdaArn}": create_order.lambda_handler,
            "${CheckInventoryLambdaArn}": check_inventory.lambda_handler,
            "${ReleaseInventoryLambdaArn}": release_inventory.lambda_handler,
            "${ProcessPaymentLambdaArn}": process_payment.lambda_handler,
            "${UpdateOrderStatusLambdaArn}": update_order_status.lambda_handler,
        }
        self.mock_sfn = MockStepFunctionsClient(
            asl_definition=self.asl, handlers=self.saga_handlers, run_sync=True
        )

    def test_get_products_returns_canonical_catalog_and_live_stock(self):
        resp = api_products.lambda_handler({}, None, repository=self.repo)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["paymentTransactionLimit"], 100000)
        products = {p["productId"]: p for p in body["products"]}
        self.assertEqual(products["LAPTOP001"]["unitPrice"], 65000)
        self.assertEqual(products["LAPTOP001"]["availableStock"], 10)

        # Reserve 2 laptops and verify GET /products reflects reduced stock
        check_inventory.lambda_handler(
            {"orderId": "ORD-STOCK-VIEW", "items": [{"productId": "LAPTOP001", "quantity": 2}]},
            None,
        )
        resp_after = api_products.lambda_handler({}, None, repository=self.repo)
        body_after = json.loads(resp_after["body"])
        products_after = {p["productId"]: p for p in body_after["products"]}
        self.assertEqual(products_after["LAPTOP001"]["availableStock"], 8)

    def test_get_products_handles_repository_failure_safely(self):
        broken_repo = MagicMock()
        broken_repo.get_inventory.side_effect = repository.RepositoryConfigurationError(
            "secret-table-name missing"
        )
        resp = api_products.lambda_handler({}, None, repository=broken_repo)
        self.assertEqual(resp["statusCode"], 503)
        self.assertNotIn("secret-table-name", resp["body"])
        self.assertNotIn("Traceback", resp["body"])

    def test_post_orders_calculates_price_starts_workflow_and_retrieves_order(self):
        event = {
            "body": json.dumps(
                {
                    "orderId": "ORD-API-100",
                    "customerId": "CUST-501",
                    "customerName": "Aarav Nair",
                    "items": [
                        {"productId": "LAPTOP001", "quantity": 1},
                        {"productId": "MOUSE001", "quantity": 2},
                    ],
                    "totalAmount": 1,  # tampered client total must be ignored
                }
            )
        }
        create_resp = api_create_order.lambda_handler(
            event, None, repository=self.repo, workflow_client=self.mock_sfn
        )
        self.assertEqual(create_resp["statusCode"], 202)
        create_body = json.loads(create_resp["body"])
        self.assertEqual(create_body["orderId"], "ORD-API-100")
        self.assertEqual(create_body["totalAmount"], 67400)
        self.assertEqual(create_body["currency"], "INR")
        self.assertFalse(create_body["idempotentReplay"])
        self.assertIn("executionArn", create_body)
        self.assertEqual(len(self.mock_sfn.started), 1)

        # GET /orders/{orderId} returns persisted completed order + sanitized payment
        get_resp = api_get_orders.lambda_handler(
            {"pathParameters": {"orderId": "ORD-API-100"}},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(get_resp["statusCode"], 200)
        order_dto = json.loads(get_resp["body"])["order"]
        self.assertEqual(order_dto["status"], "COMPLETED")
        self.assertEqual(order_dto["workflowStatus"], "SUCCEEDED")
        self.assertEqual(order_dto["totalAmount"], 67400)
        self.assertEqual(order_dto["executionArn"], create_body["executionArn"])
        self.assertEqual(order_dto["payment"]["status"], "PAYMENT_SUCCESS")
        self.assertNotIn("requestHash", order_dto)
        self.assertNotIn("recordType", order_dto)

    def test_post_orders_base64_body_supported(self):
        raw = json.dumps(
            {
                "orderId": "ORD-B64-1",
                "customerId": "CUST-B64",
                "items": [{"productId": "MOUSE001", "quantity": 1}],
            }
        )
        encoded = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        resp = api_create_order.lambda_handler(
            {"body": encoded, "isBase64Encoded": True},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(resp["statusCode"], 202)
        self.assertEqual(json.loads(resp["body"])["totalAmount"], 1200)

    def test_post_orders_idempotency_replay_and_conflict(self):
        payload = {
            "orderId": "ORD-IDEM-1",
            "customerId": "CUST-600",
            "items": [{"productId": "KEYBOARD001", "quantity": 2}],
        }
        first = api_create_order.lambda_handler(
            {"body": json.dumps(payload)},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(first["statusCode"], 202)
        self.assertEqual(len(self.mock_sfn.started), 1)

        # Identical replay returns 200 without starting a second execution
        replay = api_create_order.lambda_handler(
            {"body": json.dumps(payload)},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(replay["statusCode"], 200)
        replay_body = json.loads(replay["body"])
        self.assertTrue(replay_body["idempotentReplay"])
        self.assertEqual(replay_body["status"], "COMPLETED")
        self.assertEqual(len(self.mock_sfn.started), 1)

        # Conflicting items with same orderId returns 409 Conflict
        conflicting = {
            "orderId": "ORD-IDEM-1",
            "customerId": "CUST-600",
            "items": [{"productId": "LAPTOP001", "quantity": 1}],
        }
        conflict = api_create_order.lambda_handler(
            {"body": json.dumps(conflicting)},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(conflict["statusCode"], 409)
        self.assertEqual(len(self.mock_sfn.started), 1)

    def test_post_orders_validation_rejects_bad_requests(self):
        bad_events = [
            {},
            {"body": ""},
            {"body": "{bad json"},
            {"body": json.dumps(["not", "an", "object"])},
            {"body": '{"orderId":"ORD-1","customerId":"C1","items":[{"productId":"MOUSE001","quantity":1}],"totalAmount":NaN}'},
            {"body": json.dumps({"orderId": "   ", "customerId": "C1", "items": [{"productId": "MOUSE001", "quantity": 1}]})},
            {"body": json.dumps({"orderId": "ORD-1", "customerId": "C1", "items": [{"productId": "UNKNOWN", "quantity": 1}]})},
            {"body": json.dumps({"orderId": "ORD-1", "customerId": "C1", "items": [{"productId": "MOUSE001", "quantity": True}]})},
        ]
        for bad_event in bad_events:
            with self.subTest(bad_event=bad_event):
                resp = api_create_order.lambda_handler(
                    bad_event, None, repository=self.repo, workflow_client=self.mock_sfn
                )
                self.assertEqual(resp["statusCode"], 400)
                self.assertEqual(len(self.mock_sfn.started), 0)

    def test_post_orders_handles_step_functions_start_failures_safely(self):
        valid_event = {
            "body": json.dumps(
                {
                    "orderId": "ORD-SFN-ERR",
                    "customerId": "CUST-1",
                    "items": [{"productId": "MOUSE001", "quantity": 1}],
                }
            )
        }

        # 1. ExecutionAlreadyExists treated safely as idempotent replay
        self.mock_sfn.raise_on_start = step_functions.WorkflowExecutionError(
            "Already exists", code="ExecutionAlreadyExists", is_already_exists=True
        )
        dup_resp = api_create_order.lambda_handler(
            valid_event, None, repository=self.repo, workflow_client=self.mock_sfn
        )
        self.assertEqual(dup_resp["statusCode"], 200)
        self.assertTrue(json.loads(dup_resp["body"])["idempotentReplay"])

        # 2. Generic WorkflowExecutionError returns 502 without leaking internals
        self.mock_sfn.raise_on_start = step_functions.WorkflowExecutionError(
            "arn:aws:states:us-east-1:123456789012:stateMachine:secret",
            code="StateMachineDoesNotExist",
        )
        fail_resp = api_create_order.lambda_handler(
            valid_event, None, repository=self.repo, workflow_client=self.mock_sfn
        )
        self.assertEqual(fail_resp["statusCode"], 502)
        self.assertNotIn("123456789012", fail_resp["body"])

        # 3. Missing STATE_MACHINE_ARN returns 503 safely
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STATE_MACHINE_ARN", None)
            cfg_resp = api_create_order.lambda_handler(
                valid_event, None, repository=self.repo, workflow_client=None
            )
            self.assertEqual(cfg_resp["statusCode"], 503)

    def test_get_orders_list_filtering_and_failed_workflow_representation(self):
        # Create one succeeding order and one payment-rejected order via POST /orders
        api_create_order.lambda_handler(
            {
                "body": json.dumps(
                    {
                        "orderId": "ORD-LIST-OK",
                        "customerId": "CUST-1",
                        "items": [{"productId": "MOUSE001", "quantity": 1}],
                    }
                )
            },
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        api_create_order.lambda_handler(
            {
                "body": json.dumps(
                    {
                        "orderId": "ORD-LIST-FAIL",
                        "customerId": "CUST-2",
                        "items": [{"productId": "LAPTOP001", "quantity": 2}],  # 130,000 > limit
                    }
                )
            },
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )

        # Verify failed order workflow status & released inventory
        fail_get = api_get_orders.lambda_handler(
            {"pathParameters": {"orderId": "ORD-LIST-FAIL"}},
            None,
            repository=self.repo,
            workflow_client=self.mock_sfn,
        )
        self.assertEqual(fail_get["statusCode"], 200)
        fail_order = json.loads(fail_get["body"])["order"]
        self.assertEqual(fail_order["status"], "PAYMENT_REJECTED")
        self.assertEqual(fail_order["workflowStatus"], "FAILED")
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 10)

        # List all orders
        all_resp = api_get_orders.lambda_handler({}, None, repository=self.repo)
        self.assertEqual(all_resp["statusCode"], 200)
        all_body = json.loads(all_resp["body"])
        self.assertEqual(all_body["count"], 2)

        # Filter by status=COMPLETED
        filtered_resp = api_get_orders.lambda_handler(
            {"queryStringParameters": {"status": "COMPLETED", "limit": "10"}},
            None,
            repository=self.repo,
        )
        self.assertEqual(filtered_resp["statusCode"], 200)
        filtered_body = json.loads(filtered_resp["body"])
        self.assertEqual(filtered_body["count"], 1)
        self.assertEqual(filtered_body["orders"][0]["orderId"], "ORD-LIST-OK")

        # Pagination: limit=1 returns nextToken and second page returns remaining order
        page1_resp = api_get_orders.lambda_handler(
            {"queryStringParameters": {"limit": "1"}},
            None,
            repository=self.repo,
        )
        self.assertEqual(page1_resp["statusCode"], 200)
        page1 = json.loads(page1_resp["body"])
        self.assertEqual(page1["count"], 1)
        self.assertIn("nextToken", page1)

        page2_resp = api_get_orders.lambda_handler(
            {"queryStringParameters": {"limit": "1", "nextToken": page1["nextToken"]}},
            None,
            repository=self.repo,
        )
        self.assertEqual(page2_resp["statusCode"], 200)
        page2 = json.loads(page2_resp["body"])
        self.assertEqual(page2["count"], 1)
        self.assertNotIn("nextToken", page2)
        self.assertNotEqual(page1["orders"][0]["orderId"], page2["orders"][0]["orderId"])

        # Malformed nextToken returns 400
        self.assertEqual(
            api_get_orders.lambda_handler(
                {"queryStringParameters": {"nextToken": "not-valid-base64!!!"}},
                None,
                repository=self.repo,
            )["statusCode"],
            400,
        )

        # Missing order returns 404; whitespace orderId returns 400
        self.assertEqual(
            api_get_orders.lambda_handler(
                {"pathParameters": {"orderId": "ORD-DOES-NOT-EXIST"}},
                None,
                repository=self.repo,
            )["statusCode"],
            404,
        )
        self.assertEqual(
            api_get_orders.lambda_handler(
                {"pathParameters": {"orderId": "   "}},
                None,
                repository=self.repo,
            )["statusCode"],
            400,
        )

        # Invalid query parameters return 400
        for bad_query in [
            {"status": "INVALID_STATUS"},
            {"limit": "0"},
            {"limit": "101"},
            {"limit": "abc"},
            {"limit": True},
        ]:
            self.assertEqual(
                api_get_orders.lambda_handler(
                    {"queryStringParameters": bad_query}, None, repository=self.repo
                )["statusCode"],
                400,
            )

    def test_get_order_handles_async_inflight_and_describe_failure(self):
        async_sfn = MockStepFunctionsClient(run_sync=False)
        resp = api_create_order.lambda_handler(
            {
                "body": json.dumps(
                    {
                        "orderId": "ORD-INFLIGHT",
                        "customerId": "CUST-9",
                        "items": [{"productId": "MOUSE001", "quantity": 1}],
                    }
                )
            },
            None,
            repository=self.repo,
            workflow_client=async_sfn,
        )
        self.assertEqual(resp["statusCode"], 202)

        # Before CreateOrder runs, GET /orders/{orderId} surfaces PENDING / RUNNING
        inflight = api_get_orders.lambda_handler(
            {"pathParameters": {"orderId": "ORD-INFLIGHT"}},
            None,
            repository=self.repo,
            workflow_client=async_sfn,
        )
        self.assertEqual(inflight["statusCode"], 200)
        inflight_order = json.loads(inflight["body"])["order"]
        self.assertEqual(inflight_order["status"], "PENDING")
        self.assertEqual(inflight_order["workflowStatus"], "RUNNING")

        # Even if DescribeExecution fails, GET /orders/{orderId} falls back safely
        async_sfn.raise_on_describe = step_functions.WorkflowExecutionError("AccessDenied")
        safe_fallback = api_get_orders.lambda_handler(
            {"pathParameters": {"orderId": "ORD-INFLIGHT"}},
            None,
            repository=self.repo,
            workflow_client=async_sfn,
        )
        self.assertEqual(safe_fallback["statusCode"], 200)
        self.assertEqual(json.loads(safe_fallback["body"])["order"]["workflowStatus"], "RUNNING")

        # If workflow failed before CreateOrder persisted order, status reflects FAILED (not PENDING)
        async_sfn.raise_on_describe = None
        exec_arn = json.loads(resp["body"])["executionArn"]
        async_sfn.execution_statuses[exec_arn] = "FAILED"
        failed_inflight = api_get_orders.lambda_handler(
            {"pathParameters": {"orderId": "ORD-INFLIGHT"}},
            None,
            repository=self.repo,
            workflow_client=async_sfn,
        )
        self.assertEqual(failed_inflight["statusCode"], 200)
        failed_dto = json.loads(failed_inflight["body"])["order"]
        self.assertEqual(failed_dto["status"], "FAILED")
        self.assertEqual(failed_dto["workflowStatus"], "FAILED")

    def test_sqlite_repository_lists_orders_and_execution_metadata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sqlite_repo = local_repository.SQLiteOrderRepository(Path(tmpdir) / "api.db")
            repository_factory.set_repository_override(sqlite_repo)
            try:
                sfn = MockStepFunctionsClient(
                    asl_definition=self.asl, handlers=self.saga_handlers, run_sync=True
                )
                api_create_order.lambda_handler(
                    {
                        "body": json.dumps(
                            {
                                "orderId": "ORD-SQL-API",
                                "customerId": "CUST-SQL",
                                "items": [{"productId": "KEYBOARD001", "quantity": 1}],
                            }
                        )
                    },
                    None,
                    repository=sqlite_repo,
                    workflow_client=sfn,
                )
                listed = sqlite_repo.list_orders(status="COMPLETED", limit=10)
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["orderId"], "ORD-SQL-API")
                self.assertIsNotNone(sqlite_repo.get_execution_metadata("ORD-SQL-API"))
            finally:
                repository_factory.set_repository_override(None)

    def test_step_functions_client_wrapper_with_mock_boto_client(self):
        mock_boto = MagicMock()
        mock_boto.start_execution.return_value = {
            "executionArn": "arn:mock:execution:1",
            "startDate": "2026-12-14",
        }
        mock_boto.describe_execution.return_value = {
            "executionArn": "arn:mock:execution:1",
            "status": "SUCCEEDED",
        }
        client = step_functions.StepFunctionsClient(
            state_machine_arn="arn:mock:stateMachine:test", client=mock_boto
        )
        started = client.start_execution("ORD-1", {"orderId": "ORD-1"}, "abcdef1234567890")
        self.assertEqual(started["executionArn"], "arn:mock:execution:1")
        described = client.describe_execution("arn:mock:execution:1")
        self.assertEqual(described["status"], "SUCCEEDED")

        class FakeAlreadyExists(Exception):
            def __init__(self):
                self.response = {"Error": {"Code": "ExecutionAlreadyExists"}}

        mock_boto.start_execution.side_effect = FakeAlreadyExists()
        with self.assertRaises(step_functions.WorkflowExecutionError) as ctx:
            client.start_execution("ORD-1", {"orderId": "ORD-1"}, "abcdef1234567890")
        self.assertTrue(ctx.exception.is_already_exists)

    def test_sam_template_static_integrity_and_wiring(self):
        self.assertTrue(TEMPLATE_PATH.exists(), "infrastructure/template.yaml must exist")
        raw = TEMPLATE_PATH.read_text(encoding="utf-8")

        # Basic YAML formatting & security checks
        self.assertNotIn("\t", raw, "YAML template must not contain tab characters")
        self.assertIn("AWSTemplateFormatVersion: '2010-09-09'", raw)
        self.assertIn("Transform: AWS::Serverless-2016-10-31", raw)
        self.assertNotRegex(raw, r"arn:aws:[a-z0-9-]+:[a-z0-9-]*:\d{12}:")
        self.assertNotIn("AKIA", raw)

        # All DynamoDB tables and exact key schemas
        for table_name, pk, sk in [
            ("OrdersTable:", "orderId", "recordType"),
            ("InventoryTable:", "productId", "warehouseId"),
            ("PaymentsTable:", "transactionId", "orderId"),
            ("IdempotencyTable:", "idempotencyKey", "scope"),
            ("AppDataTable:", "pk", "sk"),
        ]:
            self.assertIn(table_name, raw)
            self.assertIn(f"AttributeName: {pk}", raw)
            self.assertIn(f"AttributeName: {sk}", raw)

        self.assertIn("IndexName: CustomerOrdersIndex", raw)
        self.assertIn("IndexName: StatusOrdersIndex", raw)
        self.assertIn("IndexName: OrderPaymentsIndex", raw)

        # Verify every Handler declared in template.yaml maps to an existing module + lambda_handler
        handlers = re.findall(r"Handler:\s*([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)", raw)
        self.assertEqual(len(handlers), 15)  # 6 Saga + 8 API + 1 Lambda Authorizer handlers
        for module_name, fn_name in handlers:
            module_path = LAMBDA_DIR / f"{module_name}.py"
            self.assertTrue(module_path.exists(), f"Missing Lambda file: {module_path}")
            self.assertEqual(fn_name, "lambda_handler")

        # Verify ASL DefinitionSubstitutions cover every ${...LambdaArn} in order-workflow.asl.json
        asl_raw = ASL_PATH.read_text(encoding="utf-8")
        asl_tokens = set(re.findall(r"\$\{([A-Za-z0-9_]+LambdaArn)\}", asl_raw))
        self.assertEqual(len(asl_tokens), 6)
        for token in asl_tokens:
            self.assertIn(f"{token}: !GetAtt", raw)

        # Verify HTTP API routes and outputs
        for route in ["Path: /products", "Path: /orders", "Path: /orders/{orderId}"]:
            self.assertIn(route, raw)
        for output_key in [
            "ApiUrl:",
            "OrderProcessingStateMachineArn:",
            "OrdersTableName:",
            "InventoryTableName:",
            "PaymentsTableName:",
            "IdempotencyTableName:",
        ]:
            self.assertIn(output_key, raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
