"""
security.py

Optional shared-key protection for the API.
"""

import secrets

from fastapi import Header, HTTPException, Request

from app.core.config import settings

PUBLIC_PATHS = {"/health"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def require_access_key(
    request: Request, x_access_key: str | None = Header(default=None)
) -> None:
    """Reject the request unless it carries the configured access key."""
    if not settings.access_key or request.url.path in PUBLIC_PATHS:
        return
    supplied = (x_access_key or "").encode()
    if not secrets.compare_digest(supplied, settings.access_key.encode()):
        raise HTTPException(status_code=401, detail="ACCESS KEY REQUIRED")


def check_bind_is_safe(host: str) -> None:
    """Refuse to expose stored documents to the network without a key."""
    if host not in LOOPBACK_HOSTS and not settings.access_key:
        raise SystemExit(
            f"Refusing to listen on {host} without an access key: anyone who can "
            "reach this computer could read every document. Set "
            "DOSSIER_ACCESS_KEY, or use API_HOST=127.0.0.1."
        )
