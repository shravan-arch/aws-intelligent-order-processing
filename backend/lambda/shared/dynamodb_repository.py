"""
Production AWS DynamoDB repository implementation for OrderFlow.

Uses DynamoDB tables configured via environment variables:
  - ORDERS_TABLE       (PK: orderId, SK: recordType)
  - INVENTORY_TABLE    (PK: productId, SK: warehouseId)
  - PAYMENTS_TABLE     (PK: transactionId, SK: orderId)
  - IDEMPOTENCY_TABLE  (PK: idempotencyKey, SK: scope)
  - APP_DATA_TABLE     (PK: pk, SK: sk — optional in legacy 4-table unit tests;
                        configured in template.yaml for customers, notifications,
                        activity log, users, sessions, and settings)

Requires `boto3` (available in AWS Lambda Python runtimes) and explicit AWS
configuration. Never falls back silently to local/in-memory storage.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import uuid

from shared.catalog import PRODUCT_CATALOG
from shared.repository import (
    CustomerNotFoundError,
    DuplicateUserError,
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidPaginationTokenError,
    NotificationNotFoundError,
    OrderFlowRepository,
    OrderNotFoundError,
    ProductNotFoundError,
    RepositoryConfigurationError,
    RepositoryError,
    TransientStorageError,
    compute_request_hash,
    decode_pagination_token,
    encode_pagination_token,
    utc_now_iso,
)


DEFAULT_WAREHOUSE_ID = "DEFAULT"
DEFAULT_OWNER_ID = "workspace-default"

DEFAULT_USER_SETTINGS = {
    "density": "comfortable",
    "defaultOrderLimit": 20,
    "autoPollWorkflows": True,
    "notifyOnOrderCompleted": True,
    "notifyOnOrderFailed": True,
    "notifyOnLowStock": True,
}

TRANSIENT_DYNAMO_ERROR_CODES = {
    "ProvisionedThroughputExceededException",
    "RequestLimitExceeded",
    "ThrottlingException",
    "InternalServerError",
    "ServiceUnavailable",
    "TransactionConflictException",
}

TRANSIENT_CANCELLATION_CODES = {
    "TransactionConflict",
    "ProvisionedThroughputExceeded",
    "ThrottlingError",
}

CONFIG_DYNAMO_ERROR_CODES = {
    "ResourceNotFoundException",
    "AccessDeniedException",
    "UnrecognizedClientException",
}


def _get_client_error_class():
    """Return botocore ClientError when available, or an unreachable sentinel class."""
    try:
        from botocore.exceptions import ClientError  # pylint: disable=import-outside-toplevel

        return ClientError
    except ImportError:
        class _MissingBotocoreClientError(Exception):
            pass

        return _MissingBotocoreClientError


def _to_dynamo(value):
    """Convert Python int/float values inside dicts/lists to Decimal for DynamoDB."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, int):
        return value
    if isinstance(value, list):
        return [_to_dynamo(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items()}
    return value


def _from_dynamo(value):
    """Convert Decimal values from DynamoDB back to int/float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    return value


def _sanitize_user(user):
    if not user:
        return None
    return {
        "userId": user["userId"],
        "name": user["name"],
        "email": user["email"],
        "jobTitle": user.get("jobTitle", ""),
        "company": user.get("company", ""),
        "phone": user.get("phone", ""),
        "authProvider": user.get("authProvider", "local"),
        "createdAt": user["createdAt"],
        "updatedAt": user["updatedAt"],
    }


class DynamoDBOrderRepository(OrderFlowRepository):
    """DynamoDB-backed OrderFlow repository using conditional writes & transactions."""

    backend_name = "dynamodb"

    def __init__(
        self,
        orders_table=None,
        inventory_table=None,
        payments_table=None,
        idempotency_table=None,
        app_data_table=None,
        region_name=None,
        dynamodb_resource=None,
    ):
        self.orders_table_name = orders_table or os.environ.get("ORDERS_TABLE")
        self.inventory_table_name = inventory_table or os.environ.get("INVENTORY_TABLE")
        self.payments_table_name = payments_table or os.environ.get("PAYMENTS_TABLE")
        self.idempotency_table_name = idempotency_table or os.environ.get("IDEMPOTENCY_TABLE")
        self.app_data_table_name = app_data_table or os.environ.get("APP_DATA_TABLE")

        missing = [
            name
            for name, val in [
                ("ORDERS_TABLE", self.orders_table_name),
                ("INVENTORY_TABLE", self.inventory_table_name),
                ("PAYMENTS_TABLE", self.payments_table_name),
                ("IDEMPOTENCY_TABLE", self.idempotency_table_name),
            ]
            if not val
        ]
        if missing:
            raise RepositoryConfigurationError(
                f"Missing required DynamoDB table configuration: {', '.join(missing)}"
            )

        if dynamodb_resource is not None:
            self._resource = dynamodb_resource
        else:
            try:
                import boto3  # pylint: disable=import-outside-toplevel
            except ImportError as exc:
                raise RepositoryConfigurationError(
                    "boto3 is required when ORDERFLOW_STORAGE_BACKEND='dynamodb'"
                ) from exc

            kwargs = {}
            resolved_region = region_name or os.environ.get("AWS_REGION")
            if resolved_region:
                kwargs["region_name"] = resolved_region
            self._resource = boto3.resource("dynamodb", **kwargs)

        self._client = self._resource.meta.client
        self._orders_table = self._resource.Table(self.orders_table_name)
        self._inventory_table = self._resource.Table(self.inventory_table_name)
        self._payments_table = self._resource.Table(self.payments_table_name)
        self._idempotency_table = self._resource.Table(self.idempotency_table_name)
        self._app_data_table = (
            self._resource.Table(self.app_data_table_name)
            if self.app_data_table_name
            else None
        )

    def _require_app_data_table(self):
        if self._app_data_table is None:
            raise RepositoryConfigurationError(
                "Missing required APP_DATA_TABLE configuration for DynamoDB operational storage"
            )
        return self._app_data_table

    def _error_code(self, exc):
        return getattr(exc, "response", {}).get("Error", {}).get("Code")

    def _cancellation_codes(self, exc):
        reasons = getattr(exc, "response", {}).get("CancellationReasons", [])
        return [reason.get("Code", "None") for reason in reasons]

    def _map_client_error(self, exc):
        """Map a botocore ClientError to a domain RepositoryError subclass."""
        code = self._error_code(exc)
        if code in TRANSIENT_DYNAMO_ERROR_CODES:
            return TransientStorageError(f"Transient DynamoDB error: {code}")
        if code in CONFIG_DYNAMO_ERROR_CODES:
            return RepositoryConfigurationError(f"DynamoDB configuration/access error: {code}")
        return RepositoryError(f"DynamoDB error: {code or str(exc)}")

    def _raise_if_transient_cancellation(self, exc):
        codes = self._cancellation_codes(exc)
        if "ConditionalCheckFailed" in codes:
            return codes
        transient = [c for c in codes if c in TRANSIENT_CANCELLATION_CODES]
        if transient:
            raise TransientStorageError(
                f"Transient DynamoDB transaction cancellation: {', '.join(transient)}"
            ) from exc
        if codes:
            raise RepositoryError(
                f"DynamoDB transaction canceled: {', '.join(codes)}"
            ) from exc
        return codes

    def _consistent_get_item(self, table, key):
        ClientError = _get_client_error_class()
        try:
            resp = table.get_item(Key=key, ConsistentRead=True)
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        item = resp.get("Item")
        return _from_dynamo(item) if item else None

    def create_order_idempotent(self, order_record, request_hash):
        ClientError = _get_client_error_class()

        order_id = order_record["orderId"]
        now = utc_now_iso()
        stored_order = {
            **order_record,
            "ownerId": order_record.get("ownerId") or DEFAULT_OWNER_ID,
            "recordType": "METADATA",
            "createdAt": order_record.get("createdAt") or now,
            "updatedAt": now,
            "requestHash": request_hash,
            "history": [
                {
                    "status": order_record["status"],
                    "timestamp": now,
                    "message": "Order created",
                }
            ],
        }
        idem_item = {
            "idempotencyKey": f"ORDER#{order_id}",
            "scope": "ORDER_CREATE",
            "orderId": order_id,
            "requestHash": request_hash,
            "createdAt": now,
        }

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.idempotency_table_name,
                            "Item": _to_dynamo(idem_item),
                            "ConditionExpression": "attribute_not_exists(idempotencyKey)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.orders_table_name,
                            "Item": _to_dynamo(stored_order),
                            "ConditionExpression": "attribute_not_exists(orderId)",
                        }
                    },
                ]
            )
            return {"outcome": "CREATED", "order": stored_order}
        except ClientError as exc:
            code = self._error_code(exc)
            if code == "TransactionCanceledException":
                self._raise_if_transient_cancellation(exc)
            elif code != "ConditionalCheckFailedException":
                raise self._map_client_error(exc) from exc

        existing = self.get_order(order_id)
        if existing is None:
            raise TransientStorageError(
                f"Idempotency collision for order {order_id} without readable order record"
            )
        if existing.get("requestHash") != request_hash:
            return {"outcome": "IDEMPOTENCY_CONFLICT", "order": existing}
        return {"outcome": "DUPLICATE_ORDER", "order": existing}

    def get_order(self, order_id, owner_id=None):
        order = self._consistent_get_item(
            self._orders_table,
            {"orderId": order_id, "recordType": "METADATA"},
        )
        if order is None:
            return None
        if owner_id is not None and order.get("ownerId", DEFAULT_OWNER_ID) != owner_id:
            return None
        return order

    def list_orders(self, status=None, limit=50, owner_id=None):
        return self.list_orders_page(status=status, limit=limit, owner_id=owner_id)["orders"]

    def list_orders_page(self, status=None, limit=50, next_token=None, owner_id=None):
        ClientError = _get_client_error_class()
        exclusive_start_key = None
        if next_token is not None:
            cursor = decode_pagination_token(next_token)
            if "ExclusiveStartKey" not in cursor or not isinstance(cursor["ExclusiveStartKey"], dict):
                raise InvalidPaginationTokenError("Malformed DynamoDB pagination cursor")
            exclusive_start_key = cursor["ExclusiveStartKey"]

        try:
            collected = []
            last_evaluated_key = exclusive_start_key

            if status is not None:
                while len(collected) < limit:
                    kwargs = {
                        "IndexName": "StatusOrdersIndex",
                        "KeyConditionExpression": "#st = :status",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {":status": status},
                        "ScanIndexForward": False,
                        "Limit": limit - len(collected),
                    }
                    if owner_id is not None:
                        kwargs["FilterExpression"] = "ownerId = :owner"
                        kwargs["ExpressionAttributeValues"][":owner"] = owner_id
                    if last_evaluated_key:
                        kwargs["ExclusiveStartKey"] = last_evaluated_key
                    resp = self._orders_table.query(**kwargs)
                    collected.extend(_from_dynamo(item) for item in resp.get("Items", []))
                    last_evaluated_key = resp.get("LastEvaluatedKey")
                    if not last_evaluated_key:
                        break
            else:
                while len(collected) < limit:
                    filter_expr = "recordType = :rt"
                    expr_values = {":rt": "METADATA"}
                    if owner_id is not None:
                        filter_expr += " AND ownerId = :owner"
                        expr_values[":owner"] = owner_id
                    kwargs = {
                        "FilterExpression": filter_expr,
                        "ExpressionAttributeValues": expr_values,
                        "Limit": limit - len(collected),
                    }
                    if last_evaluated_key:
                        kwargs["ExclusiveStartKey"] = last_evaluated_key
                    resp = self._orders_table.scan(**kwargs)
                    collected.extend(_from_dynamo(item) for item in resp.get("Items", []))
                    last_evaluated_key = resp.get("LastEvaluatedKey")
                    if not last_evaluated_key:
                        break
                collected.sort(
                    key=lambda o: (o.get("createdAt", ""), o.get("orderId", "")),
                    reverse=True,
                )
        except ClientError as exc:
            raise self._map_client_error(exc) from exc

        encoded_next = (
            encode_pagination_token({"ExclusiveStartKey": _from_dynamo(last_evaluated_key)})
            if last_evaluated_key
            else None
        )
        return {"orders": collected[:limit], "nextToken": encoded_next}

    def save_execution_metadata(self, order_id, execution_arn):
        ClientError = _get_client_error_class()
        now = utc_now_iso()
        record = {
            "idempotencyKey": f"EXEC#{order_id}",
            "scope": "EXECUTION",
            "orderId": order_id,
            "executionArn": execution_arn,
            "updatedAt": now,
        }
        try:
            self._idempotency_table.put_item(Item=_to_dynamo(record))
            return {"orderId": order_id, "executionArn": execution_arn, "updatedAt": now}
        except ClientError as exc:
            raise self._map_client_error(exc) from exc

    def get_execution_metadata(self, order_id):
        item = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"EXEC#{order_id}", "scope": "EXECUTION"},
        )
        if not item:
            return None
        return {
            "orderId": item.get("orderId", order_id),
            "executionArn": item.get("executionArn"),
            "updatedAt": item.get("updatedAt"),
        }

    def update_order_status(self, order_id, status, details=None):
        ClientError = _get_client_error_class()

        now = utc_now_iso()
        history_entry = {"status": status, "timestamp": now}
        if details is not None:
            history_entry["details"] = details

        expr = (
            "SET #st = :status, updatedAt = :now, "
            "history = list_append(if_not_exists(history, :empty), :entry)"
        )
        expr_values = {
            ":status": status,
            ":now": now,
            ":empty": [],
            ":entry": [_to_dynamo(history_entry)],
        }
        expr_names = {"#st": "status"}
        if details is not None:
            expr += ", lastDetails = :details"
            expr_values[":details"] = _to_dynamo(details)

        try:
            resp = self._orders_table.update_item(
                Key={"orderId": order_id, "recordType": "METADATA"},
                UpdateExpression=expr,
                ConditionExpression="attribute_exists(orderId)",
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
            return _from_dynamo(resp["Attributes"])
        except ClientError as exc:
            if self._error_code(exc) == "ConditionalCheckFailedException":
                raise OrderNotFoundError(f"Order not found: {order_id}") from exc
            raise self._map_client_error(exc) from exc

    def ensure_catalog_inventory(self, product_ids=None):
        """
        Idempotently initialize missing catalog SKUs in InventoryTable.

        Uses attribute_not_exists(productId) so existing stock levels (including 0)
        are never overwritten or reset.
        """
        ClientError = _get_client_error_class()
        targets = (
            [pid for pid in product_ids if pid in PRODUCT_CATALOG]
            if product_ids is not None
            else list(PRODUCT_CATALOG.keys())
        )
        seeded = []
        skipped = []
        now = utc_now_iso()

        for product_id in targets:
            existing = self._consistent_get_item(
                self._inventory_table,
                {"productId": product_id, "warehouseId": DEFAULT_WAREHOUSE_ID},
            )
            if existing is not None:
                skipped.append(product_id)
                continue

            details = PRODUCT_CATALOG[product_id]
            item = {
                "productId": product_id,
                "warehouseId": DEFAULT_WAREHOUSE_ID,
                "availableStock": details["initialStock"],
                "reservedStock": 0,
                "createdAt": now,
                "updatedAt": now,
            }
            try:
                self._inventory_table.put_item(
                    Item=_to_dynamo(item),
                    ConditionExpression="attribute_not_exists(productId)",
                )
                seeded.append(product_id)
            except ClientError as exc:
                if self._error_code(exc) == "ConditionalCheckFailedException":
                    skipped.append(product_id)
                    continue
                raise self._map_client_error(exc) from exc

        return {"seeded": seeded, "skipped": skipped}

    def get_inventory(self, product_ids=None):
        targets = list(product_ids) if product_ids is not None else list(PRODUCT_CATALOG.keys())
        result = {}
        for product_id in targets:
            item = self._consistent_get_item(
                self._inventory_table,
                {"productId": product_id, "warehouseId": DEFAULT_WAREHOUSE_ID},
            )
            if item:
                result[product_id] = {
                    "availableStock": item.get("availableStock", 0),
                    "reservedStock": item.get("reservedStock", 0),
                    "updatedAt": item.get("updatedAt"),
                }
            else:
                result[product_id] = {"availableStock": 0, "reservedStock": 0}
        return result

    def check_availability(self, aggregated_items):
        stock_map = self.get_inventory(aggregated_items.keys())
        checked_items = []
        unavailable_items = []
        for product_id, qty in aggregated_items.items():
            available = stock_map.get(product_id, {}).get("availableStock", 0)
            checked_items.append(
                {
                    "productId": product_id,
                    "requestedQuantity": qty,
                    "availableQuantity": available,
                }
            )
            if qty > available:
                unavailable_items.append(product_id)

        return {
            "available": len(unavailable_items) == 0,
            "unavailableItems": unavailable_items,
            "checkedItems": checked_items,
        }

    def _put_stock_movement(self, product_id, delta, prev_stock, new_stock, reason, actor_id, now):
        ClientError = _get_client_error_class()
        movement_id = f"MOV-{uuid.uuid4().hex[:10].upper()}"
        record = {
            "productId": product_id,
            "warehouseId": f"MOVEMENT#{now}#{movement_id}",
            "movementId": movement_id,
            "delta": delta,
            "previousStock": prev_stock,
            "newStock": new_stock,
            "reason": reason,
            "actorId": actor_id,
            "createdAt": now,
        }
        try:
            self._inventory_table.put_item(Item=_to_dynamo(record))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return {
            "movementId": movement_id,
            "productId": product_id,
            "delta": delta,
            "previousStock": prev_stock,
            "newStock": new_stock,
            "reason": reason,
            "actorId": actor_id,
            "createdAt": now,
        }

    def reserve_inventory(self, order_id, aggregated_items):
        ClientError = _get_client_error_class()

        now = utc_now_iso()
        request_hash = compute_request_hash(aggregated_items)
        reservation_record = {
            "idempotencyKey": f"INV_RESERVE#{order_id}",
            "scope": "INVENTORY",
            "orderId": order_id,
            "reservationStatus": "RESERVED",
            "items": aggregated_items,
            "requestHash": request_hash,
            "createdAt": now,
            "updatedAt": now,
        }

        transact_items = [
            {
                "Put": {
                    "TableName": self.idempotency_table_name,
                    "Item": _to_dynamo(reservation_record),
                    "ConditionExpression": "attribute_not_exists(idempotencyKey)",
                }
            }
        ]

        for product_id, qty in aggregated_items.items():
            transact_items.append(
                {
                    "Update": {
                        "TableName": self.inventory_table_name,
                        "Key": {
                            "productId": product_id,
                            "warehouseId": DEFAULT_WAREHOUSE_ID,
                        },
                        "UpdateExpression": (
                            "SET availableStock = availableStock - :qty, "
                            "reservedStock = if_not_exists(reservedStock, :zero) + :qty, "
                            "updatedAt = :now"
                        ),
                        "ConditionExpression": (
                            "attribute_exists(productId) AND availableStock >= :qty"
                        ),
                        "ExpressionAttributeValues": {
                            ":qty": qty,
                            ":zero": 0,
                            ":now": now,
                        },
                    }
                }
            )

        try:
            self._client.transact_write_items(TransactItems=transact_items)
            stock_map = self.get_inventory(aggregated_items.keys())
            checked_items = [
                {
                    "productId": pid,
                    "requestedQuantity": qty,
                    "availableQuantity": stock_map.get(pid, {}).get("availableStock", 0) + qty,
                }
                for pid, qty in aggregated_items.items()
            ]
            return {"outcome": "RESERVED", "checkedItems": checked_items}
        except ClientError as exc:
            if self._error_code(exc) != "TransactionCanceledException":
                raise self._map_client_error(exc) from exc
            codes = self._raise_if_transient_cancellation(exc)

        existing_res = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"INV_RESERVE#{order_id}", "scope": "INVENTORY"},
        )
        if existing_res:
            if existing_res.get("reservationStatus") == "RELEASED":
                raise IdempotencyConflictError(
                    f"Inventory reservation for order {order_id} was already released"
                )
            if existing_res.get("requestHash") != request_hash:
                raise IdempotencyConflictError(
                    f"Inventory reservation conflict for order {order_id}"
                )
            stock_map = self.get_inventory(aggregated_items.keys())
            checked_items = [
                {
                    "productId": pid,
                    "requestedQuantity": qty,
                    "availableQuantity": stock_map.get(pid, {}).get("availableStock", 0) + qty,
                }
                for pid, qty in aggregated_items.items()
            ]
            return {"outcome": "ALREADY_RESERVED", "checkedItems": checked_items}

        item_keys = list(aggregated_items.keys())
        failed_skus = [
            item_keys[idx - 1]
            for idx in range(1, min(len(codes), len(item_keys) + 1))
            if codes[idx] == "ConditionalCheckFailed"
        ]
        availability = self.check_availability(aggregated_items)
        unavailable = availability["unavailableItems"] or failed_skus or item_keys
        raise InsufficientStockError(unavailable, availability["checkedItems"])

    def release_inventory(self, order_id, reason="COMPENSATION"):
        ClientError = _get_client_error_class()

        existing_res = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"INV_RESERVE#{order_id}", "scope": "INVENTORY"},
        )
        if not existing_res:
            return {"outcome": "NO_RESERVATION", "releasedItems": []}

        if existing_res.get("reservationStatus") == "RELEASED":
            return {"outcome": "ALREADY_RELEASED", "releasedItems": []}

        now = utc_now_iso()
        items = existing_res.get("items", {})
        transact_items = [
            {
                "Update": {
                    "TableName": self.idempotency_table_name,
                    "Key": {
                        "idempotencyKey": f"INV_RESERVE#{order_id}",
                        "scope": "INVENTORY",
                    },
                    "UpdateExpression": (
                        "SET reservationStatus = :released, releaseReason = :reason, "
                        "releasedAt = :now, updatedAt = :now"
                    ),
                    "ConditionExpression": (
                        "attribute_exists(idempotencyKey) AND reservationStatus = :reserved"
                    ),
                    "ExpressionAttributeValues": {
                        ":released": "RELEASED",
                        ":reserved": "RESERVED",
                        ":reason": reason,
                        ":now": now,
                    },
                }
            }
        ]

        for product_id, qty in items.items():
            transact_items.append(
                {
                    "Update": {
                        "TableName": self.inventory_table_name,
                        "Key": {
                            "productId": product_id,
                            "warehouseId": DEFAULT_WAREHOUSE_ID,
                        },
                        "UpdateExpression": (
                            "SET availableStock = availableStock + :qty, "
                            "reservedStock = reservedStock - :qty, updatedAt = :now"
                        ),
                        "ConditionExpression": (
                            "attribute_exists(productId) AND reservedStock >= :qty"
                        ),
                        "ExpressionAttributeValues": {
                            ":qty": qty,
                            ":now": now,
                        },
                    }
                }
            )

        try:
            self._client.transact_write_items(TransactItems=transact_items)
            released = [
                {"productId": pid, "quantity": qty} for pid, qty in items.items()
            ]
            return {"outcome": "RELEASED", "releasedItems": released}
        except ClientError as exc:
            if self._error_code(exc) != "TransactionCanceledException":
                raise self._map_client_error(exc) from exc
            codes = self._raise_if_transient_cancellation(exc)

            if codes and codes[0] == "ConditionalCheckFailed":
                return {"outcome": "ALREADY_RELEASED", "releasedItems": []}

            raise RepositoryError(
                f"Inventory release failed for order {order_id}: {', '.join(codes)}"
            ) from exc

    def adjust_inventory_stock(self, product_id, delta, reason, actor_id, owner_id=DEFAULT_OWNER_ID):
        ClientError = _get_client_error_class()
        if product_id not in PRODUCT_CATALOG:
            raise ProductNotFoundError(f"Unknown product ID: {product_id}")

        self.ensure_catalog_inventory([product_id])

        now = utc_now_iso()
        min_required = abs(delta) if delta < 0 else 0
        try:
            if delta < 0:
                resp = self._inventory_table.update_item(
                    Key={"productId": product_id, "warehouseId": DEFAULT_WAREHOUSE_ID},
                    UpdateExpression="SET availableStock = availableStock + :delta, updatedAt = :now",
                    ConditionExpression="attribute_exists(productId) AND availableStock >= :min_req",
                    ExpressionAttributeValues={
                        ":delta": delta,
                        ":min_req": min_required,
                        ":now": now,
                    },
                    ReturnValues="ALL_OLD",
                )
            else:
                resp = self._inventory_table.update_item(
                    Key={"productId": product_id, "warehouseId": DEFAULT_WAREHOUSE_ID},
                    UpdateExpression="SET availableStock = availableStock + :delta, updatedAt = :now",
                    ConditionExpression="attribute_exists(productId)",
                    ExpressionAttributeValues={
                        ":delta": delta,
                        ":now": now,
                    },
                    ReturnValues="ALL_OLD",
                )
        except ClientError as exc:
            if self._error_code(exc) == "ConditionalCheckFailedException":
                current = self.get_inventory([product_id]).get(product_id, {})
                raise InsufficientStockError(
                    [product_id],
                    [
                        {
                            "productId": product_id,
                            "requestedQuantity": abs(delta),
                            "availableQuantity": current.get("availableStock", 0),
                        }
                    ],
                ) from exc
            raise self._map_client_error(exc) from exc

        old_attrs = _from_dynamo(resp.get("Attributes", {}))
        prev_stock = old_attrs.get("availableStock", 0)
        new_stock = prev_stock + delta
        movement = self._put_stock_movement(
            product_id, delta, prev_stock, new_stock, reason, actor_id, now
        )
        return {
            "productId": product_id,
            "availableStock": new_stock,
            "reservedStock": old_attrs.get("reservedStock", 0),
            "updatedAt": now,
            "movement": movement,
        }

    def list_stock_movements(self, product_id=None, limit=50):
        ClientError = _get_client_error_class()
        try:
            if product_id is not None:
                resp = self._inventory_table.query(
                    KeyConditionExpression="productId = :pid AND begins_with(warehouseId, :prefix)",
                    ExpressionAttributeValues={":pid": product_id, ":prefix": "MOVEMENT#"},
                    ScanIndexForward=False,
                    Limit=limit,
                )
                items = [_from_dynamo(i) for i in resp.get("Items", [])]
            else:
                resp = self._inventory_table.scan(
                    FilterExpression="begins_with(warehouseId, :prefix)",
                    ExpressionAttributeValues={":prefix": "MOVEMENT#"},
                    Limit=limit,
                )
                items = [_from_dynamo(i) for i in resp.get("Items", [])]
                items.sort(key=lambda m: m.get("createdAt", ""), reverse=True)
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return items[:limit]

    def process_payment_idempotent(self, order_id, amount, currency, request_hash, evaluator):
        ClientError = _get_client_error_class()

        existing_idem = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"PAYMENT#{order_id}", "scope": "PAYMENT"},
        )
        if existing_idem:
            if existing_idem.get("requestHash") != request_hash:
                raise IdempotencyConflictError(
                    f"Payment idempotency conflict for order {order_id}"
                )
            payload = json.loads(existing_idem["responsePayload"])
            return {**payload, "idempotentReplay": True}

        status, reason = evaluator(order_id, amount)
        now = utc_now_iso()
        transaction_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"

        payment_record = {
            "transactionId": transaction_id,
            "orderId": order_id,
            "amount": amount,
            "currency": currency,
            "status": status,
            "simulated": True,
            "idempotencyKey": f"PAYMENT#{order_id}",
            "createdAt": now,
        }
        if reason:
            payment_record["reason"] = reason

        response_payload = {
            "status": status,
            "orderId": order_id,
            "amount": amount,
            "currency": currency,
            "transactionId": transaction_id,
            "simulated": True,
            "createdAt": now,
        }
        if status == "PAYMENT_SUCCESS":
            response_payload["message"] = "Payment authorized successfully (simulated)"
        else:
            response_payload["reason"] = reason

        idem_record = {
            "idempotencyKey": f"PAYMENT#{order_id}",
            "scope": "PAYMENT",
            "orderId": order_id,
            "transactionId": transaction_id,
            "requestHash": request_hash,
            "responsePayload": json.dumps(response_payload),
            "createdAt": now,
        }

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.idempotency_table_name,
                            "Item": _to_dynamo(idem_record),
                            "ConditionExpression": "attribute_not_exists(idempotencyKey)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.payments_table_name,
                            "Item": _to_dynamo(payment_record),
                            "ConditionExpression": "attribute_not_exists(transactionId)",
                        }
                    },
                ]
            )
            return {**response_payload, "idempotentReplay": False}
        except ClientError as exc:
            if self._error_code(exc) != "TransactionCanceledException":
                raise self._map_client_error(exc) from exc
            codes = self._raise_if_transient_cancellation(exc)
            if not codes or codes[0] != "ConditionalCheckFailed":
                raise RepositoryError(
                    f"Payment transaction canceled for order {order_id}: {', '.join(codes)}"
                ) from exc

        retry_idem = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"PAYMENT#{order_id}", "scope": "PAYMENT"},
        )
        if not retry_idem:
            raise TransientStorageError(
                f"Payment idempotency collision for order {order_id} without readable record"
            )
        if retry_idem.get("requestHash") != request_hash:
            raise IdempotencyConflictError(
                f"Payment idempotency conflict for order {order_id}"
            )
        payload = json.loads(retry_idem["responsePayload"])
        return {**payload, "idempotentReplay": True}

    def get_payment_by_order(self, order_id):
        item = self._consistent_get_item(
            self._idempotency_table,
            {"idempotencyKey": f"PAYMENT#{order_id}", "scope": "PAYMENT"},
        )
        if not item:
            return None
        return json.loads(item["responsePayload"])

    def _query_app_prefix(self, pk, sk_prefix, limit=100, scan_forward=False):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        try:
            resp = table.query(
                KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
                ExpressionAttributeValues={":pk": pk, ":prefix": sk_prefix},
                ScanIndexForward=scan_forward,
                Limit=limit,
            )
            return [_from_dynamo(i) for i in resp.get("Items", [])]
        except ClientError as exc:
            raise self._map_client_error(exc) from exc

    def list_customers(self, owner_id=DEFAULT_OWNER_ID):
        rows = self._query_app_prefix(f"USER#{owner_id}", "CUSTOMER#", limit=500, scan_forward=True)
        orders = self.list_orders(limit=500, owner_id=owner_id)
        metrics = {}
        for order in orders:
            cid = order.get("customerId")
            if not cid:
                continue
            m = metrics.setdefault(
                cid,
                {"totalOrders": 0, "completedOrders": 0, "totalSpending": 0, "lastOrderAt": "", "inferredName": order.get("customerName") or ""},
            )
            m["totalOrders"] += 1
            if order.get("status") == "COMPLETED":
                m["completedOrders"] += 1
                m["totalSpending"] += order.get("totalAmount") or 0
            if (order.get("createdAt") or "") > m["lastOrderAt"]:
                m["lastOrderAt"] = order.get("createdAt") or ""
        stored = {r["customerId"]: r for r in rows}
        result = []
        for cid in sorted(set(stored.keys()) | set(metrics.keys())):
            base = stored.get(cid)
            stat = metrics.get(cid, {})
            if base:
                result.append({
                    **base,
                    "totalOrders": stat.get("totalOrders", 0),
                    "completedOrders": stat.get("completedOrders", 0),
                    "totalSpending": stat.get("totalSpending", 0),
                    "lastOrderAt": stat.get("lastOrderAt") or None,
                })
            else:
                result.append({
                    "customerId": cid,
                    "ownerId": owner_id,
                    "name": stat.get("inferredName") or cid,
                    "email": "",
                    "phone": "",
                    "company": "",
                    "notes": "",
                    "totalOrders": stat.get("totalOrders", 0),
                    "completedOrders": stat.get("completedOrders", 0),
                    "totalSpending": stat.get("totalSpending", 0),
                    "lastOrderAt": stat.get("lastOrderAt") or None,
                    "createdAt": stat.get("lastOrderAt") or utc_now_iso(),
                    "updatedAt": stat.get("lastOrderAt") or utc_now_iso(),
                })
        return result

    def get_customer(self, customer_id, owner_id=DEFAULT_OWNER_ID):
        customers = self.list_customers(owner_id=owner_id)
        match = next((c for c in customers if c["customerId"] == customer_id), None)
        if match is None:
            return None
        orders = [
            o
            for o in self.list_orders(limit=500, owner_id=owner_id)
            if o.get("customerId") == customer_id
        ]
        return {"customer": match, "orders": orders}

    def upsert_customer(self, customer_data, owner_id=DEFAULT_OWNER_ID, create_only=False):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        cid = customer_data["customerId"]
        existing = self._consistent_get_item(
            table, {"pk": f"USER#{owner_id}", "sk": f"CUSTOMER#{cid}"}
        )
        if existing is None and not create_only and customer_data.get("requireExisting"):
            orders = self.list_orders(limit=500, owner_id=owner_id)
            if not any(o.get("customerId") == cid for o in orders):
                raise CustomerNotFoundError(f"Customer not found: {cid}")

        now = utc_now_iso()
        record = {
            "pk": f"USER#{owner_id}",
            "sk": f"CUSTOMER#{cid}",
            "customerId": cid,
            "ownerId": owner_id,
            "name": customer_data.get("name", existing["name"] if existing else cid),
            "email": customer_data.get("email", existing["email"] if existing else ""),
            "phone": customer_data.get("phone", existing["phone"] if existing else ""),
            "company": customer_data.get("company", existing["company"] if existing else ""),
            "notes": customer_data.get("notes", existing["notes"] if existing else ""),
            "createdAt": existing["createdAt"] if existing else now,
            "updatedAt": now,
        }
        try:
            table.put_item(Item=_to_dynamo(record))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return record, existing is None

    def create_notification(
        self,
        owner_id,
        event_type,
        title,
        message,
        severity="info",
        related_type=None,
        related_id=None,
    ):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        now = utc_now_iso()
        notif_id = f"NTF-{uuid.uuid4().hex[:10].upper()}"
        resolved_owner = owner_id or DEFAULT_OWNER_ID
        record = {
            "pk": f"USER#{resolved_owner}",
            "sk": f"NOTIF#{now}#{notif_id}",
            "notificationId": notif_id,
            "ownerId": resolved_owner,
            "eventType": event_type,
            "title": title,
            "message": message,
            "severity": severity,
            "read": False,
            "relatedType": related_type,
            "relatedId": related_id,
            "createdAt": now,
        }
        try:
            table.put_item(Item=_to_dynamo(record))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return record

    def list_notifications(self, owner_id=DEFAULT_OWNER_ID, unread_only=False, limit=50):
        items = self._query_app_prefix(f"USER#{owner_id}", "NOTIF#", limit=200, scan_forward=False)
        unread_count = sum(1 for i in items if not i.get("read"))
        if unread_only:
            items = [i for i in items if not i.get("read")]
        return {"notifications": items[:limit], "unreadCount": unread_count}

    def mark_notification_read(self, notification_id, owner_id=DEFAULT_OWNER_ID):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        items = self._query_app_prefix(f"USER#{owner_id}", "NOTIF#", limit=200, scan_forward=False)
        match = next((i for i in items if i.get("notificationId") == notification_id), None)
        if not match:
            raise NotificationNotFoundError(f"Notification not found: {notification_id}")
        try:
            table.update_item(
                Key={"pk": match["pk"], "sk": match["sk"]},
                UpdateExpression="SET #rd = :true",
                ExpressionAttributeNames={"#rd": "read"},
                ExpressionAttributeValues={":true": True},
            )
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        match["read"] = True
        return match

    def mark_all_notifications_read(self, owner_id=DEFAULT_OWNER_ID):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        items = self._query_app_prefix(f"USER#{owner_id}", "NOTIF#", limit=200, scan_forward=False)
        updated = 0
        for item in items:
            if not item.get("read"):
                try:
                    table.update_item(
                        Key={"pk": item["pk"], "sk": item["sk"]},
                        UpdateExpression="SET #rd = :true",
                        ExpressionAttributeNames={"#rd": "read"},
                        ExpressionAttributeValues={":true": True},
                    )
                    updated += 1
                except ClientError as exc:
                    raise self._map_client_error(exc) from exc
        return updated

    def record_activity(
        self,
        owner_id,
        event_type,
        actor_id,
        actor_label,
        summary,
        related_type=None,
        related_id=None,
        details=None,
    ):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        now = utc_now_iso()
        event_id = f"ACT-{uuid.uuid4().hex[:10].upper()}"
        resolved_owner = owner_id or DEFAULT_OWNER_ID
        record = {
            "pk": f"USER#{resolved_owner}",
            "sk": f"ACTIVITY#{now}#{event_id}",
            "eventId": event_id,
            "ownerId": resolved_owner,
            "eventType": event_type,
            "actorId": actor_id,
            "actorLabel": actor_label,
            "summary": summary,
            "relatedType": related_type,
            "relatedId": related_id,
            "details": details,
            "createdAt": now,
        }
        try:
            table.put_item(Item=_to_dynamo(record))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return record

    def list_activity(self, owner_id=DEFAULT_OWNER_ID, event_type=None, limit=100):
        items = self._query_app_prefix(
            f"USER#{owner_id}", "ACTIVITY#", limit=200, scan_forward=False
        )
        if event_type:
            items = [i for i in items if i.get("eventType") == event_type]
        return items[:limit]

    def create_user(self, name, email, password_hash):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        norm_email = email.strip().lower()
        user_id = f"usr-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        user_record = {
            "pk": f"USER#{user_id}",
            "sk": "PROFILE",
            "userId": user_id,
            "name": name.strip(),
            "email": norm_email,
            "passwordHash": password_hash,
            "jobTitle": "",
            "company": "",
            "phone": "",
            "authProvider": "local",
            "createdAt": now,
            "updatedAt": now,
        }
        email_index = {
            "pk": f"EMAIL#{norm_email}",
            "sk": "USER",
            "userId": user_id,
            "email": norm_email,
        }
        settings_record = {
            "pk": f"USER#{user_id}",
            "sk": "SETTINGS",
            "settings": DEFAULT_USER_SETTINGS,
            "updatedAt": now,
        }
        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.app_data_table_name,
                            "Item": _to_dynamo(email_index),
                            "ConditionExpression": "attribute_not_exists(pk)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.app_data_table_name,
                            "Item": _to_dynamo(user_record),
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.app_data_table_name,
                            "Item": _to_dynamo(settings_record),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if self._error_code(exc) == "TransactionCanceledException":
                codes = self._cancellation_codes(exc)
                if codes and codes[0] == "ConditionalCheckFailed":
                    raise DuplicateUserError(
                        f"An account with email {norm_email} already exists"
                    ) from exc
            raise self._map_client_error(exc) from exc
        return _sanitize_user(user_record)

    def get_user_by_email(self, email):
        table = self._require_app_data_table()
        norm_email = email.strip().lower()
        idx = self._consistent_get_item(table, {"pk": f"EMAIL#{norm_email}", "sk": "USER"})
        if not idx:
            return None
        return self._consistent_get_item(table, {"pk": f"USER#{idx['userId']}", "sk": "PROFILE"})

    def get_user_by_id(self, user_id):
        table = self._require_app_data_table()
        user = self._consistent_get_item(table, {"pk": f"USER#{user_id}", "sk": "PROFILE"})
        return _sanitize_user(user)

    def update_user_profile(self, user_id, updates):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        now = utc_now_iso()
        existing = self._consistent_get_item(table, {"pk": f"USER#{user_id}", "sk": "PROFILE"})
        if not existing:
            return None
        for field in ("name", "jobTitle", "company", "phone"):
            if field in updates and updates[field] is not None:
                existing[field] = str(updates[field]).strip()
        existing["updatedAt"] = now
        try:
            table.put_item(Item=_to_dynamo(existing))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return _sanitize_user(existing)

    def update_user_password(self, user_id, new_password_hash):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        try:
            table.update_item(
                Key={"pk": f"USER#{user_id}", "sk": "PROFILE"},
                UpdateExpression="SET passwordHash = :pw, updatedAt = :now",
                ConditionExpression="attribute_exists(pk)",
                ExpressionAttributeValues={":pw": new_password_hash, ":now": utc_now_iso()},
            )
            return True
        except ClientError as exc:
            if self._error_code(exc) == "ConditionalCheckFailedException":
                return False
            raise self._map_client_error(exc) from exc

    def create_session(self, user_id, token, ttl_seconds=86400):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        now_dt = datetime.now(timezone.utc)
        expires_at = (now_dt + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z")
        record = {
            "pk": f"SESSION#{token}",
            "sk": "SESSION",
            "token": token,
            "userId": user_id,
            "createdAt": now_dt.isoformat().replace("+00:00", "Z"),
            "expiresAt": expires_at,
        }
        try:
            table.put_item(Item=_to_dynamo(record))
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return record

    def get_session_by_token(self, token):
        table = self._require_app_data_table()
        session = self._consistent_get_item(table, {"pk": f"SESSION#{token}", "sk": "SESSION"})
        if not session or session.get("expiresAt", "") <= utc_now_iso():
            return None
        return session

    def delete_session(self, token):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        try:
            table.delete_item(Key={"pk": f"SESSION#{token}", "sk": "SESSION"})
        except ClientError as exc:
            raise self._map_client_error(exc) from exc

    def get_user_settings(self, user_id):
        table = self._require_app_data_table()
        item = self._consistent_get_item(table, {"pk": f"USER#{user_id}", "sk": "SETTINGS"})
        if not item:
            return dict(DEFAULT_USER_SETTINGS)
        return {**DEFAULT_USER_SETTINGS, **item.get("settings", {})}

    def update_user_settings(self, user_id, settings_updates):
        ClientError = _get_client_error_class()
        table = self._require_app_data_table()
        current = self.get_user_settings(user_id)
        for key, value in settings_updates.items():
            if key in DEFAULT_USER_SETTINGS:
                current[key] = value
        try:
            table.put_item(
                Item=_to_dynamo(
                    {
                        "pk": f"USER#{user_id}",
                        "sk": "SETTINGS",
                        "settings": current,
                        "updatedAt": utc_now_iso(),
                    }
                )
            )
        except ClientError as exc:
            raise self._map_client_error(exc) from exc
        return current
