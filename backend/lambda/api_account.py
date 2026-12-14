"""
API Gateway handler for Profile & Settings:
  - GET /profile
  - PUT /profile
  - POST /profile/password
  - GET /settings
  - PUT /settings
"""

import logging
from pathlib import Path
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import get_auth_mode, hash_password, resolve_auth_context, verify_password
from shared.http import (
    extract_http_method,
    extract_raw_path,
    json_response,
    parse_json_body,
)
from shared.repository import (
    AuthenticationError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


LOGGER = logging.getLogger(__name__)


def lambda_handler(event, context, repository=None):
    """Manage user profile, local password updates, and persisted settings."""
    try:
        repo = repository if repository is not None else get_repository()
        auth_ctx = resolve_auth_context(event, repository=repo)
        user_id = auth_ctx["userId"]
        actor_label = auth_ctx.get("name") or auth_ctx.get("email") or user_id
        method = extract_http_method(event)
        raw_path = extract_raw_path(event)

        if raw_path.endswith("/settings"):
            if method == "GET":
                settings = repo.get_user_settings(user_id)
                return json_response(
                    200,
                    {
                        "settings": settings,
                        "configuration": {
                            "storageBackend": repo.backend_name,
                            "authMode": get_auth_mode(),
                            "currency": "INR",
                        },
                    },
                )

            if method in ("PUT", "PATCH"):
                body, parse_err = parse_json_body(event)
                if parse_err:
                    return json_response(400, {"error": parse_err})

                updates = {}
                if "density" in body:
                    if body["density"] not in ("comfortable", "compact"):
                        return json_response(
                            400, {"error": "density must be 'comfortable' or 'compact'"}
                        )
                    updates["density"] = body["density"]
                if "defaultOrderLimit" in body:
                    limit_val = body["defaultOrderLimit"]
                    if (
                        isinstance(limit_val, bool)
                        or not isinstance(limit_val, int)
                        or limit_val not in (10, 20, 50, 100)
                    ):
                        return json_response(
                            400, {"error": "defaultOrderLimit must be 10, 20, 50, or 100"}
                        )
                    updates["defaultOrderLimit"] = limit_val
                for bool_key in (
                    "autoPollWorkflows",
                    "notifyOnOrderCompleted",
                    "notifyOnOrderFailed",
                    "notifyOnLowStock",
                ):
                    if bool_key in body:
                        if not isinstance(body[bool_key], bool):
                            return json_response(
                                400, {"error": f"{bool_key} must be a boolean"}
                            )
                        updates[bool_key] = body[bool_key]

                updated_settings = repo.update_user_settings(user_id, updates)
                try:
                    repo.record_activity(
                        owner_id=user_id,
                        event_type="SETTINGS_UPDATED",
                        actor_id=user_id,
                        actor_label=actor_label,
                        summary="Updated application and notification preferences",
                        related_type="SETTINGS",
                        related_id=user_id,
                    )
                except Exception:  # noqa: BLE001
                    pass
                return json_response(200, {"settings": updated_settings})

            return json_response(405, {"error": "Method not allowed"})

        if method == "POST" and raw_path.endswith("/password"):
            if auth_ctx["authProvider"] == "cognito":
                return json_response(
                    400,
                    {
                        "error": "Password management is handled through Amazon Cognito in cognito mode."
                    },
                )
            if not auth_ctx["authenticated"]:
                return json_response(401, {"error": "Authentication required"})

            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})

            current_pw = body.get("currentPassword")
            new_pw = body.get("newPassword")
            if not isinstance(current_pw, str) or not isinstance(new_pw, str) or len(new_pw) < 8:
                return json_response(
                    400,
                    {"error": "currentPassword and newPassword (min 8 chars) are required"},
                )

            user_with_hash = repo.get_user_by_email(auth_ctx["email"])
            if not user_with_hash or not verify_password(
                current_pw, user_with_hash.get("passwordHash", "")
            ):
                return json_response(401, {"error": "Current password is incorrect"})

            repo.update_user_password(user_id, hash_password(new_pw))
            try:
                repo.record_activity(
                    owner_id=user_id,
                    event_type="PROFILE_UPDATED",
                    actor_id=user_id,
                    actor_label=actor_label,
                    summary="Updated account password",
                    related_type="ACCOUNT",
                    related_id=user_id,
                )
            except Exception:  # noqa: BLE001
                pass
            return json_response(200, {"passwordUpdated": True})

        if raw_path.endswith("/profile"):
            if method == "GET":
                profile = repo.get_user_by_id(user_id)
                if profile is None:
                    profile = {
                        "userId": user_id,
                        "name": auth_ctx.get("name") or "Workspace Operator",
                        "email": auth_ctx.get("email") or "",
                        "jobTitle": "",
                        "company": "",
                        "phone": "",
                        "authProvider": auth_ctx["authProvider"],
                    }
                return json_response(200, {"profile": profile})

            if method in ("PUT", "PATCH"):
                if not auth_ctx["authenticated"]:
                    return json_response(401, {"error": "Sign in to update profile information"})
                body, parse_err = parse_json_body(event)
                if parse_err:
                    return json_response(400, {"error": parse_err})
                if "name" in body and not is_non_empty_string(body["name"]):
                    return json_response(400, {"error": "Name cannot be empty"})

                updates = {}
                for field in ("name", "jobTitle", "company", "phone"):
                    if field in body and body[field] is not None:
                        if not isinstance(body[field], str):
                            return json_response(400, {"error": f"{field} must be text"})
                        updates[field] = body[field].strip()

                updated_profile = repo.update_user_profile(user_id, updates)
                if updated_profile is None:
                    return json_response(404, {"error": "Profile not found"})
                try:
                    repo.record_activity(
                        owner_id=user_id,
                        event_type="PROFILE_UPDATED",
                        actor_id=user_id,
                        actor_label=updated_profile["name"],
                        summary=f"Updated profile for {updated_profile['name']}",
                        related_type="ACCOUNT",
                        related_id=user_id,
                    )
                except Exception:  # noqa: BLE001
                    pass
                return json_response(200, {"profile": updated_profile})

        return json_response(405, {"error": "Method not allowed"})
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in account API")
        return json_response(503, {"error": "Account service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in account API")
        return json_response(500, {"error": "Internal server error"})
