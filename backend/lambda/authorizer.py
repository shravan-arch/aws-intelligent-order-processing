"""
API Gateway HTTP API v2.0 Lambda Authorizer for OrderFlow local authentication.

Validates caller Bearer tokens against persisted sessions in AppDataTable
via shared/auth.py (`resolve_auth_context`) using simple boolean responses
(`EnableSimpleResponses: true`).

Authorizer Payload Format Version: 2.0
Response schema:
  {"isAuthorized": True, "context": {"userId": ..., "authProvider": "local", ...}}
  {"isAuthorized": False}
"""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.repository import (
    AuthenticationError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None):
    """
    Authorize incoming HTTP API v2.0 requests using OrderFlow local session tokens.

    Fails closed (`{"isAuthorized": False}`) whenever Bearer authentication is missing,
    malformed, expired, or when the backing storage cannot be verified.
    """
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo, require_auth=True)
        return {
            "isAuthorized": True,
            "context": {
                "userId": str(auth_ctx["userId"]),
                "email": str(auth_ctx.get("email") or ""),
                "name": str(auth_ctx.get("name") or ""),
                "authProvider": str(auth_ctx.get("authProvider") or "local"),
            },
        }
    except AuthenticationError:
        return {"isAuthorized": False}
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure during API Gateway authorization")
        return {"isAuthorized": False}
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error during API Gateway authorization")
        return {"isAuthorized": False}
