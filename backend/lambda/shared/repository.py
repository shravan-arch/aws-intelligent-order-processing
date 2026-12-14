"""
Persistence abstraction, domain exceptions, and shared utilities for OrderFlow.

Business logic inside Lambda handlers interacts exclusively with the
OrderFlowRepository interface so production DynamoDB access and local test
adapters remain cleanly separated.
"""

import base64
from abc import ABC, abstractmethod
from datetime import datetime, timezone
import hashlib
import json


class RepositoryError(Exception):
    """Base exception for repository/persistence failures."""


class InvalidPaginationTokenError(RepositoryError):
    """Raised when a caller-supplied pagination token is malformed."""


class RepositoryConfigurationError(RepositoryError):
    """Raised when a configured storage backend is misconfigured or unavailable."""


class TransientStorageError(RepositoryError):
    """Raised on transient storage failures eligible for workflow retry."""


class AuthenticationError(RepositoryError):
    """Raised when authentication is missing, expired, or invalid."""


class DuplicateOrderError(RepositoryError):
    """Raised when attempting to create an orderId that already exists."""


class DuplicateUserError(RepositoryError):
    """Raised when attempting to register an email that already exists."""


class IdempotencyConflictError(RepositoryError):
    """Raised when an idempotency key is reused with a conflicting payload or state."""


class InsufficientStockError(RepositoryError):
    """Raised when one or more items lack sufficient available stock."""

    def __init__(self, unavailable_items, checked_items):
        super().__init__(f"Insufficient stock for: {', '.join(unavailable_items)}")
        self.unavailable_items = unavailable_items
        self.checked_items = checked_items


class OrderNotFoundError(RepositoryError):
    """Raised when an expected order record does not exist."""


class ProductNotFoundError(RepositoryError):
    """Raised when an expected catalog product does not exist."""


class CustomerNotFoundError(RepositoryError):
    """Raised when an expected customer record does not exist."""


class NotificationNotFoundError(RepositoryError):
    """Raised when an expected notification record does not exist."""


