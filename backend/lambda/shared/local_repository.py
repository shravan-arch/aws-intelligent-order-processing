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
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import threading
import uuid

from shared.catalog import PRODUCT_CATALOG
from shared.repository import (
    CustomerNotFoundError,
    DuplicateUserError,
    IdempotencyConflictError,
    InsufficientStockError,
    NotificationNotFoundError,
    OrderFlowRepository,
    OrderNotFoundError,
    ProductNotFoundError,
    compute_request_hash,
    utc_now_iso,
)


DEFAULT_OWNER_ID = "workspace-default"

DEFAULT_USER_SETTINGS = {
    "density": "comfortable",
    "defaultOrderLimit": 20,
    "autoPollWorkflows": True,
    "notifyOnOrderCompleted": True,
    "notifyOnOrderFailed": True,
    "notifyOnLowStock": True,
}


def _seed_catalog_stock():
    now = utc_now_iso()
    return {
        product_id: {
            "availableStock": details["initialStock"],
            "reservedStock": 0,
            "updatedAt": now,
        }
        for product_id, details in PRODUCT_CATALOG.items()
    }


def _sanitize_user(user):
    if user is None:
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


def _aggregate_customer_metrics(orders):
    metrics = {}
    for order in orders:
        cid = order.get("customerId")
        if not cid:
            continue
        entry = metrics.setdefault(
            cid,
            {
                "totalOrders": 0,
                "completedOrders": 0,
                "totalSpending": 0,
                "lastOrderAt": "",
                "inferredName": order.get("customerName") or "",
            },
        )
        entry["totalOrders"] += 1
        if order.get("status") == "COMPLETED":
            entry["completedOrders"] += 1
            amount = order.get("totalAmount") or 0
            if isinstance(amount, (int, float)) and not isinstance(amount, bool):
                entry["totalSpending"] += amount
        created_at = order.get("createdAt") or ""
        if created_at > entry["lastOrderAt"]:
            entry["lastOrderAt"] = created_at
        if order.get("customerName") and not entry["inferredName"]:
            entry["inferredName"] = order["customerName"]
    return metrics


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
        self._stock_movements = []
        self._reservations = {}
        self._payments = {}
        self._payment_idempotency = {}
        self._customers = {}
        self._notifications = []
        self._activity = []
        self._users = {}
        self._email_to_user_id = {}
        self._sessions = {}
        self._settings = {}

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
                "ownerId": order_record.get("ownerId") or DEFAULT_OWNER_ID,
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

    def get_order(self, order_id, owner_id=None):
        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                return None
            if owner_id is not None and order.get("ownerId", DEFAULT_OWNER_ID) != owner_id:
                return None
            return copy.deepcopy(order)

    def list_orders(self, status=None, limit=50, owner_id=None):
        with self._lock:
            orders = list(self._orders.values())
            if owner_id is not None:
                orders = [o for o in orders if o.get("ownerId", DEFAULT_OWNER_ID) == owner_id]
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

    def _append_stock_movement(self, product_id, delta, previous_stock, new_stock, reason, actor_id):
        now = utc_now_iso()
        movement = {
            "movementId": f"MOV-{uuid.uuid4().hex[:10].upper()}",
            "productId": product_id,
            "delta": delta,
            "previousStock": previous_stock,
            "newStock": new_stock,
            "reason": reason,
            "actorId": actor_id,
            "createdAt": now,
        }
        self._stock_movements.insert(0, movement)
        return copy.deepcopy(movement)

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

            now = utc_now_iso()
            for product_id, qty in aggregated_items.items():
                stock_entry = self._inventory[product_id]
                prev_stock = stock_entry["availableStock"]
                stock_entry["availableStock"] -= qty
                stock_entry["reservedStock"] += qty
                stock_entry["updatedAt"] = now
                self._append_stock_movement(
                    product_id,
                    -qty,
                    prev_stock,
                    stock_entry["availableStock"],
                    f"Reserved for order {order_id}",
                    order_id,
                )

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

            now = utc_now_iso()
            released_items = []
            for product_id, qty in existing_res["items"].items():
                stock_entry = self._inventory[product_id]
                prev_stock = stock_entry["availableStock"]
                stock_entry["availableStock"] += qty
                stock_entry["reservedStock"] = max(0, stock_entry["reservedStock"] - qty)
                stock_entry["updatedAt"] = now
                self._append_stock_movement(
                    product_id,
                    qty,
                    prev_stock,
                    stock_entry["availableStock"],
                    f"Released reservation for {order_id} ({reason})",
                    order_id,
                )
                released_items.append({"productId": product_id, "quantity": qty})

            existing_res["reservationStatus"] = "RELEASED"
            existing_res["releaseReason"] = reason
            existing_res["releasedAt"] = now
            existing_res["updatedAt"] = now
            return {"outcome": "RELEASED", "releasedItems": released_items}

    def adjust_inventory_stock(self, product_id, delta, reason, actor_id, owner_id=DEFAULT_OWNER_ID):
        if product_id not in PRODUCT_CATALOG:
            raise ProductNotFoundError(f"Unknown product ID: {product_id}")
        with self._lock:
            stock_entry = self._inventory.setdefault(
                product_id,
                {
                    "availableStock": PRODUCT_CATALOG[product_id]["initialStock"],
                    "reservedStock": 0,
                    "updatedAt": utc_now_iso(),
                },
            )
            prev_stock = stock_entry["availableStock"]
            new_stock = prev_stock + delta
            if new_stock < 0:
                raise InsufficientStockError(
                    [product_id],
                    [
                        {
                            "productId": product_id,
                            "requestedQuantity": abs(delta),
                            "availableQuantity": prev_stock,
                        }
                    ],
                )
            now = utc_now_iso()
            stock_entry["availableStock"] = new_stock
            stock_entry["updatedAt"] = now
            movement = self._append_stock_movement(
                product_id, delta, prev_stock, new_stock, reason, actor_id
            )
            return {
                "productId": product_id,
                "availableStock": new_stock,
                "reservedStock": stock_entry["reservedStock"],
                "updatedAt": now,
                "movement": movement,
            }

    def list_stock_movements(self, product_id=None, limit=50):
        with self._lock:
            items = self._stock_movements
            if product_id is not None:
                items = [m for m in items if m["productId"] == product_id]
            return copy.deepcopy(items[:limit])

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

    def list_customers(self, owner_id=DEFAULT_OWNER_ID):
        with self._lock:
            owner_orders = self.list_orders(limit=500, owner_id=owner_id)
            metrics = _aggregate_customer_metrics(owner_orders)
            owner_customers = {
                cid: copy.deepcopy(rec)
                for (oid, cid), rec in self._customers.items()
                if oid == owner_id
            }

            result = []
            all_ids = set(owner_customers.keys()) | set(metrics.keys())
            for cid in sorted(all_ids):
                base = owner_customers.get(cid)
                stat = metrics.get(cid, {})
                if base:
                    entry = {
                        **base,
                        "totalOrders": stat.get("totalOrders", 0),
                        "completedOrders": stat.get("completedOrders", 0),
                        "totalSpending": stat.get("totalSpending", 0),
                        "lastOrderAt": stat.get("lastOrderAt") or None,
                    }
                else:
                    entry = {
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
                    }
                result.append(entry)
            result.sort(key=lambda c: (c.get("totalSpending", 0), c.get("totalOrders", 0)), reverse=True)
            return result

    def get_customer(self, customer_id, owner_id=DEFAULT_OWNER_ID):
        with self._lock:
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
        cid = customer_data["customerId"]
        key = (owner_id, cid)
        with self._lock:
            existing = self._customers.get(key)
            if existing is None and not create_only:
                # Allow editing an order-derived customer if they have persisted orders
                has_orders = any(
                    o.get("customerId") == cid and o.get("ownerId", DEFAULT_OWNER_ID) == owner_id
                    for o in self._orders.values()
                )
                if not has_orders and customer_data.get("requireExisting"):
                    raise CustomerNotFoundError(f"Customer not found: {cid}")

            now = utc_now_iso()
            if existing is None:
                record = {
                    "customerId": cid,
                    "ownerId": owner_id,
                    "name": customer_data.get("name", cid),
                    "email": customer_data.get("email", ""),
                    "phone": customer_data.get("phone", ""),
                    "company": customer_data.get("company", ""),
                    "notes": customer_data.get("notes", ""),
                    "createdAt": now,
                    "updatedAt": now,
                }
            else:
                record = {
                    **existing,
                    "name": customer_data.get("name", existing["name"]),
                    "email": customer_data.get("email", existing["email"]),
                    "phone": customer_data.get("phone", existing["phone"]),
                    "company": customer_data.get("company", existing["company"]),
                    "notes": customer_data.get("notes", existing["notes"]),
                    "updatedAt": now,
                }
            self._customers[key] = record
            return copy.deepcopy(record), existing is None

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
        with self._lock:
            notif = {
                "notificationId": f"NTF-{uuid.uuid4().hex[:10].upper()}",
                "ownerId": owner_id or DEFAULT_OWNER_ID,
                "eventType": event_type,
                "title": title,
                "message": message,
                "severity": severity,
                "read": False,
                "relatedType": related_type,
                "relatedId": related_id,
                "createdAt": utc_now_iso(),
            }
            self._notifications.insert(0, notif)
            return copy.deepcopy(notif)

    def list_notifications(self, owner_id=DEFAULT_OWNER_ID, unread_only=False, limit=50):
        with self._lock:
            owned = [n for n in self._notifications if n["ownerId"] == owner_id]
            unread_count = sum(1 for n in owned if not n["read"])
            filtered = [n for n in owned if not n["read"]] if unread_only else owned
            return {
                "notifications": copy.deepcopy(filtered[:limit]),
                "unreadCount": unread_count,
            }

    def mark_notification_read(self, notification_id, owner_id=DEFAULT_OWNER_ID):
        with self._lock:
            for notif in self._notifications:
                if notif["notificationId"] == notification_id and notif["ownerId"] == owner_id:
                    notif["read"] = True
                    return copy.deepcopy(notif)
            raise NotificationNotFoundError(f"Notification not found: {notification_id}")

    def mark_all_notifications_read(self, owner_id=DEFAULT_OWNER_ID):
        with self._lock:
            updated = 0
            for notif in self._notifications:
                if notif["ownerId"] == owner_id and not notif["read"]:
                    notif["read"] = True
                    updated += 1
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
        with self._lock:
            event = {
                "eventId": f"ACT-{uuid.uuid4().hex[:10].upper()}",
                "ownerId": owner_id or DEFAULT_OWNER_ID,
                "eventType": event_type,
                "actorId": actor_id,
                "actorLabel": actor_label,
                "summary": summary,
                "relatedType": related_type,
                "relatedId": related_id,
                "details": copy.deepcopy(details) if details is not None else None,
                "createdAt": utc_now_iso(),
            }
            self._activity.insert(0, event)
            return copy.deepcopy(event)

    def list_activity(self, owner_id=DEFAULT_OWNER_ID, event_type=None, limit=100):
        with self._lock:
            events = [e for e in self._activity if e["ownerId"] == owner_id]
            if event_type:
                events = [e for e in events if e["eventType"] == event_type]
            return copy.deepcopy(events[:limit])

    def create_user(self, name, email, password_hash):
        norm_email = email.strip().lower()
        with self._lock:
            if norm_email in self._email_to_user_id:
                raise DuplicateUserError(f"An account with email {norm_email} already exists")
            now = utc_now_iso()
            user_id = f"usr-{uuid.uuid4().hex[:12]}"
            user = {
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
            self._users[user_id] = user
            self._email_to_user_id[norm_email] = user_id
            self._settings[user_id] = copy.deepcopy(DEFAULT_USER_SETTINGS)
            return _sanitize_user(user)

    def get_user_by_email(self, email):
        norm_email = email.strip().lower()
        with self._lock:
            uid = self._email_to_user_id.get(norm_email)
            return copy.deepcopy(self._users[uid]) if uid else None

    def get_user_by_id(self, user_id):
        with self._lock:
            user = self._users.get(user_id)
            return _sanitize_user(user) if user else None

    def update_user_profile(self, user_id, updates):
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                return None
            for field in ("name", "jobTitle", "company", "phone"):
                if field in updates and updates[field] is not None:
                    user[field] = str(updates[field]).strip()
            user["updatedAt"] = utc_now_iso()
            return _sanitize_user(user)

    def update_user_password(self, user_id, new_password_hash):
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                return False
            user["passwordHash"] = new_password_hash
            user["updatedAt"] = utc_now_iso()
            return True

    def create_session(self, user_id, token, ttl_seconds=86400):
        with self._lock:
            now_dt = datetime.now(timezone.utc)
            expires_at = (now_dt + timedelta(seconds=ttl_seconds)).isoformat().replace(
                "+00:00", "Z"
            )
            session = {
                "token": token,
                "userId": user_id,
                "createdAt": now_dt.isoformat().replace("+00:00", "Z"),
                "expiresAt": expires_at,
            }
            self._sessions[token] = session
            return copy.deepcopy(session)

    def get_session_by_token(self, token):
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            if session["expiresAt"] <= utc_now_iso():
                self._sessions.pop(token, None)
                return None
            return copy.deepcopy(session)

    def delete_session(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    def get_user_settings(self, user_id):
        with self._lock:
            return copy.deepcopy(self._settings.get(user_id, DEFAULT_USER_SETTINGS))

    def update_user_settings(self, user_id, settings_updates):
        with self._lock:
            current = copy.deepcopy(self._settings.get(user_id, DEFAULT_USER_SETTINGS))
            for key, value in settings_updates.items():
                if key in DEFAULT_USER_SETTINGS:
                    current[key] = value
            self._settings[user_id] = current
            return copy.deepcopy(current)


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
                    owner_id TEXT NOT NULL DEFAULT 'workspace-default',
                    customer_id TEXT NOT NULL,
                    customer_name TEXT,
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
                CREATE TABLE IF NOT EXISTS stock_movements (
                    movement_id TEXT PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    delta INTEGER NOT NULL,
                    previous_stock INTEGER NOT NULL,
                    new_stock INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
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
                CREATE TABLE IF NOT EXISTS customers (
                    owner_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (owner_id, customer_id)
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    notification_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    related_type TEXT,
                    related_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity_log (
                    event_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    actor_label TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    related_type TEXT,
                    related_id TEXT,
                    details_json TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    job_title TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    auth_provider TEXT NOT NULL DEFAULT 'local',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY,
                    settings_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing Phase 2-4 SQLite DBs
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(orders)").fetchall()
            }
            if "owner_id" not in cols:
                conn.execute(
                    "ALTER TABLE orders ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'workspace-default'"
                )
            if "customer_name" not in cols:
                conn.execute("ALTER TABLE orders ADD COLUMN customer_name TEXT")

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
            "ownerId": row["owner_id"],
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
        if row["customer_name"]:
            order["customerName"] = row["customer_name"]
        if row["last_details_json"]:
            order["lastDetails"] = json.loads(row["last_details_json"])
        return order

    def create_order_idempotent(self, order_record, request_hash):
        order_id = order_record["orderId"]
        owner_id = order_record.get("ownerId") or DEFAULT_OWNER_ID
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
                        (order_id, owner_id, customer_id, customer_name, items_json,
                         total_amount, currency, status, request_hash, history_json,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        owner_id,
                        order_record["customerId"],
                        order_record.get("customerName"),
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

    def get_order(self, order_id, owner_id=None):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            order = self._row_to_order(row)
            if order is None:
                return None
            if owner_id is not None and order.get("ownerId", DEFAULT_OWNER_ID) != owner_id:
                return None
            return order

    def list_orders(self, status=None, limit=50, owner_id=None):
        with self._lock, self._connect() as conn:
            clauses = []
            params = []
            if owner_id is not None:
                clauses.append("owner_id = ?")
                params.append(owner_id)
            if status is not None:
                clauses.append("status = ?")
                params.append(status)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = conn.execute(
                f"SELECT * FROM orders {where_sql} ORDER BY created_at DESC, order_id DESC LIMIT ?",
                tuple(params),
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
                    "SELECT product_id, available_stock, reserved_stock, updated_at FROM inventory"
                ).fetchall()
                return {
                    row["product_id"]: {
                        "availableStock": row["available_stock"],
                        "reservedStock": row["reserved_stock"],
                        "updatedAt": row["updated_at"],
                    }
                    for row in rows
                }
            result = {}
            for pid in product_ids:
                row = conn.execute(
                    "SELECT available_stock, reserved_stock, updated_at FROM inventory WHERE product_id = ?",
                    (pid,),
                ).fetchone()
                if row:
                    result[pid] = {
                        "availableStock": row["available_stock"],
                        "reservedStock": row["reserved_stock"],
                        "updatedAt": row["updated_at"],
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

    def _insert_movement(self, conn, product_id, delta, prev_stock, new_stock, reason, actor_id, now):
        movement_id = f"MOV-{uuid.uuid4().hex[:10].upper()}"
        conn.execute(
            """
            INSERT INTO stock_movements
                (movement_id, product_id, delta, previous_stock, new_stock, reason, actor_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (movement_id, product_id, delta, prev_stock, new_stock, reason, actor_id, now),
        )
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
                prev_stocks = {}
                for product_id, qty in aggregated_items.items():
                    row = conn.execute(
                        "SELECT available_stock FROM inventory WHERE product_id = ?",
                        (product_id,),
                    ).fetchone()
                    available = row["available_stock"] if row else 0
                    prev_stocks[product_id] = available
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
                    self._insert_movement(
                        conn,
                        product_id,
                        -qty,
                        prev_stocks[product_id],
                        prev_stocks[product_id] - qty,
                        f"Reserved for order {order_id}",
                        order_id,
                        now,
                    )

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
                    row = conn.execute(
                        "SELECT available_stock FROM inventory WHERE product_id = ?",
                        (product_id,),
                    ).fetchone()
                    prev_stock = row["available_stock"] if row else 0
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
                    self._insert_movement(
                        conn,
                        product_id,
                        qty,
                        prev_stock,
                        prev_stock + qty,
                        f"Released reservation for {order_id} ({reason})",
                        order_id,
                        now,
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

    def adjust_inventory_stock(self, product_id, delta, reason, actor_id, owner_id=DEFAULT_OWNER_ID):
        if product_id not in PRODUCT_CATALOG:
            raise ProductNotFoundError(f"Unknown product ID: {product_id}")
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT available_stock, reserved_stock FROM inventory WHERE product_id = ?",
                    (product_id,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise ProductNotFoundError(f"Product not initialized: {product_id}")

                prev_stock = row["available_stock"]
                new_stock = prev_stock + delta
                if new_stock < 0:
                    conn.execute("ROLLBACK")
                    raise InsufficientStockError(
                        [product_id],
                        [
                            {
                                "productId": product_id,
                                "requestedQuantity": abs(delta),
                                "availableQuantity": prev_stock,
                            }
                        ],
                    )

                cursor = conn.execute(
                    """
                    UPDATE inventory
                    SET available_stock = available_stock + ?, updated_at = ?
                    WHERE product_id = ? AND available_stock + ? >= 0
                    """,
                    (delta, now, product_id, delta),
                )
                if cursor.rowcount != 1:
                    conn.execute("ROLLBACK")
                    raise InsufficientStockError([product_id], [])

                movement = self._insert_movement(
                    conn, product_id, delta, prev_stock, new_stock, reason, actor_id, now
                )
                conn.execute("COMMIT")
                return {
                    "productId": product_id,
                    "availableStock": new_stock,
                    "reservedStock": row["reserved_stock"],
                    "updatedAt": now,
                    "movement": movement,
                }
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def list_stock_movements(self, product_id=None, limit=50):
        with self._lock, self._connect() as conn:
            if product_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM stock_movements
                    WHERE product_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (product_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM stock_movements ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                {
                    "movementId": r["movement_id"],
                    "productId": r["product_id"],
                    "delta": r["delta"],
                    "previousStock": r["previous_stock"],
                    "newStock": r["new_stock"],
                    "reason": r["reason"],
                    "actorId": r["actor_id"],
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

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

    def list_customers(self, owner_id=DEFAULT_OWNER_ID):
        with self._lock, self._connect() as conn:
            customer_rows = conn.execute(
                "SELECT * FROM customers WHERE owner_id = ?", (owner_id,)
            ).fetchall()
            owner_orders = self.list_orders(limit=500, owner_id=owner_id)
            metrics = _aggregate_customer_metrics(owner_orders)
            stored = {
                r["customer_id"]: {
                    "customerId": r["customer_id"],
                    "ownerId": r["owner_id"],
                    "name": r["name"],
                    "email": r["email"],
                    "phone": r["phone"],
                    "company": r["company"],
                    "notes": r["notes"],
                    "createdAt": r["created_at"],
                    "updatedAt": r["updated_at"],
                }
                for r in customer_rows
            }

            result = []
            for cid in sorted(set(stored.keys()) | set(metrics.keys())):
                base = stored.get(cid)
                stat = metrics.get(cid, {})
                if base:
                    entry = {
                        **base,
                        "totalOrders": stat.get("totalOrders", 0),
                        "completedOrders": stat.get("completedOrders", 0),
                        "totalSpending": stat.get("totalSpending", 0),
                        "lastOrderAt": stat.get("lastOrderAt") or None,
                    }
                else:
                    entry = {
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
                    }
                result.append(entry)
            result.sort(
                key=lambda c: (c.get("totalSpending", 0), c.get("totalOrders", 0)),
                reverse=True,
            )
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
        cid = customer_data["customerId"]
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM customers WHERE owner_id = ? AND customer_id = ?",
                    (owner_id, cid),
                ).fetchone()
                if existing is None and not create_only and customer_data.get("requireExisting"):
                    order_row = conn.execute(
                        "SELECT 1 FROM orders WHERE owner_id = ? AND customer_id = ? LIMIT 1",
                        (owner_id, cid),
                    ).fetchone()
                    if order_row is None:
                        conn.execute("ROLLBACK")
                        raise CustomerNotFoundError(f"Customer not found: {cid}")

                if existing is None:
                    name = customer_data.get("name", cid)
                    email = customer_data.get("email", "")
                    phone = customer_data.get("phone", "")
                    company = customer_data.get("company", "")
                    notes = customer_data.get("notes", "")
                    conn.execute(
                        """
                        INSERT INTO customers
                            (owner_id, customer_id, name, email, phone, company, notes, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (owner_id, cid, name, email, phone, company, notes, now, now),
                    )
                    created = True
                else:
                    name = customer_data.get("name", existing["name"])
                    email = customer_data.get("email", existing["email"])
                    phone = customer_data.get("phone", existing["phone"])
                    company = customer_data.get("company", existing["company"])
                    notes = customer_data.get("notes", existing["notes"])
                    conn.execute(
                        """
                        UPDATE customers
                        SET name = ?, email = ?, phone = ?, company = ?, notes = ?, updated_at = ?
                        WHERE owner_id = ? AND customer_id = ?
                        """,
                        (name, email, phone, company, notes, now, owner_id, cid),
                    )
                    created = False

                row = conn.execute(
                    "SELECT * FROM customers WHERE owner_id = ? AND customer_id = ?",
                    (owner_id, cid),
                ).fetchone()
                conn.execute("COMMIT")
                return {
                    "customerId": row["customer_id"],
                    "ownerId": row["owner_id"],
                    "name": row["name"],
                    "email": row["email"],
                    "phone": row["phone"],
                    "company": row["company"],
                    "notes": row["notes"],
                    "createdAt": row["created_at"],
                    "updatedAt": row["updated_at"],
                }, created
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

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
        notif_id = f"NTF-{uuid.uuid4().hex[:10].upper()}"
        now = utc_now_iso()
        resolved_owner = owner_id or DEFAULT_OWNER_ID
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO notifications
                    (notification_id, owner_id, event_type, title, message, severity,
                     is_read, related_type, related_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    notif_id,
                    resolved_owner,
                    event_type,
                    title,
                    message,
                    severity,
                    related_type,
                    related_id,
                    now,
                ),
            )
            conn.execute("COMMIT")
        return {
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

    def list_notifications(self, owner_id=DEFAULT_OWNER_ID, unread_only=False, limit=50):
        with self._lock, self._connect() as conn:
            unread_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE owner_id = ? AND is_read = 0",
                (owner_id,),
            ).fetchone()["cnt"]
            sql = "SELECT * FROM notifications WHERE owner_id = ?"
            params = [owner_id]
            if unread_only:
                sql += " AND is_read = 0"
            sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            return {
                "notifications": [
                    {
                        "notificationId": r["notification_id"],
                        "ownerId": r["owner_id"],
                        "eventType": r["event_type"],
                        "title": r["title"],
                        "message": r["message"],
                        "severity": r["severity"],
                        "read": bool(r["is_read"]),
                        "relatedType": r["related_type"],
                        "relatedId": r["related_id"],
                        "createdAt": r["created_at"],
                    }
                    for r in rows
                ],
                "unreadCount": unread_count,
            }

    def mark_notification_read(self, notification_id, owner_id=DEFAULT_OWNER_ID):
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE notification_id = ? AND owner_id = ?",
                (notification_id, owner_id),
            )
            if cursor.rowcount == 0:
                conn.execute("ROLLBACK")
                raise NotificationNotFoundError(f"Notification not found: {notification_id}")
            row = conn.execute(
                "SELECT * FROM notifications WHERE notification_id = ?",
                (notification_id,),
            ).fetchone()
            conn.execute("COMMIT")
            return {
                "notificationId": row["notification_id"],
                "ownerId": row["owner_id"],
                "eventType": row["event_type"],
                "title": row["title"],
                "message": row["message"],
                "severity": row["severity"],
                "read": bool(row["is_read"]),
                "relatedType": row["related_type"],
                "relatedId": row["related_id"],
                "createdAt": row["created_at"],
            }

    def mark_all_notifications_read(self, owner_id=DEFAULT_OWNER_ID):
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE owner_id = ? AND is_read = 0",
                (owner_id,),
            )
            conn.execute("COMMIT")
            return cursor.rowcount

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
        event_id = f"ACT-{uuid.uuid4().hex[:10].upper()}"
        now = utc_now_iso()
        resolved_owner = owner_id or DEFAULT_OWNER_ID
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO activity_log
                    (event_id, owner_id, event_type, actor_id, actor_label, summary,
                     related_type, related_id, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    resolved_owner,
                    event_type,
                    actor_id,
                    actor_label,
                    summary,
                    related_type,
                    related_id,
                    json.dumps(details) if details is not None else None,
                    now,
                ),
            )
            conn.execute("COMMIT")
        return {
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

    def list_activity(self, owner_id=DEFAULT_OWNER_ID, event_type=None, limit=100):
        with self._lock, self._connect() as conn:
            sql = "SELECT * FROM activity_log WHERE owner_id = ?"
            params = [owner_id]
            if event_type:
                sql += " AND event_type = ?"
                params.append(event_type)
            sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [
                {
                    "eventId": r["event_id"],
                    "ownerId": r["owner_id"],
                    "eventType": r["event_type"],
                    "actorId": r["actor_id"],
                    "actorLabel": r["actor_label"],
                    "summary": r["summary"],
                    "relatedType": r["related_type"],
                    "relatedId": r["related_id"],
                    "details": json.loads(r["details_json"]) if r["details_json"] else None,
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    def create_user(self, name, email, password_hash):
        norm_email = email.strip().lower()
        user_id = f"usr-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT 1 FROM users WHERE email = ?", (norm_email,)
                ).fetchone()
                if existing is not None:
                    conn.execute("ROLLBACK")
                    raise DuplicateUserError(
                        f"An account with email {norm_email} already exists"
                    )
                conn.execute(
                    """
                    INSERT INTO users
                        (user_id, name, email, password_hash, job_title, company, phone,
                         auth_provider, created_at, updated_at)
                    VALUES (?, ?, ?, ?, '', '', '', 'local', ?, ?)
                    """,
                    (user_id, name.strip(), norm_email, password_hash, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO user_settings (user_id, settings_json, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, json.dumps(DEFAULT_USER_SETTINGS), now),
                )
                row = conn.execute(
                    "SELECT * FROM users WHERE user_id = ?", (user_id,)
                ).fetchone()
                conn.execute("COMMIT")
                return {
                    "userId": row["user_id"],
                    "name": row["name"],
                    "email": row["email"],
                    "jobTitle": row["job_title"],
                    "company": row["company"],
                    "phone": row["phone"],
                    "authProvider": row["auth_provider"],
                    "createdAt": row["created_at"],
                    "updatedAt": row["updated_at"],
                }
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def get_user_by_email(self, email):
        norm_email = email.strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (norm_email,)
            ).fetchone()
            if row is None:
                return None
            return {
                "userId": row["user_id"],
                "name": row["name"],
                "email": row["email"],
                "passwordHash": row["password_hash"],
                "jobTitle": row["job_title"],
                "company": row["company"],
                "phone": row["phone"],
                "authProvider": row["auth_provider"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }

    def get_user_by_id(self, user_id):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return None
            return {
                "userId": row["user_id"],
                "name": row["name"],
                "email": row["email"],
                "jobTitle": row["job_title"],
                "company": row["company"],
                "phone": row["phone"],
                "authProvider": row["auth_provider"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }

    def update_user_profile(self, user_id, updates):
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                return None
            name = (
                str(updates["name"]).strip()
                if "name" in updates and updates["name"] is not None
                else row["name"]
            )
            job_title = (
                str(updates["jobTitle"]).strip()
                if "jobTitle" in updates and updates["jobTitle"] is not None
                else row["job_title"]
            )
            company = (
                str(updates["company"]).strip()
                if "company" in updates and updates["company"] is not None
                else row["company"]
            )
            phone = (
                str(updates["phone"]).strip()
                if "phone" in updates and updates["phone"] is not None
                else row["phone"]
            )
            conn.execute(
                """
                UPDATE users
                SET name = ?, job_title = ?, company = ?, phone = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (name, job_title, company, phone, now, user_id),
            )
            updated = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            conn.execute("COMMIT")
            return {
                "userId": updated["user_id"],
                "name": updated["name"],
                "email": updated["email"],
                "jobTitle": updated["job_title"],
                "company": updated["company"],
                "phone": updated["phone"],
                "authProvider": updated["auth_provider"],
                "createdAt": updated["created_at"],
                "updatedAt": updated["updated_at"],
            }

    def update_user_password(self, user_id, new_password_hash):
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE user_id = ?",
                (new_password_hash, now, user_id),
            )
            conn.execute("COMMIT")
            return cursor.rowcount > 0

    def create_session(self, user_id, token, ttl_seconds=86400):
        now_dt = datetime.now(timezone.utc)
        created_at = now_dt.isoformat().replace("+00:00", "Z")
        expires_at = (now_dt + timedelta(seconds=ttl_seconds)).isoformat().replace(
            "+00:00", "Z"
        )
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_id, created_at, expires_at),
            )
            conn.execute("COMMIT")
        return {
            "token": token,
            "userId": user_id,
            "createdAt": created_at,
            "expiresAt": expires_at,
        }

    def get_session_by_token(self, token):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE token = ?", (token,)
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= utc_now_iso():
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
            return {
                "token": row["token"],
                "userId": row["user_id"],
                "createdAt": row["created_at"],
                "expiresAt": row["expires_at"],
            }

    def delete_session(self, token):
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.execute("COMMIT")

    def get_user_settings(self, user_id):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT settings_json FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return copy.deepcopy(DEFAULT_USER_SETTINGS)
            return {**DEFAULT_USER_SETTINGS, **json.loads(row["settings_json"])}

    def update_user_settings(self, user_id, settings_updates):
        now = utc_now_iso()
        current = self.get_user_settings(user_id)
        for key, value in settings_updates.items():
            if key in DEFAULT_USER_SETTINGS:
                current[key] = value
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO user_settings (user_id, settings_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    settings_json = excluded.settings_json,
                    updated_at = excluded.updated_at
                """,
                (user_id, json.dumps(current), now),
            )
            conn.execute("COMMIT")
        return current
