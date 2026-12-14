"""
Explicit local persistence adapters for development and automated testing.

These adapters DO NOT silently pretend to be DynamoDB. They implement the same
OrderFlowRepository contract using:
  1. InMemoryOrderRepository: thread-safe in-memory state for deterministic unit
     and concurrency testing.
  2. SQLiteOrderRepository: standard-library SQLite persistence with immediate
     transactions for durable local cross-invocation testing without AWS.
"""

from contextlib import closing
import copy
import json
import sqlite3
import threading
import uuid

from shared.catalog import PRODUCT_CATALOG
from shared.repository import (
    IdempotencyConflictError,
    InsufficientStockError,
    OrderFlowRepository,
    OrderNotFoundError,
    compute_request_hash,
    utc_now_iso,
)


def _seed_catalog_stock():
    return {
        product_id: {
            "availableStock": details["initialStock"],
            "reservedStock": 0,
        }
        for product_id, details in PRODUCT_CATALOG.items()
    }


class InMemoryOrderRepository(OrderFlowRepository):
    """Thread-safe in-memory adapter for local unit and concurrency tests."""

    backend_name = "in_memory"

    def __init__(self, initial_stock=None):
        self._lock = threading.RLock()
        self._orders = {}
        self._order_idempotency = {}
        self._executions = {}
        self._inventory = (
            copy.deepcopy(initial_stock) if initial_stock is not None else _seed_catalog_stock()
        )
        self._reservations = {}
        self._payments = {}
        self._payment_idempotency = {}

    def create_order_idempotent(self, order_record, request_hash):
        order_id = order_record["orderId"]
        with self._lock:
            existing_idem = self._order_idempotency.get(order_id)
            if existing_idem is not None:
                existing_order = copy.deepcopy(self._orders[order_id])
                if existing_idem["requestHash"] != request_hash:
                    return {"outcome": "IDEMPOTENCY_CONFLICT", "order": existing_order}
                return {"outcome": "DUPLICATE_ORDER", "order": existing_order}

            now = utc_now_iso()
            stored_order = {
                **copy.deepcopy(order_record),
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
            self._orders[order_id] = stored_order
            self._order_idempotency[order_id] = {
                "orderId": order_id,
                "requestHash": request_hash,
                "createdAt": now,
            }
            return {"outcome": "CREATED", "order": copy.deepcopy(stored_order)}

    def get_order(self, order_id):
        with self._lock:
            order = self._orders.get(order_id)
            return copy.deepcopy(order) if order is not None else None

    def list_orders(self, status=None, limit=50):
        with self._lock:
            orders = list(self._orders.values())
            if status is not None:
                orders = [o for o in orders if o.get("status") == status]
            orders.sort(
                key=lambda o: (o.get("createdAt", ""), o.get("orderId", "")),
                reverse=True,
            )
            return copy.deepcopy(orders[:limit])

    def save_execution_metadata(self, order_id, execution_arn):
        with self._lock:
            now = utc_now_iso()
            record = {
                "orderId": order_id,
                "executionArn": execution_arn,
                "updatedAt": now,
            }
            self._executions[order_id] = record
            if order_id in self._orders:
                self._orders[order_id]["executionArn"] = execution_arn
            return copy.deepcopy(record)

    def get_execution_metadata(self, order_id):
        with self._lock:
            record = self._executions.get(order_id)
            return copy.deepcopy(record) if record is not None else None

    def update_order_status(self, order_id, status, details=None):
        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                raise OrderNotFoundError(f"Order not found: {order_id}")

            now = utc_now_iso()
            order["status"] = status
            order["updatedAt"] = now
            entry = {"status": status, "timestamp": now}
            if details is not None:
                entry["details"] = copy.deepcopy(details)
                order["lastDetails"] = copy.deepcopy(details)
            order.setdefault("history", []).append(entry)
            return copy.deepcopy(order)

    def get_inventory(self, product_ids=None):
        with self._lock:
            targets = list(product_ids) if product_ids is not None else list(self._inventory.keys())
            return {
                pid: copy.deepcopy(
                    self._inventory.get(pid, {"availableStock": 0, "reservedStock": 0})
                )
                for pid in targets
            }

    def check_availability(self, aggregated_items):
        with self._lock:
            checked_items = []
            unavailable_items = []
            for product_id, qty in aggregated_items.items():
                available = self._inventory.get(product_id, {}).get("availableStock", 0)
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
        request_hash = compute_request_hash(aggregated_items)
        with self._lock:
            existing_res = self._reservations.get(order_id)
            if existing_res is not None:
                if existing_res["reservationStatus"] == "RELEASED":
                    raise IdempotencyConflictError(
                        f"Inventory reservation for order {order_id} was already released"
                    )
                if existing_res["requestHash"] != request_hash:
                    raise IdempotencyConflictError(
                        f"Inventory reservation conflict for order {order_id}"
                    )
                checked_items = [
                    {
                        "productId": pid,
                        "requestedQuantity": qty,
                        "availableQuantity": self._inventory.get(pid, {}).get("availableStock", 0)
                        + qty,
                    }
                    for pid, qty in aggregated_items.items()
                ]
                return {"outcome": "ALREADY_RESERVED", "checkedItems": checked_items}

            availability = self.check_availability(aggregated_items)
            if not availability["available"]:
                raise InsufficientStockError(
                    availability["unavailableItems"], availability["checkedItems"]
                )

            # Atomic deduction across all items inside lock
            for product_id, qty in aggregated_items.items():
                stock_entry = self._inventory[product_id]
                stock_entry["availableStock"] -= qty
                stock_entry["reservedStock"] += qty

            now = utc_now_iso()
            self._reservations[order_id] = {
                "orderId": order_id,
                "reservationStatus": "RESERVED",
                "items": copy.deepcopy(aggregated_items),
                "requestHash": request_hash,
                "createdAt": now,
                "updatedAt": now,
            }
            return {
                "outcome": "RESERVED",
                "checkedItems": availability["checkedItems"],
            }

    def release_inventory(self, order_id, reason="COMPENSATION"):
        with self._lock:
            existing_res = self._reservations.get(order_id)
            if existing_res is None:
                return {"outcome": "NO_RESERVATION", "releasedItems": []}
            if existing_res["reservationStatus"] == "RELEASED":
                return {"outcome": "ALREADY_RELEASED", "releasedItems": []}

            released_items = []
            for product_id, qty in existing_res["items"].items():
                stock_entry = self._inventory[product_id]
                stock_entry["availableStock"] += qty
                stock_entry["reservedStock"] = max(0, stock_entry["reservedStock"] - qty)
                released_items.append({"productId": product_id, "quantity": qty})

            now = utc_now_iso()
            existing_res["reservationStatus"] = "RELEASED"
            existing_res["releaseReason"] = reason
            existing_res["releasedAt"] = now
            existing_res["updatedAt"] = now
            return {"outcome": "RELEASED", "releasedItems": released_items}

    def process_payment_idempotent(self, order_id, amount, currency, request_hash, evaluator):
        with self._lock:
            existing = self._payment_idempotency.get(order_id)
            if existing is not None:
                if existing["requestHash"] != request_hash:
                    raise IdempotencyConflictError(
                        f"Payment idempotency conflict for order {order_id}"
                    )
                return {**copy.deepcopy(existing["responsePayload"]), "idempotentReplay": True}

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

            self._payments[transaction_id] = payment_record
            self._payment_idempotency[order_id] = {
                "requestHash": request_hash,
                "transactionId": transaction_id,
                "responsePayload": copy.deepcopy(response_payload),
            }
            return {**copy.deepcopy(response_payload), "idempotentReplay": False}

    def get_payment_by_order(self, order_id):
        with self._lock:
            existing = self._payment_idempotency.get(order_id)
            if existing is None:
                return None
            return copy.deepcopy(existing["responsePayload"])


class SQLiteOrderRepository(OrderFlowRepository):
    """
    Durable local SQLite persistence adapter for offline end-to-end testing.

    Uses BEGIN IMMEDIATE transactions and conditional SQL updates to emulate
    transactional concurrency safety locally without AWS credentials.
    """

    backend_name = "local_sqlite"

    def __init__(self, db_path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return closing(conn)

    def _init_schema(self):
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    items_json TEXT NOT NULL,
                    total_amount REAL NOT NULL,
                    currency TEXT NOT NULL,
                    status TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    history_json TEXT NOT NULL,
                    last_details_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inventory (
                    product_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    unit_price REAL NOT NULL,
                    available_stock INTEGER NOT NULL,
                    reserved_stock INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inventory_reservations (
                    order_id TEXT PRIMARY KEY,
                    reservation_status TEXT NOT NULL,
                    items_json TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    release_reason TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    released_at TEXT
                );
                CREATE TABLE IF NOT EXISTS payments (
                    transaction_id TEXT PRIMARY KEY,
                    order_id TEXT UNIQUE NOT NULL,
                    amount REAL NOT NULL,
                    currency TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT,
                    request_hash TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workflow_executions (
                    order_id TEXT PRIMARY KEY,
                    execution_arn TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            now = utc_now_iso()
            for product_id, details in PRODUCT_CATALOG.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO inventory
                        (product_id, name, unit_price, available_stock, reserved_stock, updated_at)
                    VALUES (?, ?, ?, ?, 0, ?)
                    """,
                    (
                        product_id,
                        details["name"],
                        details["unitPrice"],
                        details["initialStock"],
                        now,
                    ),
                )

    def _row_to_order(self, row):
        if row is None:
            return None
        order = {
            "orderId": row["order_id"],
            "customerId": row["customer_id"],
            "items": json.loads(row["items_json"]),
            "totalAmount": int(row["total_amount"])
            if float(row["total_amount"]).is_integer()
            else row["total_amount"],
            "currency": row["currency"],
            "status": row["status"],
            "requestHash": row["request_hash"],
            "history": json.loads(row["history_json"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        if row["last_details_json"]:
            order["lastDetails"] = json.loads(row["last_details_json"])
        return order

    def create_order_idempotent(self, order_record, request_hash):
        order_id = order_record["orderId"]
        now = utc_now_iso()
        history = [
            {
                "status": order_record["status"],
                "timestamp": now,
                "message": "Order created",
            }
        ]
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing_row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ?", (order_id,)
                ).fetchone()
                if existing_row is not None:
                    conn.execute("COMMIT")
                    existing = self._row_to_order(existing_row)
                    if existing["requestHash"] != request_hash:
                        return {"outcome": "IDEMPOTENCY_CONFLICT", "order": existing}
                    return {"outcome": "DUPLICATE_ORDER", "order": existing}

                conn.execute(
                    """
                    INSERT INTO orders
                        (order_id, customer_id, items_json, total_amount, currency, status,
                         request_hash, history_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        order_record["customerId"],
                        json.dumps(order_record["items"]),
                        order_record["totalAmount"],
                        order_record["currency"],
                        order_record["status"],
                        request_hash,
                        json.dumps(history),
                        order_record.get("createdAt") or now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ?", (order_id,)
                ).fetchone()
                conn.execute("COMMIT")
                return {"outcome": "CREATED", "order": self._row_to_order(row)}
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_order(self, order_id):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            return self._row_to_order(row)

    def list_orders(self, status=None, limit=50):
        with self._lock, self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM orders WHERE status = ? ORDER BY created_at DESC, order_id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM orders ORDER BY created_at DESC, order_id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [self._row_to_order(r) for r in rows]

    def save_execution_metadata(self, order_id, execution_arn):
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO workflow_executions (order_id, execution_arn, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(order_id) DO UPDATE SET
                        execution_arn = excluded.execution_arn,
                        updated_at = excluded.updated_at
                    """,
                    (order_id, execution_arn, now),
                )
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return {"orderId": order_id, "executionArn": execution_arn, "updatedAt": now}

    def get_execution_metadata(self, order_id):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT order_id, execution_arn, updated_at FROM workflow_executions WHERE order_id = ?",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "orderId": row["order_id"],
                "executionArn": row["execution_arn"],
                "updatedAt": row["updated_at"],
            }

    def update_order_status(self, order_id, status, details=None):
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ?", (order_id,)
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise OrderNotFoundError(f"Order not found: {order_id}")

                history = json.loads(row["history_json"])
                entry = {"status": status, "timestamp": now}
                if details is not None:
                    entry["details"] = details
                history.append(entry)

                conn.execute(
                    """
                    UPDATE orders
                    SET status = ?, updated_at = ?, history_json = ?, last_details_json = ?
                    WHERE order_id = ?
                    """,
                    (
                        status,
                        now,
                        json.dumps(history),
                        json.dumps(details) if details is not None else row["last_details_json"],
                        order_id,
                    ),
                )
                updated = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ?", (order_id,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_order(updated)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def get_inventory(self, product_ids=None):
        with self._lock, self._connect() as conn:
            if product_ids is None:
                rows = conn.execute(
                    "SELECT product_id, available_stock, reserved_stock FROM inventory"
                ).fetchall()
                return {
                    row["product_id"]: {
                        "availableStock": row["available_stock"],
                        "reservedStock": row["reserved_stock"],
                    }
                    for row in rows
                }
            result = {}
            for pid in product_ids:
                row = conn.execute(
                    "SELECT available_stock, reserved_stock FROM inventory WHERE product_id = ?",
                    (pid,),
                ).fetchone()
                if row:
                    result[pid] = {
                        "availableStock": row["available_stock"],
                        "reservedStock": row["reserved_stock"],
                    }
                else:
                    result[pid] = {"availableStock": 0, "reservedStock": 0}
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
        request_hash = compute_request_hash(aggregated_items)
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM inventory_reservations WHERE order_id = ?",
                    (order_id,),
                ).fetchone()
                if existing is not None:
                    conn.execute("COMMIT")
                    if existing["reservation_status"] == "RELEASED":
                        raise IdempotencyConflictError(
                            f"Inventory reservation for order {order_id} was already released"
                        )
                    if existing["request_hash"] != request_hash:
                        raise IdempotencyConflictError(
                            f"Inventory reservation conflict for order {order_id}"
                        )
                    stock_map = self.get_inventory(aggregated_items.keys())
                    checked_items = [
                        {
                            "productId": pid,
                            "requestedQuantity": qty,
                            "availableQuantity": stock_map.get(pid, {}).get("availableStock", 0)
                            + qty,
                        }
                        for pid, qty in aggregated_items.items()
                    ]
                    return {"outcome": "ALREADY_RESERVED", "checkedItems": checked_items}

                checked_items = []
                unavailable_items = []
                for product_id, qty in aggregated_items.items():
                    row = conn.execute(
                        "SELECT available_stock FROM inventory WHERE product_id = ?",
                        (product_id,),
                    ).fetchone()
                    available = row["available_stock"] if row else 0
                    checked_items.append(
                        {
                            "productId": product_id,
                            "requestedQuantity": qty,
                            "availableQuantity": available,
                        }
                    )
                    if qty > available:
                        unavailable_items.append(product_id)

                if unavailable_items:
                    conn.execute("ROLLBACK")
                    raise InsufficientStockError(unavailable_items, checked_items)

                for product_id, qty in aggregated_items.items():
                    cursor = conn.execute(
                        """
                        UPDATE inventory
                        SET available_stock = available_stock - ?,
                            reserved_stock = reserved_stock + ?,
                            updated_at = ?
                        WHERE product_id = ? AND available_stock >= ?
                        """,
                        (qty, qty, now, product_id, qty),
                    )
                    if cursor.rowcount != 1:
                        conn.execute("ROLLBACK")
                        raise InsufficientStockError([product_id], checked_items)

                conn.execute(
                    """
                    INSERT INTO inventory_reservations
                        (order_id, reservation_status, items_json, request_hash, created_at, updated_at)
                    VALUES (?, 'RESERVED', ?, ?, ?, ?)
                    """,
                    (order_id, json.dumps(aggregated_items), request_hash, now, now),
                )
                conn.execute("COMMIT")
                return {"outcome": "RESERVED", "checkedItems": checked_items}
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def release_inventory(self, order_id, reason="COMPENSATION"):
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM inventory_reservations WHERE order_id = ?",
                    (order_id,),
                ).fetchone()
                if existing is None:
                    conn.execute("COMMIT")
                    return {"outcome": "NO_RESERVATION", "releasedItems": []}
                if existing["reservation_status"] == "RELEASED":
                    conn.execute("COMMIT")
                    return {"outcome": "ALREADY_RELEASED", "releasedItems": []}

                items = json.loads(existing["items_json"])
                released_items = []
                for product_id, qty in items.items():
                    conn.execute(
                        """
                        UPDATE inventory
                        SET available_stock = available_stock + ?,
                            reserved_stock = MAX(0, reserved_stock - ?),
                            updated_at = ?
                        WHERE product_id = ?
                        """,
                        (qty, qty, now, product_id),
                    )
                    released_items.append({"productId": product_id, "quantity": qty})

                conn.execute(
                    """
                    UPDATE inventory_reservations
                    SET reservation_status = 'RELEASED',
                        release_reason = ?,
                        released_at = ?,
                        updated_at = ?
                    WHERE order_id = ? AND reservation_status = 'RESERVED'
                    """,
                    (reason, now, now, order_id),
                )
                conn.execute("COMMIT")
                return {"outcome": "RELEASED", "releasedItems": released_items}
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def process_payment_idempotent(self, order_id, amount, currency, request_hash, evaluator):
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM payments WHERE order_id = ?", (order_id,)
                ).fetchone()
                if existing is not None:
                    conn.execute("COMMIT")
                    if existing["request_hash"] != request_hash:
                        raise IdempotencyConflictError(
                            f"Payment idempotency conflict for order {order_id}"
                        )
                    return {**json.loads(existing["response_json"]), "idempotentReplay": True}

                status, reason = evaluator(order_id, amount)
                now = utc_now_iso()
                transaction_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"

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

                conn.execute(
                    """
                    INSERT INTO payments
                        (transaction_id, order_id, amount, currency, status, reason,
                         request_hash, response_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        transaction_id,
                        order_id,
                        amount,
                        currency,
                        status,
                        reason,
                        request_hash,
                        json.dumps(response_payload),
                        now,
                    ),
                )
                conn.execute("COMMIT")
                return {**response_payload, "idempotentReplay": False}
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def get_payment_by_order(self, order_id):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM payments WHERE order_id = ?", (order_id,)
            ).fetchone()
            return json.loads(row["response_json"]) if row else None
