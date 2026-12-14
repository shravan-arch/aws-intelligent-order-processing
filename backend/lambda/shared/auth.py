"""
Authentication and verified-identity helpers for OrderFlow.

Supports two explicit modes:
  - ORDERFLOW_AUTH_MODE="local": opaque server-persisted session tokens +
    PBKDF2-HMAC-SHA256 salted password hashes (development adapter; no homemade JWT).
  - ORDERFLOW_AUTH_MODE="cognito": extracts verified identity strictly from
    API Gateway HTTP API JWT authorizer claims (`requestContext.authorizer.jwt.claims`).

Never trusts client-supplied user IDs in request bodies or unverified headers.
"""

import hashlib
import hmac
import os
import secrets

from shared.repository import AuthenticationError


DEFAULT_OWNER_ID = "workspace-default"
PBKDF2_ITERATIONS = 120000


def get_auth_mode():
    """Return configured auth provider mode ('local' or 'cognito')."""
    mode = os.environ.get("ORDERFLOW_AUTH_MODE", "local").strip().lower()
    return mode if mode in ("local", "cognito") else "local"


def is_auth_required():
    """Return True when unauthenticated API requests must be rejected with 401."""
    return os.environ.get("ORDERFLOW_AUTH_REQUIRED", "false").strip().lower() == "true"


def hash_password(password):
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored_hash):
    """Constant-time verification of a password against a stored PBKDF2 hash."""
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(candidate, expected)


def extract_bearer_token(event):
    """Extract Bearer token from API Gateway event headers (case-insensitive)."""
    if not isinstance(event, dict):
        return None
    headers = event.get("headers")
    if not isinstance(headers, dict):
        return None
    auth_header = None
    for key, val in headers.items():
        if isinstance(key, str) and key.lower() == "authorization":
            auth_header = val
            break
    if not isinstance(auth_header, str):
        return None
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return parts[1].strip()


def resolve_auth_context(event, repository=None, require_auth=None):
    """
    Resolve verified caller identity from API Gateway JWT claims or local session token.

    Raises AuthenticationError when authentication is required and missing/invalid.
    """
    mode = get_auth_mode()
    enforced = is_auth_required() if require_auth is None else bool(require_auth)

    if mode == "cognito":
        claims = (
            (event or {})
            .get("requestContext", {})
            .get("authorizer", {})
            .get("jwt", {})
            .get("claims")
        )
        if isinstance(claims, dict) and isinstance(claims.get("sub"), str) and claims["sub"].strip():
            user_id = claims["sub"].strip()
            email = claims.get("email")
            name = claims.get("name") or claims.get("cognito:username") or email or user_id
            return {
                "authenticated": True,
                "userId": user_id,
                "email": email,
                "name": name,
                "authProvider": "cognito",
            }
        if enforced:
            raise AuthenticationError("Verified Cognito authentication is required")
        return {
            "authenticated": False,
            "userId": DEFAULT_OWNER_ID,
            "email": None,
            "name": None,
            "authProvider": "cognito",
        }

    # Local authentication mode using server-persisted opaque session tokens
    token = extract_bearer_token(event)
    if token and repository is not None:
        session = repository.get_session_by_token(token)
        if session is not None:
            user = repository.get_user_by_id(session["userId"])
            if user is not None:
                return {
                    "authenticated": True,
                    "userId": user["userId"],
                    "email": user["email"],
                    "name": user["name"],
                    "authProvider": "local",
                    "token": token,
                }

    if enforced:
        raise AuthenticationError("Authentication required. Please sign in.")

    return {
        "authenticated": False,
        "userId": DEFAULT_OWNER_ID,
        "email": None,
        "name": None,
        "authProvider": "local",
    }
