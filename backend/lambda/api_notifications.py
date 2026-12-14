"""
API Gateway handler for Notifications:
  - GET /notifications
  - POST /notifications/{notificationId}/read
  - POST /notifications/read-all
"""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.http import (
    extract_http_method,
    extract_path_param,
    extract_query_params,
    extract_raw_path,
    json_response,
)
from shared.repository import (
    AuthenticationError,
    NotificationNotFoundError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None):
    """List owner-scoped notifications and mark individual or all notifications read."""
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]

        method = extract_http_method(event)
        raw_path = extract_raw_path(event)
        notification_id = extract_path_param(event, "notificationId")

        if method == "POST" and raw_path.endswith("/read-all"):
            updated = repo.mark_all_notifications_read(owner_id=owner_id)
            return json_response(200, {"updated": updated, "unreadCount": 0})

        if method == "POST" and notification_id and raw_path.endswith("/read"):
            updated = repo.mark_notification_read(notification_id, owner_id=owner_id)
            return json_response(200, {"notification": updated})

        if method == "GET":
            query = extract_query_params(event)
            unread_only = str(query.get("unreadOnly", "")).lower() == "true"
            limit = 50
            if "limit" in query and query["limit"] is not None:
                try:
                    limit = int(query["limit"])
                except (TypeError, ValueError):
                    return json_response(400, {"error": "limit must be an integer between 1 and 100"})
                if limit < 1 or limit > 100:
                    return json_response(400, {"error": "limit must be an integer between 1 and 100"})

            data = repo.list_notifications(
                owner_id=owner_id, unread_only=unread_only, limit=limit
            )
            return json_response(200, data)

        return json_response(405, {"error": "Method not allowed"})
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except NotificationNotFoundError as exc:
        return json_response(404, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in notifications API")
        return json_response(503, {"error": "Notifications service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in notifications API")
        return json_response(500, {"error": "Internal server error"})
