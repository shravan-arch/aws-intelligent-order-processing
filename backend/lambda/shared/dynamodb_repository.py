"""
Production AWS DynamoDB repository implementation for OrderFlow.

Uses four DynamoDB tables configured via environment variables:
  - ORDERS_TABLE       (PK: orderId, SK: recordType)
  - INVENTORY_TABLE    (PK: productId, SK: warehouseId)
  - PAYMENTS_TABLE     (PK: transactionId, SK: orderId)
  - IDEMPOTENCY_TABLE  (PK: idempotencyKey, SK: scope)

Requires `boto3` (available in AWS Lambda Python runtimes) and explicit AWS
configuration. Never falls back silently to local/in-memory storage.
"""

from decimal import Decimal
import json
import os
import uuid

from shared.catalog import PRODUCT_CATALOG
from shared.repository import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidPaginationTokenError,
    OrderFlowRepository,
    OrderNotFoundError,
    RepositoryConfigurationError,
    RepositoryError,
    TransientStorageError,
    compute_request_hash,
    decode_pagination_token,
    encode_pagination_token,
    utc_now_iso,
)


DEFAULT_WAREHOUSE_ID = "DEFAULT"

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


class DynamoDBOrderRepository(OrderFlowRepository):
    """DynamoDB-backed OrderFlow repository using conditional writes & transactions."""

    backend_name = "dynamodb"

    def __init__(
        self,
        orders_table=None,
        inventory_table=None,
        payments_table=None,
        idempotency_table=None,
        region_name=None,
        dynamodb_resource=None,
    ):
        self.orders_table_name = orders_table or os.environ.get("ORDERS_TABLE")
        self.inventory_table_name = inventory_table or os.environ.get("INVENTORY_TABLE")
        self.payments_table_name = payments_table or os.environ.get("PAYMENTS_TABLE")
        self.idempotency_table_name = idempotency_table or os.environ.get("IDEMPOTENCY_TABLE")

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
        """
        Inspect TransactionCanceledException CancellationReasons.

        Raises TransientStorageError when cancellation resulted from transient
        transaction conflict/throttling rather than ConditionalCheckFailed.
        """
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

    def get_order(self, order_id):
        return self._consistent_get_item(
            self._orders_table,
            {"orderId": order_id, "recordType": "METADATA"},
        )

    def list_orders(self, status=None, limit=50):
        return self.list_orders_page(status=status, limit=limit)["orders"]

    def list_orders_page(self, status=None, limit=50, next_token=None):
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
                kwargs = {
                    "IndexName": "StatusOrdersIndex",
                    "KeyConditionExpression": "#st = :status",
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": {":status": status},
                    "ScanIndexForward": False,
                    "Limit": limit,
                }
                if last_evaluated_key:
                    kwargs["ExclusiveStartKey"] = last_evaluated_key
                resp = self._orders_table.query(**kwargs)
                collected.extend(_from_dynamo(item) for item in resp.get("Items", []))
                last_evaluated_key = resp.get("LastEvaluatedKey")
            else:
                while len(collected) < limit:
                    kwargs = {
                        "FilterExpression": "recordType = :rt",
                        "ExpressionAttributeValues": {":rt": "METADATA"},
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

        # Inspect reservation record when idempotency condition failed (index 0)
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

        # Otherwise inventory stock condition(s) failed (indices 1..N)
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

            # Index 0 is the reservation idempotency transition RESERVED -> RELEASED
            if codes and codes[0] == "ConditionalCheckFailed":
                return {"outcome": "ALREADY_RELEASED", "releasedItems": []}

            raise RepositoryError(
                f"Inventory release failed for order {order_id}: {', '.join(codes)}"
            ) from exc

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
