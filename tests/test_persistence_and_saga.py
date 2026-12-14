from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
ASL_PATH = ROOT / "step-functions" / "order-workflow.asl.json"

if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import validate_order as validate_order_mod
import create_order as create_order_mod
import check_inventory as check_inventory_mod
import release_inventory as release_inventory_mod
import process_payment as process_payment_mod
import update_order_status as update_status_mod
from shared import repository_factory as repo_factory_mod
from shared import local_repository as local_repo_mod
from shared import dynamodb_repository as dynamo_repo_mod
from shared import repository as repo_mod


class SimulatedLambdaServiceError(Exception):
    """Simulates transient AWS Step Functions Lambda service/throttling errors."""

    def __init__(self, error_name, message):
        super().__init__(message)
        self.error_name = error_name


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


def run_asl_workflow(asl_definition, initial_input, handler_registry):
    """
    Deterministic local interpreter for step-functions/order-workflow.asl.json.

    Evaluates Task Parameters, ResultPath, Choice conditions, Retry policies,
    and Catch transitions without requiring AWS Step Functions.
    """
    states = asl_definition["States"]
    current_name = asl_definition["StartAt"]
    state_data = json.loads(json.dumps(initial_input))
    trace = []

    for _ in range(100):
        trace.append(current_name)
        state_def = states[current_name]
        state_type = state_def["Type"]

        if state_type == "Succeed":
            return {"status": "SUCCEEDED", "trace": trace, "output": state_data}

        if state_type == "Fail":
            return {
                "status": "FAILED",
                "error": state_def["Error"],
                "cause": state_def["Cause"],
                "trace": trace,
                "output": state_data,
            }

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
            fn_arn = params["FunctionName"]
            payload = params["Payload"]
            handler = handler_registry[fn_arn]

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
                except SimulatedLambdaServiceError as exc:
                    task_error = exc
                    if exc.error_name not in retryable_errors or attempt >= max_attempts:
                        break
                except Exception as exc:  # noqa: BLE001
                    task_error = exc
                    break

            if task_error is not None:
                caught = False
                for catch_rule in state_def.get("Catch", []):
                    errs = set(catch_rule["ErrorEquals"])
                    err_name = getattr(task_error, "error_name", type(task_error).__name__)
                    if "States.ALL" in errs or err_name in errs:
                        result_key = catch_rule["ResultPath"].replace("$.", "")
                        state_data[result_key] = {
                            "Error": err_name,
                            "Cause": str(task_error),
                        }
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

        raise AssertionError(f"Unsupported state type: {state_type}")

    raise AssertionError("Workflow exceeded maximum step limit")


