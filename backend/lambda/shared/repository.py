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


class DuplicateOrderError(RepositoryError):
    """Raised when attempting to create an orderId that already exists."""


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
    """Abstract persistence contract for Orders, Inventory, Payments, and Idempotency."""

    backend_name = "abstract"

    @abstractmethod
    def create_order_idempotent(self, order_record, request_hash):
        """
        Persist a new order record idempotently.

        Returns a dict:
        {
            "outcome": "CREATED" | "DUPLICATE_ORDER" | "IDEMPOTENCY_CONFLICT",
            "order": <stored order dict>,
        }
        """

    @abstractmethod
    def get_order(self, order_id):
        """Fetch an order record by orderId, or return None if not found."""

    @abstractmethod
    def list_orders(self, status=None, limit=50):
        """List persisted order records, optionally filtered by status."""

    def list_orders_page(self, status=None, limit=50, next_token=None):
        """
        Return a paginated slice of persisted orders: {'orders': [...], 'nextToken': str|None}.
        """
        if next_token is not None:
            cursor = decode_pagination_token(next_token)
            offset = cursor.get("offset", 0)
            if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
                raise InvalidPaginationTokenError("Invalid pagination offset")
        else:
            offset = 0
        all_items = self.list_orders(status=status, limit=offset + limit + 1)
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
        """
        Update an existing order's status, updatedAt timestamp, and status history.

        Raises OrderNotFoundError if the order does not exist.
        """

    @abstractmethod
    def check_availability(self, aggregated_items):
        """
        Check current available stock without mutating inventory.

        Returns {"available": bool, "unavailableItems": [...], "checkedItems": [...]}.
        """

    @abstractmethod
    def reserve_inventory(self, order_id, aggregated_items):
        """
        Atomically reserve inventory for order_id with idempotency protection.

        Returns {
            "outcome": "RESERVED" | "ALREADY_RESERVED",
            "checkedItems": [...],
        }.
        Raises InsufficientStockError if stock is insufficient.
        Raises IdempotencyConflictError if the reservation was already released or
        requested with different items.
        """

    @abstractmethod
    def release_inventory(self, order_id, reason="COMPENSATION"):
        """
        Atomically release previously reserved inventory at most once.

        Returns {
            "outcome": "RELEASED" | "ALREADY_RELEASED" | "NO_RESERVATION",
            "releasedItems": [...],
        }.
        """

    @abstractmethod
    def get_inventory(self, product_ids=None):
        """Return a mapping of productId -> {availableStock, reservedStock}."""

    @abstractmethod
    def process_payment_idempotent(self, order_id, amount, currency, request_hash, evaluator):
        """
        Persist and return an idempotent payment transaction for order_id.

        `evaluator(order_id, amount)` is called only when no prior payment record
        exists for `order_id`, returning (status, reason).
        Raises IdempotencyConflictError if `order_id` was already processed with a
        different payment amount/currency.
        """

    @abstractmethod
    def get_payment_by_order(self, order_id):
        """Return the stored payment transaction record for order_id, or None."""
