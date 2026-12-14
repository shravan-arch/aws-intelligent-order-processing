
import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"


def load_lambda(name):
    path = LAMBDA_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.lambda_handler


validate_order = load_lambda("validate_order")
check_inventory = load_lambda("check_inventory")
process_payment = load_lambda("process_payment")


class OrderProcessingTests(unittest.TestCase):

    def setUp(self):
        self.order = {
            "orderId": "ORD001",
            "customerId": "CUST001",
            "items": [
                {"productId": "LAPTOP001", "quantity": 2},
                {"productId": "MOUSE001", "quantity": 3}
            ],
            "totalAmount": 2500
        }

    def test_successful_order(self):
        validation = validate_order(self.order, None)
        self.assertEqual(validation["status"], "VALIDATED")

        inventory = check_inventory(validation, None)
        self.assertEqual(inventory["status"], "AVAILABLE")

        payment = process_payment(validation, None)
        self.assertEqual(payment["status"], "PAYMENT_SUCCESS")

    def test_invalid_order(self):
        invalid_order = {"orderId": "ORD002"}

        result = validate_order(invalid_order, None)

        self.assertEqual(result["status"], "REJECTED")

    def test_insufficient_inventory(self):
        order = {
            "items": [
                {"productId": "LAPTOP001", "quantity": 100}
            ]
        }

        result = check_inventory(order, None)

        self.assertEqual(result["status"], "OUT_OF_STOCK")

    def test_payment_rejection(self):
        order = {
            "orderId": "ORD003",
            "totalAmount": 150000
        }

        result = process_payment(order, None)

        self.assertEqual(result["status"], "PAYMENT_REJECTED")


if __name__ == "__main__":
    unittest.main(verbosity=2)

