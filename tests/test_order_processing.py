import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
DOCS_SCHEMAS_DIR = ROOT / "docs" / "schemas"
SAMPLE_ORDER_PATH = ROOT / "tests" / "sample-orders.json"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validate_order_mod = load_module(LAMBDA_DIR / "validate_order.py", "validate_order")
check_inventory_mod = load_module(LAMBDA_DIR / "check_inventory.py", "check_inventory")
process_payment_mod = load_module(LAMBDA_DIR / "process_payment.py", "process_payment")
catalog_mod = load_module(LAMBDA_DIR / "shared" / "catalog.py", "catalog")

validate_order = validate_order_mod.lambda_handler
check_inventory = check_inventory_mod.lambda_handler
process_payment = process_payment_mod.lambda_handler


class OrderProcessingTests(unittest.TestCase):

    def setUp(self):
        self.order = {
            "orderId": "ORD001",
            "customerId": "CUST001",
            "items": [
                {"productId": "LAPTOP001", "quantity": 1},
                {"productId": "MOUSE001", "quantity": 3},
            ],
        }

    def test_successful_order_without_client_total(self):
        validation = validate_order(self.order, None)
        self.assertEqual(validation["status"], "VALIDATED")
        self.assertEqual(validation["totalAmount"], 68600)
        self.assertEqual(validation["currency"], "INR")

        inventory = check_inventory(validation, None)
        self.assertEqual(inventory["status"], "AVAILABLE")

        payment = process_payment(validation, None)
        self.assertEqual(payment["status"], "PAYMENT_SUCCESS")
        self.assertEqual(payment["amount"], 68600)
        self.assertEqual(payment["transactionId"], "TXN-ORD001")

    def test_sample_order_fixture_succeeds(self):
        sample_order = json.loads(SAMPLE_ORDER_PATH.read_text(encoding="utf-8"))
        validation = validate_order(sample_order, None)
        self.assertEqual(validation["status"], "VALIDATED")
        self.assertEqual(validation["totalAmount"], 68600)
        self.assertEqual(check_inventory(validation, None)["status"], "AVAILABLE")
        self.assertEqual(process_payment(validation, None)["status"], "PAYMENT_SUCCESS")

    def test_client_supplied_tampered_total_is_overridden_by_catalog(self):
        tampered_order = {
            "orderId": "ORD-TAMPER",
            "customerId": "CUST001",
            "items": [{"productId": "LAPTOP001", "quantity": 1}],
            "totalAmount": 1,
        }
        result = validate_order(tampered_order, None)
        self.assertEqual(result["status"], "VALIDATED")
        self.assertEqual(result["totalAmount"], 65000)

    def test_missing_required_fields_rejected(self):
        result = validate_order({"orderId": "ORD002"}, None)
        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["reason"], "Missing required fields")
        self.assertIn("customerId", result["missingFields"])
        self.assertIn("items", result["missingFields"])

    def test_empty_or_whitespace_identifiers_rejected(self):
        for bad_id in ["", "   ", "\t\n", None, 123]:
            with self.subTest(bad_id=bad_id):
                order = {
                    "orderId": bad_id,
                    "customerId": "CUST001",
                    "items": [{"productId": "MOUSE001", "quantity": 1}],
                }
                self.assertEqual(validate_order(order, None)["status"], "REJECTED")

                order_bad_customer = {
                    "orderId": "ORD002",
                    "customerId": bad_id,
                    "items": [{"productId": "MOUSE001", "quantity": 1}],
                }
                self.assertEqual(
                    validate_order(order_bad_customer, None)["status"], "REJECTED"
                )

    def test_boolean_and_non_finite_amounts_rejected(self):
        invalid_amounts = [
            True,
            False,
            float("nan"),
            float("inf"),
            float("-inf"),
            0,
            -100,
            "2500",
            None,
        ]
        for bad_amount in invalid_amounts:
            with self.subTest(bad_amount=bad_amount):
                order = {
                    "orderId": "ORD003",
                    "customerId": "CUST001",
                    "items": [{"productId": "MOUSE001", "quantity": 1}],
                    "totalAmount": bad_amount,
                }
                self.assertEqual(validate_order(order, None)["status"], "REJECTED")
                self.assertEqual(
                    process_payment(
                        {"orderId": "ORD003", "totalAmount": bad_amount}, None
                    )["status"],
                    "PAYMENT_REJECTED",
                )

    def test_invalid_items_rejected_without_crashing(self):
        bad_item_lists = [
            [],
            "LAPTOP001",
            None,
            ["LAPTOP001"],
            [None],
            [{"productId": "", "quantity": 1}],
            [{"productId": "   ", "quantity": 1}],
            [{"productId": ["LAPTOP001"], "quantity": 1}],
            [{"productId": "UNKNOWN999", "quantity": 1}],
            [{"productId": "LAPTOP001", "quantity": True}],
            [{"productId": "LAPTOP001", "quantity": 0}],
            [{"productId": "LAPTOP001", "quantity": -2}],
            [{"productId": "LAPTOP001", "quantity": 1.5}],
        ]
        for items in bad_item_lists:
            with self.subTest(items=items):
                order = {
                    "orderId": "ORD004",
                    "customerId": "CUST001",
                    "items": items,
                }
                self.assertEqual(validate_order(order, None)["status"], "REJECTED")
                self.assertEqual(
                    check_inventory({"items": items}, None)["status"],
                    "REJECTED"
                    if items != [{"productId": "UNKNOWN999", "quantity": 1}]
                    else "OUT_OF_STOCK",
                )

    def test_malformed_top_level_events_handled_safely(self):
        for bad_event in [None, [], "string", 42]:
            with self.subTest(bad_event=bad_event):
                self.assertEqual(validate_order(bad_event, None)["status"], "REJECTED")
                self.assertEqual(check_inventory(bad_event, None)["status"], "REJECTED")
                self.assertEqual(
                    process_payment(bad_event, None)["status"], "PAYMENT_REJECTED"
                )

    def test_insufficient_inventory(self):
        order = {"items": [{"productId": "LAPTOP001", "quantity": 100}]}
        result = check_inventory(order, None)
        self.assertEqual(result["status"], "OUT_OF_STOCK")
        self.assertEqual(result["unavailableItems"], ["LAPTOP001"])

    def test_duplicate_product_ids_aggregated_in_inventory_check(self):
        over_stock_order = {
            "items": [
                {"productId": "LAPTOP001", "quantity": 6},
                {"productId": "LAPTOP001", "quantity": 6},
            ]
        }
        result = check_inventory(over_stock_order, None)
        self.assertEqual(result["status"], "OUT_OF_STOCK")
        self.assertEqual(result["unavailableItems"], ["LAPTOP001"])
        self.assertEqual(result["checkedItems"][0]["requestedQuantity"], 12)

        within_stock_order = {
            "items": [
                {"productId": "MOUSE001", "quantity": 10},
                {"productId": "MOUSE001", "quantity": 15},
            ]
        }
        ok_result = check_inventory(within_stock_order, None)
        self.assertEqual(ok_result["status"], "AVAILABLE")
        self.assertEqual(ok_result["checkedItems"][0]["requestedQuantity"], 25)

    def test_payment_limit_boundaries(self):
        at_limit = process_payment({"orderId": "ORD005", "totalAmount": 100000}, None)
        self.assertEqual(at_limit["status"], "PAYMENT_SUCCESS")

        over_limit = process_payment({"orderId": "ORD006", "totalAmount": 100000.01}, None)
        self.assertEqual(over_limit["status"], "PAYMENT_REJECTED")

        invalid_id = process_payment({"orderId": "   ", "totalAmount": 500}, None)
        self.assertEqual(invalid_id["status"], "PAYMENT_REJECTED")

    def test_catalog_and_schema_consistency(self):
        catalog_doc = json.loads(
            (DOCS_SCHEMAS_DIR / "catalog.json").read_text(encoding="utf-8")
        )
        order_schema = json.loads(
            (DOCS_SCHEMAS_DIR / "order.schema.json").read_text(encoding="utf-8")
        )

        self.assertEqual(catalog_doc["currency"], catalog_mod.CURRENCY)
        self.assertEqual(
            catalog_doc["paymentTransactionLimit"],
            catalog_mod.PAYMENT_TRANSACTION_LIMIT,
        )

        doc_products = {p["productId"]: p for p in catalog_doc["products"]}
        self.assertEqual(doc_products, catalog_mod.PRODUCT_CATALOG)

        schema_skus = set(
            order_schema["properties"]["items"]["items"]["properties"]["productId"][
                "enum"
            ]
        )
        self.assertEqual(schema_skus, set(catalog_mod.PRODUCT_CATALOG.keys()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
