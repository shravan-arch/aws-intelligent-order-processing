import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
BACKEND_DIR = ROOT / "backend"
ASL_PATH = ROOT / "step-functions" / "order-workflow.asl.json"
TESTS_DIR = ROOT / "tests"

for path_entry in (str(LAMBDA_DIR), str(BACKEND_DIR), str(TESTS_DIR)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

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
import local_server
import process_payment
import release_inventory
import update_order_status
import validate_order
from shared import auth
from shared import dynamodb_repository
from shared import local_repository
from shared import repository
from shared import repository_factory
from test_api_and_template import MockStepFunctionsClient


class AdvancedBackendFeaturesTests(unittest.TestCase):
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

    def _register_user(self, name, email, password="Password123"):
        resp = api_auth.lambda_handler(
            {
                "requestContext": {"http": {"method": "POST", "path": "/auth/register"}},
                "body": json.dumps({"name": name, "email": email, "password": password}),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(resp["statusCode"], 201)
        body = json.loads(resp["body"])
        return body["token"], body["user"]

    def _auth_headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    # ------------------------------------------------------------------
    # Products & Inventory adjustments
    # ------------------------------------------------------------------

    def test_product_details_and_stock_adjustment_records_movements_and_low_stock(self):
        # Retrieve individual product KEYBOARD001 (initial stock 15, threshold 5)
        detail_resp = api_products.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/products/KEYBOARD001"}},
                "pathParameters": {"productId": "KEYBOARD001"},
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(detail_resp["statusCode"], 200)
        detail_body = json.loads(detail_resp["body"])
        self.assertEqual(detail_body["product"]["productId"], "KEYBOARD001")
        self.assertEqual(detail_body["product"]["stockStatus"], "IN_STOCK")
        self.assertEqual(detail_body["movements"], [])

        # Adjust stock down by 11 -> remaining 4 (LOW_STOCK)
        adj_resp = api_products.lambda_handler(
            {
                "requestContext": {
                    "http": {"method": "POST", "path": "/products/KEYBOARD001/adjust-stock"}
                },
                "pathParameters": {"productId": "KEYBOARD001"},
                "body": json.dumps({"delta": -11, "reason": "Damaged units audit"}),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(adj_resp["statusCode"], 200)
        adj_body = json.loads(adj_resp["body"])
        self.assertEqual(adj_body["product"]["availableStock"], 4)
        self.assertEqual(adj_body["product"]["stockStatus"], "LOW_STOCK")
        self.assertEqual(adj_body["movement"]["delta"], -11)

        # Exceeding negative adjustment fails without mutating stock
        bad_resp = api_products.lambda_handler(
            {
                "requestContext": {
                    "http": {"method": "POST", "path": "/products/KEYBOARD001/adjust-stock"}
                },
                "pathParameters": {"productId": "KEYBOARD001"},
                "body": json.dumps({"delta": -10, "reason": "Invalid deduction"}),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(bad_resp["statusCode"], 400)

        # Movement history now shows 1 item, notifications contain LOW_STOCK, activity recorded
        detail_after = json.loads(
            api_products.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/products/KEYBOARD001"}},
                    "pathParameters": {"productId": "KEYBOARD001"},
                },
                None,
                repository=self.repo,
            )["body"]
        )
        self.assertEqual(len(detail_after["movements"]), 1)

        notifs = json.loads(
            api_notifications.lambda_handler(
                {"requestContext": {"http": {"method": "GET", "path": "/notifications"}}},
                None,
                repository=self.repo,
            )["body"]
        )
        self.assertTrue(any(n["eventType"] == "LOW_STOCK" for n in notifs["notifications"]))

        activity = json.loads(
            api_activity.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/activity"}},
                    "queryStringParameters": {"eventType": "INVENTORY_ADJUSTED"},
                },
                None,
                repository=self.repo,
            )["body"]
        )
        self.assertEqual(activity["count"], 1)

    # ------------------------------------------------------------------
    # Customer CRUD & order aggregation + multi-user isolation
    # ------------------------------------------------------------------

    def test_customers_crud_order_metrics_and_owner_isolation(self):
        token_a, user_a = self._register_user("Alice", "alice@example.com")
        token_b, _user_b = self._register_user("Bob", "bob@example.com")

        with patch.dict(os.environ, {"ORDERFLOW_AUTH_REQUIRED": "true"}):
            # Alice creates a customer
            create_resp = api_customers.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST", "path": "/customers"}},
                    "headers": self._auth_headers(token_a),
                    "body": json.dumps(
                        {
                            "customerId": "CUST-901",
                            "name": "Acme Retail",
                            "email": "orders@acmeretail.in",
                            "phone": "+91-9800000001",
                            "company": "Acme Pvt Ltd",
                        }
                    ),
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(create_resp["statusCode"], 201)

            # Alice places a completed order for CUST-901
            order_resp = api_create_order.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST", "path": "/orders"}},
                    "headers": {
                        **self._auth_headers(token_a),
                        "Idempotency-Key": "alice-order-901",
                    },
                    "body": json.dumps(
                        {
                            "orderId": "ORD-ALICE-901",
                            "customerId": "CUST-901",
                            "items": [{"productId": "KEYBOARD001", "quantity": 2}],
                        }
                    ),
                },
                None,
                repository=self.repo,
                workflow_client=self.mock_sfn,
            )
            self.assertEqual(order_resp["statusCode"], 202)
            order_id = json.loads(order_resp["body"])["orderId"]

            # Customer details show updated order totals for Alice
            cust_detail = api_customers.lambda_handler(
                {
                    "requestContext": {
                        "http": {"method": "GET", "path": "/customers/CUST-901"}
                    },
                    "headers": self._auth_headers(token_a),
                    "pathParameters": {"customerId": "CUST-901"},
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(cust_detail["statusCode"], 200)
            cust_body = json.loads(cust_detail["body"])
            self.assertEqual(cust_body["customer"]["totalOrders"], 1)
            self.assertEqual(cust_body["customer"]["totalSpending"], 7000)
            self.assertEqual(len(cust_body["orders"]), 1)

            # Update customer details
            upd_resp = api_customers.lambda_handler(
                {
                    "requestContext": {
                        "http": {"method": "PUT", "path": "/customers/CUST-901"}
                    },
                    "headers": self._auth_headers(token_a),
                    "pathParameters": {"customerId": "CUST-901"},
                    "body": json.dumps(
                        {"name": "Acme Retail Updated", "notes": "Priority account"}
                    ),
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(upd_resp["statusCode"], 200)
            self.assertEqual(
                json.loads(upd_resp["body"])["customer"]["name"],
                "Acme Retail Updated",
            )

            # Bob cannot see Alice's customers, orders, notifications, or activity
            bob_customers = json.loads(
                api_customers.lambda_handler(
                    {
                        "requestContext": {"http": {"method": "GET", "path": "/customers"}},
                        "headers": self._auth_headers(token_b),
                    },
                    None,
                    repository=self.repo,
                )["body"]
            )
            self.assertEqual(bob_customers["count"], 0)

            bob_order = api_get_orders.lambda_handler(
                {
                    "requestContext": {
                        "http": {"method": "GET", "path": f"/orders/{order_id}"}
                    },
                    "headers": self._auth_headers(token_b),
                    "pathParameters": {"orderId": order_id},
                },
                None,
                repository=self.repo,
            )
            self.assertEqual(bob_order["statusCode"], 404)

            bob_notifs = json.loads(
                api_notifications.lambda_handler(
                    {
                        "requestContext": {
                            "http": {"method": "GET", "path": "/notifications"}
                        },
                        "headers": self._auth_headers(token_b),
                    },
                    None,
                    repository=self.repo,
                )["body"]
            )
            self.assertEqual(len(bob_notifs["notifications"]), 0)

            # Unauthenticated call fails with 401 when auth is required
            unauth_resp = api_get_orders.lambda_handler(
                {"requestContext": {"http": {"method": "GET", "path": "/orders"}}},
                None,
                repository=self.repo,
            )
            self.assertEqual(unauth_resp["statusCode"], 401)
            self.assertEqual(user_a["email"], "alice@example.com")

    # ------------------------------------------------------------------
    # Notifications read & mark-all-read
    # ------------------------------------------------------------------

    def test_notifications_mark_read_and_mark_all_read(self):
        n1 = self.repo.create_notification(
            owner_id=auth.DEFAULT_OWNER_ID,
            event_type="ORDER_COMPLETED",
            title="Order completed",
            message="Order #1 succeeded",
            severity="success",
        )
        self.repo.create_notification(
            owner_id=auth.DEFAULT_OWNER_ID,
            event_type="ORDER_FAILED",
            title="Order failed",
            message="Order #2 failed",
            severity="error",
        )

        list_resp = json.loads(
            api_notifications.lambda_handler(
                {"requestContext": {"http": {"method": "GET", "path": "/notifications"}}},
                None,
                repository=self.repo,
            )["body"]
        )
        self.assertEqual(list_resp["unreadCount"], 2)

        mark_one = api_notifications.lambda_handler(
            {
                "requestContext": {
                    "http": {
                        "method": "POST",
                        "path": f"/notifications/{n1['notificationId']}/read",
                    }
                },
                "pathParameters": {"notificationId": n1["notificationId"]},
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(mark_one["statusCode"], 200)
        self.assertTrue(json.loads(mark_one["body"])["notification"]["read"])

        mark_all = api_notifications.lambda_handler(
            {
                "requestContext": {
                    "http": {"method": "POST", "path": "/notifications/read-all"}
                }
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(mark_all["statusCode"], 200)
        self.assertEqual(json.loads(mark_all["body"])["unreadCount"], 0)

    # ------------------------------------------------------------------
    # Authentication, Profile, Settings & Cognito JWT Claims Mode
    # ------------------------------------------------------------------

    def test_auth_login_logout_profile_password_and_settings(self):
        token, user = self._register_user("Priya Nair", "priya@example.com", "SecretPass1")
        self.assertTrue(len(token) > 10)

        # Duplicate registration fails with 409
        dup_resp = api_auth.lambda_handler(
            {
                "requestContext": {"http": {"method": "POST", "path": "/auth/register"}},
                "body": json.dumps(
                    {"name": "Priya", "email": "priya@example.com", "password": "SecretPass1"}
                ),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(dup_resp["statusCode"], 409)

        # Profile update
        prof_resp = api_account.lambda_handler(
            {
                "requestContext": {"http": {"method": "PUT", "path": "/profile"}},
                "headers": self._auth_headers(token),
                "body": json.dumps(
                    {
                        "name": "Priya Nair-Sharma",
                        "jobTitle": "Lead Operations Architect",
                        "company": "OrderFlow Corp",
                    }
                ),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(prof_resp["statusCode"], 200)
        self.assertEqual(
            json.loads(prof_resp["body"])["profile"]["jobTitle"],
            "Lead Operations Architect",
        )

        # Password change & re-login with new password
        pw_resp = api_account.lambda_handler(
            {
                "requestContext": {"http": {"method": "POST", "path": "/profile/password"}},
                "headers": self._auth_headers(token),
                "body": json.dumps(
                    {"currentPassword": "SecretPass1", "newPassword": "UpdatedPass2"}
                ),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(pw_resp["statusCode"], 200)

        login_resp = api_auth.lambda_handler(
            {
                "requestContext": {"http": {"method": "POST", "path": "/auth/login"}},
                "body": json.dumps(
                    {"email": "priya@example.com", "password": "UpdatedPass2"}
                ),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(login_resp["statusCode"], 200)
        new_token = json.loads(login_resp["body"])["token"]

        # Settings update & retrieval
        set_resp = api_account.lambda_handler(
            {
                "requestContext": {"http": {"method": "PUT", "path": "/settings"}},
                "headers": self._auth_headers(new_token),
                "body": json.dumps(
                    {
                        "density": "compact",
                        "defaultOrderLimit": 50,
                        "notifyOnLowStock": False,
                    }
                ),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(set_resp["statusCode"], 200)
        get_set = json.loads(
            api_account.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/settings"}},
                    "headers": self._auth_headers(new_token),
                },
                None,
                repository=self.repo,
            )["body"]
        )
        self.assertEqual(get_set["settings"]["density"], "compact")
        self.assertEqual(get_set["settings"]["defaultOrderLimit"], 50)
        self.assertFalse(get_set["settings"]["notifyOnLowStock"])

        # Logout revokes session
        api_auth.lambda_handler(
            {
                "requestContext": {"http": {"method": "POST", "path": "/auth/logout"}},
                "headers": self._auth_headers(new_token),
            },
            None,
            repository=self.repo,
        )
        me_after_logout = api_auth.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET", "path": "/auth/me"}},
                "headers": self._auth_headers(new_token),
            },
            None,
            repository=self.repo,
        )
        self.assertEqual(me_after_logout["statusCode"], 401)
        self.assertEqual(user["authProvider"], "local")

    def test_cognito_mode_derives_identity_from_verified_jwt_claims_only(self):
        cognito_event = {
            "requestContext": {
                "http": {"method": "GET", "path": "/auth/me"},
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "cognito-sub-12345",
                            "email": "cloud@orderflow.io",
                            "name": "Cloud Operator",
                        }
                    }
                },
            }
        }
        with patch.dict(
            os.environ, {"ORDERFLOW_AUTH_MODE": "cognito", "ORDERFLOW_AUTH_REQUIRED": "true"}
        ):
            me_resp = api_auth.lambda_handler(cognito_event, None, repository=self.repo)
            self.assertEqual(me_resp["statusCode"], 200)
            body = json.loads(me_resp["body"])
            self.assertEqual(body["authMode"], "cognito")
            self.assertEqual(body["user"]["userId"], "cognito-sub-12345")
            self.assertEqual(body["user"]["authProvider"], "cognito")

            # Missing claims fail closed
            no_claims = api_auth.lambda_handler(
                {"requestContext": {"http": {"method": "GET", "path": "/auth/me"}}},
                None,
                repository=self.repo,
            )
            self.assertEqual(no_claims["statusCode"], 401)

    # ------------------------------------------------------------------
    # SQLite persistence & local server router smoke test
    # ------------------------------------------------------------------

    def test_sqlite_persistence_survives_restart_for_customers_notifications_settings(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "orders_v2.db"
            repo1 = local_repository.SQLiteOrderRepository(db_path=str(db_path))
            repo1.upsert_customer(
                {"customerId": "CUST-SQL", "name": "SQL Customer", "company": "DataCo"},
                owner_id="usr-sql-1",
            )
            repo1.create_notification(
                owner_id="usr-sql-1",
                event_type="LOW_STOCK",
                title="Low stock alert",
                message="USB Hub low",
                severity="warning",
            )
            repo1.update_user_settings("usr-sql-1", {"density": "compact"})

            repo2 = local_repository.SQLiteOrderRepository(db_path=str(db_path))
            customers = repo2.list_customers(owner_id="usr-sql-1")
            self.assertEqual(len(customers), 1)
            self.assertEqual(customers[0]["name"], "SQL Customer")
            notifs = repo2.list_notifications(owner_id="usr-sql-1")
            self.assertEqual(notifs["unreadCount"], 1)
            settings = repo2.get_user_settings("usr-sql-1")
            self.assertEqual(settings["density"], "compact")

    def test_dynamodb_repository_app_data_notifications_and_activity(self):
        # Verify DynamoDBOrderRepository app_data_table calls via mocked boto3 tables
        mock_client = MagicMock()
        mock_orders_table = MagicMock()
        mock_inventory_table = MagicMock()
        mock_payments_table = MagicMock()
        mock_idempotency_table = MagicMock()
        mock_app_data_table = MagicMock()
        mock_app_data_table.query.return_value = {"Items": []}

        class FakeResource:
            def __init__(self):
                self.meta = MagicMock()
                self.meta.client = mock_client

            def Table(self, name):
                mapping = {
                    "orders-t": mock_orders_table,
                    "inv-t": mock_inventory_table,
                    "pay-t": mock_payments_table,
                    "idem-t": mock_idempotency_table,
                    "app-t": mock_app_data_table,
                }
                return mapping[name]

        dyn_repo = dynamodb_repository.DynamoDBOrderRepository(
            orders_table="orders-t",
            inventory_table="inv-t",
            payments_table="pay-t",
            idempotency_table="idem-t",
            app_data_table="app-t",
            dynamodb_resource=FakeResource(),
        )
        notif = dyn_repo.create_notification(
            owner_id="usr-1",
            event_type="ORDER_COMPLETED",
            title="Done",
            message="Completed",
        )
        self.assertEqual(notif["ownerId"], "usr-1")
        self.assertTrue(mock_app_data_table.put_item.called)

        dyn_repo.record_activity(
            owner_id="usr-1",
            event_type="ORDER_CREATED",
            actor_id="usr-1",
            actor_label="Tester",
            summary="Created order",
        )
        self.assertEqual(mock_app_data_table.put_item.call_count, 2)


if __name__ == "__main__":
    unittest.main()