class PersistenceAndSagaTests(unittest.TestCase):

    def setUp(self):
        self.repo = repo_factory_mod.reset_local_repository()
        self.asl = json.loads(ASL_PATH.read_text(encoding="utf-8"))
        self.handlers = {
            "${ValidateOrderLambdaArn}": validate_order_mod.lambda_handler,
            "${CreateOrderLambdaArn}": create_order_mod.lambda_handler,
            "${CheckInventoryLambdaArn}": check_inventory_mod.lambda_handler,
            "${ReleaseInventoryLambdaArn}": release_inventory_mod.lambda_handler,
            "${ProcessPaymentLambdaArn}": process_payment_mod.lambda_handler,
            "${UpdateOrderStatusLambdaArn}": update_status_mod.lambda_handler,
        }

    def test_order_persistence_and_duplicate_idempotency(self):
        order_input = {
            "orderId": "ORD-2001",
            "customerId": "CUST-201",
            "customerName": "Priya Verma",
            "items": [{"productId": "MONITOR001", "quantity": 1}],
        }

        created = create_order_mod.lambda_handler(order_input, None)
        self.assertEqual(created["status"], "CREATED")
        self.assertEqual(created["orderStatus"], "PROCESSING")
        self.assertEqual(created["totalAmount"], 18000)

        stored = self.repo.get_order("ORD-2001")
        self.assertIsNotNone(stored)
        self.assertEqual(stored["status"], "PROCESSING")
        self.assertIn("createdAt", stored)
        self.assertIn("updatedAt", stored)

        duplicate = create_order_mod.lambda_handler(order_input, None)
        self.assertEqual(duplicate["status"], "DUPLICATE_ORDER")
        self.assertTrue(duplicate["idempotentReplay"])

        conflicting = {
            "orderId": "ORD-2001",
            "customerId": "CUST-201",
            "items": [{"productId": "LAPTOP001", "quantity": 1}],
        }
        conflict = create_order_mod.lambda_handler(conflicting, None)
        self.assertEqual(conflict["status"], "IDEMPOTENCY_CONFLICT")

    def test_concurrent_inventory_reservations_prevent_overselling(self):
        # MONITOR001 has initialStock = 5. Launch 10 concurrent orders of 1 each.
        def reserve_one(idx):
            return check_inventory_mod.lambda_handler(
                {
                    "orderId": f"ORD-CONC-{idx}",
                    "items": [{"productId": "MONITOR001", "quantity": 1}],
                },
                None,
            )

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(reserve_one, range(10)))

        available_count = sum(1 for r in results if r["status"] == "AVAILABLE")
        oos_count = sum(1 for r in results if r["status"] == "OUT_OF_STOCK")
        self.assertEqual(available_count, 5)
        self.assertEqual(oos_count, 5)

        stock = self.repo.get_inventory(["MONITOR001"])["MONITOR001"]
        self.assertEqual(stock["availableStock"], 0)
        self.assertEqual(stock["reservedStock"], 5)

    def test_atomic_multi_item_reservation_no_partial_deduction_on_insufficient_stock(self):
        # MOUSE001 has 25 (enough), MONITOR001 has 5 (requesting 6 -> fails)
        res = check_inventory_mod.lambda_handler(
            {
                "orderId": "ORD-ATOMIC-FAIL",
                "items": [
                    {"productId": "MOUSE001", "quantity": 5},
                    {"productId": "MONITOR001", "quantity": 6},
                ],
            },
            None,
        )
        self.assertEqual(res["status"], "OUT_OF_STOCK")
        self.assertEqual(res["unavailableItems"], ["MONITOR001"])

        stock = self.repo.get_inventory(["MOUSE001", "MONITOR001"])
        self.assertEqual(stock["MOUSE001"]["availableStock"], 25)
        self.assertEqual(stock["MOUSE001"]["reservedStock"], 0)
        self.assertEqual(stock["MONITOR001"]["availableStock"], 5)

    def test_payment_success_failure_uniqueness_and_idempotency(self):
        p1 = process_payment_mod.lambda_handler(
            {"orderId": "ORD-PAY-1", "totalAmount": 65000}, None
        )
        self.assertEqual(p1["status"], "PAYMENT_SUCCESS")
        self.assertTrue(p1["simulated"])
        self.assertFalse(p1["idempotentReplay"])

        # Repeated request returns identical transactionId and marks replay
        p1_replay = process_payment_mod.lambda_handler(
            {"orderId": "ORD-PAY-1", "totalAmount": 65000}, None
        )
        self.assertEqual(p1_replay["status"], "PAYMENT_SUCCESS")
        self.assertEqual(p1_replay["transactionId"], p1["transactionId"])
        self.assertTrue(p1_replay["idempotentReplay"])

        # Conflicting amount for same orderId is rejected
        p1_conflict = process_payment_mod.lambda_handler(
            {"orderId": "ORD-PAY-1", "totalAmount": 1200}, None
        )
        self.assertEqual(p1_conflict["status"], "PAYMENT_REJECTED")

        # Distinct order gets a distinct unique transactionId
        p2 = process_payment_mod.lambda_handler(
            {"orderId": "ORD-PAY-2", "totalAmount": 65000}, None
        )
        self.assertEqual(p2["status"], "PAYMENT_SUCCESS")
        self.assertNotEqual(p1["transactionId"], p2["transactionId"])

        # Payment failure persists rejected transaction record
        p_fail = process_payment_mod.lambda_handler(
            {"orderId": "ORD-PAY-3", "totalAmount": 150000}, None
        )
        self.assertEqual(p_fail["status"], "PAYMENT_REJECTED")
        persisted_fail = self.repo.get_payment_by_order("ORD-PAY-3")
        self.assertIsNotNone(persisted_fail)
        self.assertEqual(persisted_fail["status"], "PAYMENT_REJECTED")

    def test_inventory_compensation_and_duplicate_release_protection(self):
        reserve = check_inventory_mod.lambda_handler(
            {
                "orderId": "ORD-COMP-1",
                "items": [{"productId": "LAPTOP001", "quantity": 3}],
            },
            None,
        )
        self.assertEqual(reserve["status"], "AVAILABLE")
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 7)
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["reservedStock"], 3)

        rel1 = release_inventory_mod.lambda_handler(
            {"orderId": "ORD-COMP-1", "reason": "PAYMENT_REJECTED"}, None
        )
        self.assertEqual(rel1["status"], "RELEASED")
        self.assertFalse(rel1["idempotentReplay"])
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 10)
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["reservedStock"], 0)

        # Second release must NOT double-restore stock
        rel2 = release_inventory_mod.lambda_handler(
            {"orderId": "ORD-COMP-1", "reason": "PAYMENT_REJECTED"}, None
        )
        self.assertEqual(rel2["status"], "ALREADY_RELEASED")
        self.assertTrue(rel2["idempotentReplay"])
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 10)

        # Unreserved order returns NO_RESERVATION
        rel_none = release_inventory_mod.lambda_handler({"orderId": "ORD-NOPE"}, None)
        self.assertEqual(rel_none["status"], "NO_RESERVATION")

    def test_saga_workflow_end_to_end_success_and_duplicate_guard(self):
        order_input = {
            "orderId": "ORD-SAGA-OK",
            "customerId": "CUST-901",
            "items": [
                {"productId": "LAPTOP001", "quantity": 1},
                {"productId": "MOUSE001", "quantity": 2},
            ],
        }
        run1 = run_asl_workflow(self.asl, order_input, self.handlers)
        self.assertEqual(run1["status"], "SUCCEEDED")
        self.assertEqual(
            run1["trace"],
            [
                "ValidateOrder",
                "CheckValidation",
                "CreateOrder",
                "CheckOrderCreated",
                "ReserveInventory",
                "CheckInventoryResult",
                "ProcessPayment",
                "CheckPayment",
                "CompleteOrder",
                "OrderConfirmed",
            ],
        )

        stored = self.repo.get_order("ORD-SAGA-OK")
        self.assertEqual(stored["status"], "COMPLETED")
        self.assertEqual(stored["totalAmount"], 67400)
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 9)

        # Re-submitting same orderId triggers duplicate guard without re-charging/re-reserving
        run2 = run_asl_workflow(self.asl, order_input, self.handlers)
        self.assertEqual(run2["status"], "FAILED")
        self.assertEqual(run2["error"], "DuplicateOrderRejected")
        self.assertEqual(self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]["availableStock"], 9)

    def test_saga_workflow_compensates_inventory_on_payment_failure(self):
        # 2 Laptops = 130,000 INR (> 100,000 transaction limit -> PAYMENT_REJECTED)
        order_input = {
            "orderId": "ORD-SAGA-PAYFAIL",
            "customerId": "CUST-902",
            "items": [{"productId": "LAPTOP001", "quantity": 2}],
        }
        run = run_asl_workflow(self.asl, order_input, self.handlers)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["error"], "PaymentFailed")
        self.assertIn("ReleaseInventoryOnPaymentFailure", run["trace"])
        self.assertIn("PersistPaymentFailedStatus", run["trace"])

        # Inventory was reserved and then released back to 10
        stock = self.repo.get_inventory(["LAPTOP001"])["LAPTOP001"]
        self.assertEqual(stock["availableStock"], 10)
        self.assertEqual(stock["reservedStock"], 0)

        stored = self.repo.get_order("ORD-SAGA-PAYFAIL")
        self.assertEqual(stored["status"], "PAYMENT_REJECTED")

    def test_saga_workflow_persists_out_of_stock_status(self):
        order_input = {
            "orderId": "ORD-SAGA-OOS",
            "customerId": "CUST-903",
            "items": [{"productId": "MONITOR001", "quantity": 10}],
        }
        run = run_asl_workflow(self.asl, order_input, self.handlers)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["error"], "OrderRejected")
        self.assertIn("PersistOutOfStockStatus", run["trace"])
        self.assertEqual(self.repo.get_order("ORD-SAGA-OOS")["status"], "OUT_OF_STOCK")

    def test_saga_workflow_retries_transient_error_and_succeeds(self):
        calls = {"count": 0}

        def flaky_payment(payload, context):
            calls["count"] += 1
            if calls["count"] <= 2:
                raise SimulatedLambdaServiceError(
                    "Lambda.TooManyRequestsException", "Rate exceeded"
                )
            return process_payment_mod.lambda_handler(payload, context)

        handlers = {**self.handlers, "${ProcessPaymentLambdaArn}": flaky_payment}
        order_input = {
            "orderId": "ORD-SAGA-RETRY",
            "customerId": "CUST-904",
            "items": [{"productId": "KEYBOARD001", "quantity": 2}],
        }
        run = run_asl_workflow(self.asl, order_input, handlers)
        self.assertEqual(run["status"], "SUCCEEDED")
        self.assertEqual(calls["count"], 3)
        self.assertEqual(self.repo.get_order("ORD-SAGA-RETRY")["status"], "COMPLETED")

    def test_saga_workflow_compensates_on_exhausted_payment_retries(self):
        def always_failing_payment(_payload, _context):
            raise SimulatedLambdaServiceError("Lambda.ServiceException", "Downstream outage")

        handlers = {**self.handlers, "${ProcessPaymentLambdaArn}": always_failing_payment}
        order_input = {
            "orderId": "ORD-SAGA-TECHFAIL",
            "customerId": "CUST-905",
            "items": [{"productId": "HEADPHONE001", "quantity": 4}],
        }
        run = run_asl_workflow(self.asl, order_input, handlers)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["error"], "WorkflowTechnicalFailure")
        self.assertIn("CompensateInventoryOnTechnicalFailure", run["trace"])
        self.assertIn("PersistTechnicalFailure", run["trace"])

        # Reserved headphones (4) must be released back to 20
        stock = self.repo.get_inventory(["HEADPHONE001"])["HEADPHONE001"]
        self.assertEqual(stock["availableStock"], 20)
        self.assertEqual(stock["reservedStock"], 0)
        self.assertEqual(self.repo.get_order("ORD-SAGA-TECHFAIL")["status"], "FAILED")

    def test_sqlite_local_adapter_persists_and_handles_concurrency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "orderflow-test.db"
            sqlite_repo = local_repo_mod.SQLiteOrderRepository(db_path)
            repo_factory_mod.set_repository_override(sqlite_repo)

            order_input = {
                "orderId": "ORD-SQLITE-1",
                "customerId": "CUST-700",
                "items": [{"productId": "MONITOR001", "quantity": 2}],
            }
            run = run_asl_workflow(self.asl, order_input, self.handlers)
            self.assertEqual(run["status"], "SUCCEEDED")

            # Re-open SQLite DB from disk in a fresh adapter instance to verify durability
            reopened = local_repo_mod.SQLiteOrderRepository(db_path)
            self.assertEqual(reopened.get_order("ORD-SQLITE-1")["status"], "COMPLETED")
            self.assertEqual(
                reopened.get_inventory(["MONITOR001"])["MONITOR001"]["availableStock"], 3
            )
            self.assertEqual(
                reopened.get_payment_by_order("ORD-SQLITE-1")["status"], "PAYMENT_SUCCESS"
            )

            # Concurrency test against remaining 3 MONITOR001 units
            repo_factory_mod.set_repository_override(reopened)

            def reserve_monitor(i):
                return check_inventory_mod.lambda_handler(
                    {
                        "orderId": f"ORD-SQLITE-CONC-{i}",
                        "items": [{"productId": "MONITOR001", "quantity": 1}],
                    },
                    None,
                )

            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(reserve_monitor, range(6)))

            self.assertEqual(sum(1 for r in results if r["status"] == "AVAILABLE"), 3)
            self.assertEqual(sum(1 for r in results if r["status"] == "OUT_OF_STOCK"), 3)

    def test_dynamodb_backend_fails_closed_without_silent_fallback(self):
        with patch.dict(
            os.environ,
            {"ORDERFLOW_STORAGE_BACKEND": "dynamodb"},
            clear=False,
        ):
            repo_factory_mod.set_repository_override(None)
            with self.assertRaises(repo_mod.RepositoryConfigurationError):
                repo_factory_mod.get_repository()

    def test_dynamodb_repository_executes_transactional_writes_with_mocked_resource(self):
        mock_resource = MagicMock()
        mock_client = MagicMock()
        mock_resource.meta.client = mock_client

        repo = dynamo_repo_mod.DynamoDBOrderRepository(
            orders_table="OrdersTable",
            inventory_table="InventoryTable",
            payments_table="PaymentsTable",
            idempotency_table="IdempotencyTable",
            dynamodb_resource=mock_resource,
        )
        self.assertEqual(repo.backend_name, "dynamodb")

        repo.create_order_idempotent(
            {
                "orderId": "ORD-DDB-1",
                "customerId": "CUST-1",
                "items": [{"productId": "MOUSE001", "quantity": 2}],
                "totalAmount": 2400,
                "currency": "INR",
                "status": "PROCESSING",
            },
            "hash-abc",
        )
        self.assertTrue(mock_client.transact_write_items.called)
        tx_items = mock_client.transact_write_items.call_args.kwargs["TransactItems"]
        self.assertEqual(len(tx_items), 2)
        self.assertEqual(
            tx_items[0]["Put"]["ConditionExpression"],
            "attribute_not_exists(idempotencyKey)",
        )
        self.assertEqual(
            tx_items[1]["Put"]["ConditionExpression"],
            "attribute_not_exists(orderId)",
        )

    def test_dynamodb_cancellation_reasons_and_exception_mapping(self):
        class FakeClientError(Exception):
            def __init__(self, code, cancellation_reasons=None):
                super().__init__(code)
                self.response = {"Error": {"Code": code}}
                if cancellation_reasons is not None:
                    self.response["CancellationReasons"] = cancellation_reasons

        mock_resource = MagicMock()
        mock_client = MagicMock()
        mock_resource.meta.client = mock_client
        orders_table = MagicMock()
        inventory_table = MagicMock()
        payments_table = MagicMock()
        idem_table = MagicMock()

        def table_lookup(name):
            return {
                "OrdersTable": orders_table,
                "InventoryTable": inventory_table,
                "PaymentsTable": payments_table,
                "IdempotencyTable": idem_table,
            }[name]

        mock_resource.Table.side_effect = table_lookup

        repo = dynamo_repo_mod.DynamoDBOrderRepository(
            orders_table="OrdersTable",
            inventory_table="InventoryTable",
            payments_table="PaymentsTable",
            idempotency_table="IdempotencyTable",
            dynamodb_resource=mock_resource,
        )

        with patch.object(
            dynamo_repo_mod, "_get_client_error_class", return_value=FakeClientError
        ):
            # 1. TransactionConflict in CancellationReasons maps to TransientStorageError (not ALREADY_RELEASED)
            idem_table.get_item.return_value = {
                "Item": {
                    "idempotencyKey": "INV_RESERVE#ORD-1",
                    "scope": "INVENTORY",
                    "reservationStatus": "RESERVED",
                    "items": {"MOUSE001": 2},
                }
            }
            mock_client.transact_write_items.side_effect = FakeClientError(
                "TransactionCanceledException",
                [{"Code": "None"}, {"Code": "TransactionConflict"}],
            )
            with self.assertRaises(repo_mod.TransientStorageError):
                repo.release_inventory("ORD-1")

            # 2. ConditionalCheckFailed on index 0 in release_inventory -> ALREADY_RELEASED
            mock_client.transact_write_items.side_effect = FakeClientError(
                "TransactionCanceledException",
                [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}],
            )
            rel = repo.release_inventory("ORD-1")
            self.assertEqual(rel["status"] if "status" in rel else rel["outcome"], "ALREADY_RELEASED")

            # 3. ConditionalCheckFailed on inventory index (data integrity mismatch) -> RepositoryError
            mock_client.transact_write_items.side_effect = FakeClientError(
                "TransactionCanceledException",
                [{"Code": "None"}, {"Code": "ConditionalCheckFailed"}],
            )
            with self.assertRaises(repo_mod.RepositoryError):
                repo.release_inventory("ORD-1")

            # 4. Reserve inventory stock condition failure -> InsufficientStockError
            idem_table.get_item.return_value = {}
            inventory_table.get_item.return_value = {
                "Item": {"productId": "MONITOR001", "availableStock": 1, "reservedStock": 0}
            }
            mock_client.transact_write_items.side_effect = FakeClientError(
                "TransactionCanceledException",
                [{"Code": "None"}, {"Code": "ConditionalCheckFailed"}],
            )
            with self.assertRaises(repo_mod.InsufficientStockError):
                repo.reserve_inventory("ORD-2", {"MONITOR001": 4})

            # 5. Retried payment with race condition replays stored idempotent record without duplicating
            stored_payload = json.dumps(
                {
                    "status": "PAYMENT_SUCCESS",
                    "orderId": "ORD-3",
                    "amount": 1200,
                    "currency": "INR",
                    "transactionId": "TXN-ABC123456789",
                    "simulated": True,
                    "createdAt": "2026-12-14T00:00:00Z",
                    "message": "Payment authorized successfully (simulated)",
                }
            )
            idem_table.get_item.side_effect = [
                {},  # initial check misses before concurrent writer commits
                {
                    "Item": {
                        "idempotencyKey": "PAYMENT#ORD-3",
                        "scope": "PAYMENT",
                        "requestHash": "hash-pay",
                        "responsePayload": stored_payload,
                    }
                },
            ]
            mock_client.transact_write_items.side_effect = FakeClientError(
                "TransactionCanceledException",
                [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}],
            )
            replay = repo.process_payment_idempotent(
                "ORD-3", 1200, "INR", "hash-pay", lambda _o, _a: ("PAYMENT_SUCCESS", None)
            )
            self.assertEqual(replay["transactionId"], "TXN-ABC123456789")
            self.assertTrue(replay["idempotentReplay"])

            # 6. ResourceNotFoundException / ValidationException map consistently to domain exceptions
            idem_table.get_item.side_effect = None
            orders_table.update_item.side_effect = FakeClientError("ResourceNotFoundException")
            with self.assertRaises(repo_mod.RepositoryConfigurationError):
                repo.update_order_status("ORD-4", "COMPLETED")

            orders_table.update_item.side_effect = FakeClientError("ConditionalCheckFailedException")
            with self.assertRaises(repo_mod.OrderNotFoundError):
                repo.update_order_status("ORD-4", "COMPLETED")

            orders_table.update_item.side_effect = FakeClientError("ValidationException")
            with self.assertRaises(repo_mod.RepositoryError):
                repo.update_order_status("ORD-4", "COMPLETED")

    def test_asl_uses_parameterized_arns_with_no_hardcoded_placeholders(self):
        raw = ASL_PATH.read_text(encoding="utf-8")
        self.assertNotIn("VALIDATE_ORDER_LAMBDA_ARN", raw)
        self.assertNotIn("CHECK_INVENTORY_LAMBDA_ARN", raw)
        self.assertNotIn("PROCESS_PAYMENT_LAMBDA_ARN", raw)
        self.assertNotIn("arn:aws:iam::", raw)
        for token in [
            "${ValidateOrderLambdaArn}",
            "${CreateOrderLambdaArn}",
            "${CheckInventoryLambdaArn}",
            "${ReleaseInventoryLambdaArn}",
            "${ProcessPaymentLambdaArn}",
            "${UpdateOrderStatusLambdaArn}",
        ]:
            self.assertIn(token, raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