def utc_now_iso():
    """Return current UTC timestamp in ISO-8601 format with Z suffix."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def compute_request_hash(payload):
    """Compute a deterministic SHA-256 hex digest for canonical JSON payloads."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def encode_pagination_token(payload):
    """Encode a pagination cursor dict into an opaque URL-safe string."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_pagination_token(token):
    """Decode an opaque pagination token or raise InvalidPaginationTokenError."""
    if not isinstance(token, str) or not token.strip():
        raise InvalidPaginationTokenError("Invalid pagination token")
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidPaginationTokenError("Malformed pagination token") from exc
    if not isinstance(parsed, dict):
        raise InvalidPaginationTokenError("Malformed pagination token")
    return parsed


class OrderFlowRepository(ABC):
    """Abstract persistence contract for Orders, Inventory, Payments, Customers, and Operations."""

    backend_name = "abstract"

    @abstractmethod
    def create_order_idempotent(self, order_record, request_hash):
        """Persist a new order record idempotently."""

    @abstractmethod
    def get_order(self, order_id, owner_id=None):
        """Fetch an order record by orderId (optionally owner-scoped), or None."""

    @abstractmethod
    def list_orders(self, status=None, limit=50, owner_id=None):
        """List persisted order records, optionally filtered by status and owner_id."""

    def list_orders_page(self, status=None, limit=50, next_token=None, owner_id=None):
        """Return a paginated slice of persisted orders: {'orders': [...], 'nextToken': str|None}."""
        if next_token is not None:
            cursor = decode_pagination_token(next_token)
            offset = cursor.get("offset", 0)
            if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
                raise InvalidPaginationTokenError("Invalid pagination offset")
        else:
            offset = 0
        all_items = self.list_orders(status=status, limit=offset + limit + 1, owner_id=owner_id)
        page_items = all_items[offset : offset + limit]
        has_more = len(all_items) > offset + limit
        return {
            "orders": page_items,
            "nextToken": encode_pagination_token({"offset": offset + limit}) if has_more else None,
        }

    @abstractmethod
    def save_execution_metadata(self, order_id, execution_arn):
        """Persist workflow executionArn metadata associated with order_id."""

    @abstractmethod
    def get_execution_metadata(self, order_id):
        """Return stored workflow execution metadata for order_id, or None."""

    @abstractmethod
    def update_order_status(self, order_id, status, details=None):
        """Update an existing order's status, updatedAt timestamp, and status history."""

    @abstractmethod
    def check_availability(self, aggregated_items):
        """Check current available stock without mutating inventory."""

    @abstractmethod
    def reserve_inventory(self, order_id, aggregated_items):
        """Atomically reserve inventory for order_id with idempotency protection."""

    @abstractmethod
    def release_inventory(self, order_id, reason="COMPENSATION"):
        """Atomically release previously reserved inventory at most once."""

    @abstractmethod
    def get_inventory(self, product_ids=None):
        """Return a mapping of productId -> {availableStock, reservedStock, updatedAt?}."""

    def ensure_catalog_inventory(self, product_ids=None):
        """Idempotently ensure default catalog inventory rows exist without overwriting stock."""
        targets = list(product_ids) if product_ids is not None else []
        return {"seeded": [], "skipped": targets}

    @abstractmethod
    def adjust_inventory_stock(self, product_id, delta, reason, actor_id, owner_id="workspace-default"):
        """Atomically adjust available stock by delta and record a stock movement."""

    @abstractmethod
    def list_stock_movements(self, product_id=None, limit=50):
        """Return persisted inventory movement records newest-first."""

    @abstractmethod
    def process_payment_idempotent(self, order_id, amount, currency, request_hash, evaluator):
        """Persist and return an idempotent payment transaction for order_id."""

    @abstractmethod
    def get_payment_by_order(self, order_id):
        """Return the stored payment transaction record for order_id, or None."""

    @abstractmethod
    def list_customers(self, owner_id="workspace-default"):
        """List customers owned by owner_id with aggregated order metrics."""

    @abstractmethod
    def get_customer(self, customer_id, owner_id="workspace-default"):
        """Return customer details + their persisted orders, or None."""

    @abstractmethod
    def upsert_customer(self, customer_data, owner_id="workspace-default", create_only=False):
        """Create or update a customer record owned by owner_id."""

    @abstractmethod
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
        """Persist an operational notification for owner_id."""

    @abstractmethod
    def list_notifications(self, owner_id="workspace-default", unread_only=False, limit=50):
        """Return {'notifications': [...], 'unreadCount': int}."""

    @abstractmethod
    def mark_notification_read(self, notification_id, owner_id="workspace-default"):
        """Mark a single notification as read."""

    @abstractmethod
    def mark_all_notifications_read(self, owner_id="workspace-default"):
        """Mark all notifications for owner_id as read."""

    @abstractmethod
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
        """Persist an audit activity log event."""

    @abstractmethod
    def list_activity(self, owner_id="workspace-default", event_type=None, limit=100):
        """List persisted audit activity events newest-first."""

    @abstractmethod
    def create_user(self, name, email, password_hash):
        """Create a new local user with default profile and settings."""

    @abstractmethod
    def get_user_by_email(self, email):
        """Fetch user record by normalized email, or None."""

    @abstractmethod
    def get_user_by_id(self, user_id):
        """Fetch user record by userId, or None."""

    @abstractmethod
    def update_user_profile(self, user_id, updates):
        """Update editable profile fields for user_id."""

    @abstractmethod
    def update_user_password(self, user_id, new_password_hash):
        """Update stored password hash for user_id."""

    @abstractmethod
    def create_session(self, user_id, token, ttl_seconds=86400):
        """Create a local session token record."""

    @abstractmethod
    def get_session_by_token(self, token):
        """Return active session record for token, or None if missing/expired."""

    @abstractmethod
    def delete_session(self, token):
        """Revoke a local session token."""

    @abstractmethod
    def get_user_settings(self, user_id):
        """Return persisted preferences for user_id."""

    @abstractmethod
    def update_user_settings(self, user_id, settings_updates):
        """Persist updated preferences for user_id."""
