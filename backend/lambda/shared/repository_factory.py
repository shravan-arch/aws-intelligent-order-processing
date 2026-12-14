"""
Explicit storage backend factory for OrderFlow Lambda handlers.

Selection rules:
  - ORDERFLOW_STORAGE_BACKEND="dynamodb" -> DynamoDBOrderRepository (fail-closed)
  - ORDERFLOW_STORAGE_BACKEND="sqlite"   -> SQLiteOrderRepository
  - ORDERFLOW_STORAGE_BACKEND="memory"   -> Process-local InMemoryOrderRepository
  - Unset:
      * Inside AWS Lambda (AWS_EXECUTION_ENV / AWS_LAMBDA_FUNCTION_NAME) -> "dynamodb"
      * Outside AWS Lambda (local tests/dev) -> "memory"
"""

import os
from pathlib import Path
import threading

from shared.local_repository import InMemoryOrderRepository, SQLiteOrderRepository
from shared.repository import RepositoryConfigurationError


_LOCK = threading.RLock()
_DEFAULT_MEMORY_REPO = None
_ACTIVE_OVERRIDE_REPO = None


def set_repository_override(repository):
    """Explicitly inject a repository instance (primarily for automated tests)."""
    global _ACTIVE_OVERRIDE_REPO
    with _LOCK:
        _ACTIVE_OVERRIDE_REPO = repository


def reset_local_repository():
    """Reset the default process-local InMemoryOrderRepository and clear overrides."""
    global _DEFAULT_MEMORY_REPO, _ACTIVE_OVERRIDE_REPO
    with _LOCK:
        _ACTIVE_OVERRIDE_REPO = None
        _DEFAULT_MEMORY_REPO = InMemoryOrderRepository()
        return _DEFAULT_MEMORY_REPO


def resolve_storage_backend():
    """Determine configured storage backend name without silent fallback."""
    explicit = os.environ.get("ORDERFLOW_STORAGE_BACKEND", "").strip().lower()
    if explicit:
        return explicit

    if os.environ.get("AWS_EXECUTION_ENV") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return "dynamodb"

    return "memory"


def get_repository():
    """Return the configured OrderFlowRepository instance."""
    global _DEFAULT_MEMORY_REPO
    with _LOCK:
        if _ACTIVE_OVERRIDE_REPO is not None:
            return _ACTIVE_OVERRIDE_REPO

        backend = resolve_storage_backend()

        if backend == "dynamodb":
            from shared.dynamodb_repository import (  # pylint: disable=import-outside-toplevel
                DynamoDBOrderRepository,
            )

            return DynamoDBOrderRepository()

        if backend == "sqlite":
            db_path = os.environ.get("ORDERFLOW_SQLITE_PATH")
            if not db_path:
                db_path = str(Path.cwd() / ".local" / "orderflow.db")
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            return SQLiteOrderRepository(db_path)

        if backend == "memory":
            if _DEFAULT_MEMORY_REPO is None:
                _DEFAULT_MEMORY_REPO = InMemoryOrderRepository()
            return _DEFAULT_MEMORY_REPO

        raise RepositoryConfigurationError(
            f"Unsupported ORDERFLOW_STORAGE_BACKEND: '{backend}'. "
            "Expected 'dynamodb', 'sqlite', or 'memory'."
        )
