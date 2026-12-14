"""API Gateway handler for GET /activity."""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import resolve_auth_context
from shared.http import extract_query_params, json_response
from shared.repository import (
    AuthenticationError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None):
    """Retrieve owner-scoped audit activity events."""
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        owner_id = auth_ctx["userId"]

        query = extract_query_params(event)
        event_type = query.get("eventType")
        if event_type is not None:
            event_type = str(event_type).strip() or None

        limit = 100
        if "limit" in query and query["limit"] is not None:
            try:
                limit = int(query["limit"])
            except (TypeError, ValueError):
                return json_response(400, {"error": "limit must be an integer between 1 and 200"})
            if limit < 1 or limit > 200:
                return json_response(400, {"error": "limit must be an integer between 1 and 200"})

        events = repo.list_activity(owner_id=owner_id, event_type=event_type, limit=limit)
        return json_response(200, {"events": events, "count": len(events)})
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in activity API")
        return json_response(503, {"error": "Activity log service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in activity API")
        return json_response(500, {"error": "Internal server error"})
