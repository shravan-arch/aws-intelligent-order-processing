"""
API Gateway handler for Authentication:
  - POST /auth/register
  - POST /auth/login
  - POST /auth/logout
  - GET /auth/me
"""

import logging
from pathlib import Path
import secrets
import sys

_LAMBDA_DIR = str(Path(__file__).resolve().parent)
if _LAMBDA_DIR not in sys.path:
    sys.path.insert(0, _LAMBDA_DIR)

from shared.auth import (
    extract_bearer_token,
    get_auth_mode,
    hash_password,
    resolve_auth_context,
    verify_password,
)
from shared.http import (
    extract_http_method,
    extract_raw_path,
    json_response,
    parse_json_body,
)
from shared.repository import (
    AuthenticationError,
    DuplicateUserError,
    RepositoryConfigurationError,
    RepositoryError,
)
from shared.repository_factory import get_repository
from shared.validation import is_non_empty_string


LOGGER = logging.getLogger(__name__)


def _is_valid_email(value):
    return isinstance(value, str) and "@" in value and "." in value.split("@")[-1] and len(value.strip()) >= 5


def lambda_handler(event, context, repository=None):
    """Handle local registration/login/logout and verified session inspection."""
    try:
        repo = repository if repository is not None else get_repository()
        method = extract_http_method(event)
        raw_path = extract_raw_path(event)
        auth_mode = get_auth_mode()

        if method == "GET" and raw_path.endswith("/me"):
            auth_ctx = resolve_auth_context(event, repository=repo, require_auth=True)
            user = repo.get_user_by_id(auth_ctx["userId"])
            if user is None:
                user = {
                    "userId": auth_ctx["userId"],
                    "name": auth_ctx.get("name") or "User",
                    "email": auth_ctx.get("email") or "",
                    "authProvider": auth_ctx["authProvider"],
                }
            return json_response(200, {"user": user, "authMode": auth_mode})

        if method == "POST" and raw_path.endswith("/logout"):
            token = extract_bearer_token(event)
            if token and auth_mode == "local":
                repo.delete_session(token)
            return json_response(200, {"loggedOut": True})

        if auth_mode == "cognito":
            return json_response(
                400,
                {
                    "error": "Registration and login are handled by Amazon Cognito in cognito mode."
                },
            )

        if method == "POST" and raw_path.endswith("/register"):
            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})

            name = body.get("name")
            email = body.get("email")
            password = body.get("password")
            remember = bool(body.get("remember", True))

            if not is_non_empty_string(name):
                return json_response(400, {"error": "Full name is required"})
            if not _is_valid_email(email):
                return json_response(400, {"error": "Valid email address is required"})
            if not isinstance(password, str) or len(password) < 8:
                return json_response(
                    400, {"error": "Password must be at least 8 characters long"}
                )

            pw_hash = hash_password(password)
            user = repo.create_user(name=name.strip(), email=email.strip().lower(), password_hash=pw_hash)
            token = secrets.token_urlsafe(32)
            ttl = 86400 * 7 if remember else 86400
            repo.create_session(user["userId"], token, ttl_seconds=ttl)

            try:
                repo.record_activity(
                    owner_id=user["userId"],
                    event_type="USER_REGISTERED",
                    actor_id=user["userId"],
                    actor_label=user["name"],
                    summary=f"Registered account {user['email']}",
                    related_type="ACCOUNT",
                    related_id=user["userId"],
                )
            except Exception:  # noqa: BLE001
                pass

            return json_response(
                201,
                {"token": token, "user": user, "authMode": "local"},
            )

        if method == "POST" and raw_path.endswith("/login"):
            body, parse_err = parse_json_body(event)
            if parse_err:
                return json_response(400, {"error": parse_err})

            email = body.get("email")
            password = body.get("password")
            remember = bool(body.get("remember", True))

            if not _is_valid_email(email) or not isinstance(password, str) or not password:
                return json_response(400, {"error": "Email and password are required"})

            stored = repo.get_user_by_email(email.strip().lower())
            if stored is None or not verify_password(password, stored.get("passwordHash", "")):
                return json_response(401, {"error": "Invalid email or password"})

            token = secrets.token_urlsafe(32)
            ttl = 86400 * 7 if remember else 86400
            repo.create_session(stored["userId"], token, ttl_seconds=ttl)
            user = repo.get_user_by_id(stored["userId"])

            try:
                repo.record_activity(
                    owner_id=user["userId"],
                    event_type="USER_LOGIN",
                    actor_id=user["userId"],
                    actor_label=user["name"],
                    summary=f"Signed in ({user['email']})",
                    related_type="ACCOUNT",
                    related_id=user["userId"],
                )
            except Exception:  # noqa: BLE001
                pass

            return json_response(
                200,
                {"token": token, "user": user, "authMode": "local"},
            )

        return json_response(405, {"error": "Method not allowed"})
    except AuthenticationError as exc:
        return json_response(401, {"error": str(exc)})
    except DuplicateUserError as exc:
        return json_response(409, {"error": str(exc)})
    except (RepositoryConfigurationError, RepositoryError):
        LOGGER.exception("Repository failure in auth API")
        return json_response(503, {"error": "Authentication service is unavailable"})
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error in auth API")
        return json_response(500, {"error": "Internal server error"})
