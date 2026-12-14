import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
SCRIPTS_DIR = ROOT / "scripts"
TESTS_DIR = ROOT / "tests"
TEMPLATE_PATH = ROOT / "infrastructure" / "template.yaml"
ASL_PATH = ROOT / "step-functions" / "order-workflow.asl.json"

for path_entry in (str(LAMBDA_DIR), str(SCRIPTS_DIR), str(TESTS_DIR)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

import api_auth
import api_create_order
import authorizer
import check_inventory
import create_order
import process_payment
import release_inventory
import seed_dynamodb_inventory
import update_order_status
import validate_order
from shared import catalog
from shared import dynamodb_repository
from shared import repository
from shared import repository_factory
from test_api_and_template import MockStepFunctionsClient
from test_persistence_and_saga import run_asl_workflow


class FakeDynamoClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class AwsReadinessTests(unittest.TestCase):
    def setUp(self):
        self.repo = repository_factory.reset_local_repository()
        self.asl = json.loads(ASL_PATH.read_text(encoding="utf-8"))
        self.handlers = {
            "${ValidateOrderLambdaArn}": validate_order.lambda_handler,
            "${CreateOrderLambdaArn}": create_order.lambda_handler,
            "${CheckInventoryLambdaArn}": check_inventory.lambda_handler,
            "${ReleaseInventoryLambdaArn}": release_inventory.lambda_handler,
            "${ProcessPaymentLambdaArn}": process_payment.lambda_handler,
            "${UpdateOrderStatusLambdaArn}": update_order_status.lambda_handler,
        }

    def _make_mock_dynamo_repo(self):
        mock_resource = MagicMock()
        mock_client = MagicMock()
        mock_resource.meta.client = mock_client
        tables = {
            "orders-t": MagicMock(),
            "inventory-t": MagicMock(),
            "payments-t": MagicMock(),
            "idempotency-t": MagicMock(),
            "app-data-t": MagicMock(),
        }
        mock_resource.Table.side_effect = lambda name: tables[name]
        dyn_repo = dynamodb_repository.DynamoDBOrderRepository(
            orders_table="orders-t",
            inventory_table="inventory-t",
            payments_table="payments-t",
            idempotency_table="idempotency-t",
            app_data_table="app-data-t",
            dynamodb_resource=mock_resource,
        )
        return dyn_repo, mock_client, tables

    def test_dynamodb_ensure_catalog_inventory_is_idempotent_and_never_overwrites(self):
        dyn_repo, _client, tables = self._make_mock_dynamo_repo()
        inv_table = tables["inventory-t"]

        # Simulate LAPTOP001 already existing with availableStock=0 (must NOT be reset!)
        # Simulate MONITOR001 missing on read, then colliding with concurrent writer on put_item
        # Simulate KEYBOARD001 missing and seeded successfully
        def fake_get_item(**kwargs):
            pid = kwargs["Key"]["productId"]
            if pid == "LAPTOP001":
                return {"Item": {"productId": "LAPTOP001", "availableStock": 0, "reservedStock": 0}}
            return {}

        def fake_put_item(**kwargs):
            item = kwargs["Item"]
            self.assertEqual(kwargs["ConditionExpression"], "attribute_not_exists(productId)")
            if item["productId"] == "MONITOR001":
                raise FakeDynamoClientError("ConditionalCheckFailedException")
            return {}

        inv_table.get_item.side_effect = fake_get_item
        inv_table.put_item.side_effect = fake_put_item

        with patch.object(
            dynamodb_repository, "_get_client_error_class", return_value=FakeDynamoClientError
        ):
            summary = dyn_repo.ensure_catalog_inventory(["LAPTOP001", "MONITOR001", "KEYBOARD001"])

        self.assertEqual(summary["seeded"], ["KEYBOARD001"])
        self.assertEqual(summary["skipped"], ["LAPTOP001", "MONITOR001"])

        seeded_puts = [call.kwargs["Item"] for call in inv_table.put_item.call_args_list]
        self.assertTrue(all(item["productId"] != "LAPTOP001" for item in seeded_puts))
        kbd_item = next(item for item in seeded_puts if item["productId"] == "KEYBOARD001")
        self.assertEqual(kbd_item["availableStock"], catalog.PRODUCT_CATALOG["KEYBOARD001"]["initialStock"])

    def test_adjust_inventory_stock_initializes_missing_record_first(self):
        dyn_repo, _client, tables = self._make_mock_dynamo_repo()
        inv_table = tables["inventory-t"]
        inv_table.get_item.return_value = {}
        inv_table.update_item.return_value = {
            "Attributes": {"availableStock": 25, "reservedStock": 0}
        }

        with patch.object(
            dynamodb_repository, "_get_client_error_class", return_value=FakeDynamoClientError
        ):
            result = dyn_repo.adjust_inventory_stock(
                product_id="MOUSE001",
                delta=5,
                reason="Initial warehouse sync",
                actor_id="usr-1",
            )

        self.assertEqual(inv_table.put_item.call_count, 2)  # seed row + movement row
        self.assertEqual(result["availableStock"], 30)

    def test_standalone_seed_script_uses_conditional_writes(self):
        mock_resource = MagicMock()
        mock_table = MagicMock()
        mock_resource.Table.return_value = mock_table

        # Pretend LAPTOP001 already exists in DynamoDB
        class MockBotocoreError(Exception):
            def __init__(self, code):
                super().__init__(code)
                self.response = {"Error": {"Code": code}}

        def fake_put(**kwargs):
            if kwargs["Item"]["productId"] == "LAPTOP001":
                raise MockBotocoreError("ConditionalCheckFailedException")

        mock_table.put_item.side_effect = fake_put
        with patch.object(
            seed_dynamodb_inventory, "_get_client_error_class", return_value=MockBotocoreError
        ):
            res = seed_dynamodb_inventory.seed_inventory_table(
                "orderflow-inventory-dev", dynamodb_resource=mock_resource
            )

        self.assertIn("LAPTOP001", res["skipped"])
        self.assertEqual(len(res["seeded"]), len(catalog.PRODUCT_CATALOG) - 1)

    def test_list_orders_page_continues_past_filtered_out_status_pages(self):
        dyn_repo, _client, tables = self._make_mock_dynamo_repo()
        orders_table = tables["orders-t"]

        # Page 1: DynamoDB filtered out other owner's orders leaving 0 matching items + cursor k1
        # Page 2: returns 2 matching owner orders + cursor k2
        orders_table.query.side_effect = [
            {"Items": [], "LastEvaluatedKey": {"orderId": "ORD-X", "recordType": "METADATA"}},
            {
                "Items": [
                    {"orderId": "ORD-2", "status": "COMPLETED", "ownerId": "usr-a"},
                    {"orderId": "ORD-1", "status": "COMPLETED", "ownerId": "usr-a"},
                ],
                "LastEvaluatedKey": {"orderId": "ORD-1", "recordType": "METADATA"},
            },
        ]

        page = dyn_repo.list_orders_page(status="COMPLETED", limit=2, owner_id="usr-a")
        self.assertEqual(len(page["orders"]), 2)
        self.assertEqual([o["orderId"] for o in page["orders"]], ["ORD-2", "ORD-1"])
        self.assertIsNotNone(page["nextToken"])
        self.assertEqual(orders_table.query.call_count, 2)
        self.assertEqual(orders_table.query.call_args_list[0].kwargs["Limit"], 2)
        self.assertEqual(orders_table.query.call_args_list[1].kwargs["Limit"], 2)

        # Verify nextToken decodes cleanly to LastEvaluatedKey
        decoded = repository.decode_pagination_token(page["nextToken"])
        self.assertEqual(
            decoded["ExclusiveStartKey"], {"orderId": "ORD-1", "recordType": "METADATA"}
        )

    def test_asl_retries_transient_storage_error_and_compensates_on_exhaustion(self):
        task_states = [
            name for name, defn in self.asl["States"].items() if defn.get("Type") == "Task"
        ]
        self.assertEqual(len(task_states), 11)
        for state_name in task_states:
            retry_cfg = self.asl["States"][state_name]["Retry"][0]
            self.assertIn("TransientStorageError", retry_cfg["ErrorEquals"])
            self.assertEqual(retry_cfg["IntervalSeconds"], 2)
            self.assertEqual(retry_cfg["MaxAttempts"], 3)
            self.assertEqual(retry_cfg["BackoffRate"], 2)

        # TransientStorageError twice on process_payment -> succeeds on 3rd attempt
        attempts = {"count": 0}

        def transient_then_ok(payload, context):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise repository.TransientStorageError("Simulated DynamoDB throttling")
            return process_payment.lambda_handler(payload, context)

        ok_run = run_asl_workflow(
            self.asl,
            {
                "orderId": "ORD-TRANSIENT-OK",
                "customerId": "CUST-T1",
                "items": [{"productId": "MOUSE001", "quantity": 1}],
            },
            {**self.handlers, "${ProcessPaymentLambdaArn}": transient_then_ok},
        )
        self.assertEqual(ok_run["status"], "SUCCEEDED")
        self.assertEqual(attempts["count"], 3)
        self.assertEqual(self.repo.get_order("ORD-TRANSIENT-OK")["status"], "COMPLETED")

        # Exhausted TransientStorageError compensates reserved inventory once
        def always_transient(_payload, _context):
            raise repository.TransientStorageError("Persistent DynamoDB conflict")

        fail_run = run_asl_workflow(
            self.asl,
            {
                "orderId": "ORD-TRANSIENT-FAIL",
                "customerId": "CUST-T2",
                "items": [{"productId": "MONITOR001", "quantity": 2}],
            },
            {**self.handlers, "${ProcessPaymentLambdaArn}": always_transient},
        )
        self.assertEqual(fail_run["status"], "FAILED")
        self.assertEqual(fail_run["error"], "WorkflowTechnicalFailure")
        self.assertIn("CompensateInventoryOnTechnicalFailure", fail_run["trace"])
        self.assertEqual(self.repo.get_inventory(["MONITOR001"])["MONITOR001"]["availableStock"], 5)
        self.assertEqual(self.repo.get_order("ORD-TRANSIENT-FAIL")["status"], "FAILED")

    def test_local_auth_mode_session_isolation_end_to_end(self):
        mock_sfn = MockStepFunctionsClient(
            asl_definition=self.asl, handlers=self.handlers, run_sync=True
        )
        with patch.dict(
            os.environ, {"ORDERFLOW_AUTH_MODE": "local", "ORDERFLOW_AUTH_REQUIRED": "true"}
        ):
            reg = api_auth.lambda_handler(
                {
                    "rawPath": "/dev/auth/register",
                    "requestContext": {"http": {"method": "POST"}},
                    "body": json.dumps(
                        {
                            "name": "Sandbox Demo User",
                            "email": "sandbox@orderflow.edu",
                            "password": "SandboxPassword1",
                        }
                    ),
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(reg["statusCode"], 201)
            token = json.loads(reg["body"])["token"]
            user_id = json.loads(reg["body"])["user"]["userId"]

            # Client-supplied spoofed ownerId must be ignored
            order_resp = api_create_order.lambda_handler(
                {
                    "rawPath": "/dev/orders",
                    "requestContext": {"http": {"method": "POST"}},
                    "headers": {"Authorization": f"Bearer {token}"},
                    "body": json.dumps(
                        {
                            "orderId": "ORD-SANDBOX-1",
                            "customerId": "CUST-EDU-1",
                            "ownerId": "spoofed-admin",
                            "items": [{"productId": "MOUSE001", "quantity": 2}],
                        }
                    ),
                },
                None,
                repository=self.repo,
                workflow_client=mock_sfn,
            )
            self.assertEqual(order_resp["statusCode"], 202)
            persisted = self.repo.get_order("ORD-SANDBOX-1")
            self.assertEqual(persisted["ownerId"], user_id)
            self.assertNotEqual(persisted["ownerId"], "spoofed-admin")

    def test_sam_template_observability_auth_mode_and_requirements(self):
        raw = TEMPLATE_PATH.read_text(encoding="utf-8")
        req_path = LAMBDA_DIR / "requirements.txt"
        self.assertTrue(req_path.exists())

        # AuthMode default for academic sandbox + preserved cognito option
        self.assertRegex(raw, r"AuthMode:\s*\n\s*Type: String\s*\n\s*Default: local")
        self.assertIn("- cognito", raw)
        self.assertIn("LogRetentionDays:", raw)
        self.assertIn("StateMachineLogGroup:", raw)
        self.assertIn("HttpApiAccessLogGroup:", raw)
        self.assertIn("AccessLogSettings:", raw)
        self.assertIn("IncludeExecutionData: false", raw)
        self.assertIn("logs:CreateLogDelivery", raw)

        # Every Lambda function has a corresponding AWS::Logs::LogGroup
        log_groups = re.findall(r"([A-Za-z0-9]+LogGroup):\s*\n\s*Type: AWS::Logs::LogGroup", raw)
        # 14 API/Saga Lambda log groups + Authorizer + StateMachineLogGroup + HttpApiAccessLogGroup = 17
        self.assertEqual(len(log_groups), 17)

        # HTTP API Lambda Authorizer schema & route exceptions
        self.assertIn("DefaultAuthorizer: LocalTokenAuthorizer", raw)
        self.assertIn("AuthorizerPayloadFormatVersion: '2.0'", raw)
        self.assertIn("EnableSimpleResponses: true", raw)
        self.assertIn("EnableFunctionDefaultPermissions: true", raw)
        self.assertIn("ReauthorizeEvery: 0", raw)
        self.assertIn("LocalTokenAuthorizerFunctionArn:", raw)

        # Only POST /auth/register and POST /auth/login override Authorizer: NONE
        self.assertEqual(len(re.findall(r"Authorizer:\s*NONE", raw)), 2)

        # All 8 API Function ARN outputs exist
        for out_key in [
            "CustomersApiFunctionArn:",
            "NotificationsApiFunctionArn:",
            "ActivityApiFunctionArn:",
            "AuthApiFunctionArn:",
            "AccountApiFunctionArn:",
        ]:
            self.assertIn(out_key, raw)

    def test_lambda_authorizer_local_mode_and_create_order_auth_precedence(self):
        with patch.dict(
            os.environ, {"ORDERFLOW_AUTH_MODE": "local", "ORDERFLOW_AUTH_REQUIRED": "true"}
        ):
            # Missing / invalid / malformed tokens fail closed
            self.assertEqual(
                authorizer.lambda_handler({"headers": {}}, None, repository=self.repo),
                {"isAuthorized": False},
            )
            self.assertEqual(
                authorizer.lambda_handler(
                    {"headers": {"authorization": "Bearer invalid-token"}},
                    None,
                    repository=self.repo,
                ),
                {"isAuthorized": False},
            )

            # Register user -> authorizer succeeds and returns user context
            reg = api_auth.lambda_handler(
                {
                    "rawPath": "/dev/auth/register",
                    "requestContext": {"http": {"method": "POST"}},
                    "body": json.dumps(
                        {
                            "name": "Auth Edge Tester",
                            "email": "edge@orderflow.edu",
                            "password": "EdgePassword1",
                        }
                    ),
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(reg["statusCode"], 201)
            token = json.loads(reg["body"])["token"]
            user_id = json.loads(reg["body"])["user"]["userId"]

            auth_ok = authorizer.lambda_handler(
                {"headers": {"Authorization": f"Bearer {token}"}},
                None,
                repository=self.repo,
            )
            self.assertTrue(auth_ok["isAuthorized"])
            self.assertEqual(auth_ok["context"]["userId"], user_id)
            self.assertEqual(auth_ok["context"]["authProvider"], "local")

            # Unauthenticated POST /orders with malformed JSON must fail 401 BEFORE body validation (400)
            unauth_bad_json = api_create_order.lambda_handler(
                {"headers": {}, "body": "{malformed json"},
                None,
                repository=self.repo,
                workflow_client=MagicMock(),
            )
            self.assertEqual(unauth_bad_json["statusCode"], 401)

            # Repository error inside authorizer fails closed safely
            broken_repo = MagicMock()
            broken_repo.get_session_by_token.side_effect = repository.RepositoryError("ddb down")
            self.assertEqual(
                authorizer.lambda_handler(
                    {"headers": {"Authorization": f"Bearer {token}"}},
                    None,
                    repository=broken_repo,
                ),
                {"isAuthorized": False},
            )

            # Logout revokes session -> authorizer immediately rejects token
            logout_resp = api_auth.lambda_handler(
                {
                    "rawPath": "/dev/auth/logout",
                    "requestContext": {"http": {"method": "POST"}},
                    "headers": {"Authorization": f"Bearer {token}"},
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(logout_resp["statusCode"], 200)
            self.assertEqual(
                authorizer.lambda_handler(
                    {"headers": {"Authorization": f"Bearer {token}"}},
                    None,
                    repository=self.repo,
                ),
                {"isAuthorized": False},
            )


if __name__ == "__main__":
    unittest.main()
