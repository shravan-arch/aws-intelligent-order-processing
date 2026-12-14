"""
Idempotent DynamoDB InventoryTable seed script for OrderFlow AWS deployments.

Seeds default catalog inventory rows from backend/lambda/shared/catalog.py
only when each productId/warehouseId='DEFAULT' row does not already exist.
Never overwrites existing stock levels.

Usage:
    python scripts/seed_dynamodb_inventory.py --inventory-table <TableName> [--region us-east-1]
"""

import argparse
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
LAMBDA_DIR = ROOT / "backend" / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

from shared.catalog import PRODUCT_CATALOG  # noqa: E402
from shared.dynamodb_repository import (  # noqa: E402
    DEFAULT_WAREHOUSE_ID,
    DynamoDBOrderRepository,
    _get_client_error_class,
    _to_dynamo,
)
from shared.repository import utc_now_iso  # noqa: E402


def seed_inventory_table(inventory_table_name, region_name=None, dynamodb_resource=None):
    """
    Idempotently seed catalog inventory items into DynamoDB InventoryTable.

    Operates standalone using boto3 directly on the InventoryTable so it can
    be run before any orders exist without requiring all five table names.
    """
    if dynamodb_resource is None:
        import boto3  # pylint: disable=import-outside-toplevel

        kwargs = {}
        if region_name:
            kwargs["region_name"] = region_name
        dynamodb_resource = boto3.resource("dynamodb", **kwargs)

    ClientError = _get_client_error_class()

    table = dynamodb_resource.Table(inventory_table_name)
    now = utc_now_iso()
    seeded = []
    skipped = []

    for product_id, details in PRODUCT_CATALOG.items():
        item = {
            "productId": product_id,
            "warehouseId": DEFAULT_WAREHOUSE_ID,
            "availableStock": details["initialStock"],
            "reservedStock": 0,
            "createdAt": now,
            "updatedAt": now,
        }
        try:
            table.put_item(
                Item=_to_dynamo(item),
                ConditionExpression="attribute_not_exists(productId)",
            )
            seeded.append(product_id)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                skipped.append(product_id)
            else:
                raise

    return {
        "inventoryTable": inventory_table_name,
        "seeded": seeded,
        "skipped": skipped,
        "repositoryVersion": DynamoDBOrderRepository.backend_name,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Idempotently seed OrderFlow DynamoDB InventoryTable."
    )
    parser.add_argument(
        "--inventory-table",
        default=os.environ.get("INVENTORY_TABLE"),
        required=not bool(os.environ.get("INVENTORY_TABLE")),
        help="Target DynamoDB InventoryTable name (or set INVENTORY_TABLE env var).",
    )
    parser.add_argument(
        "--region",
        default=os.environ.get("AWS_REGION"),
        help="Optional AWS region override.",
    )
    args = parser.parse_args()
    result = seed_inventory_table(args.inventory_table, region_name=args.region)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
