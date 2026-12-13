"""Authentication. Three modes, chosen by AUTH_MODE:

- dev:            no auth, fixed developer identity (local only; refused if ENGINE_MODE=agentcore).
- trusted-header: behind an OIDC auth proxy (oauth2-proxy / ALB OIDC) that verifies the user and
                  forwards a trusted identity header. Never expose the API around the proxy.
- jwt:            validate a bearer token (e.g. Entra ID) against the issuer's JWKS.
"""

from __future__ import annotations

from functools import lru_cache

import jwt
from fastapi import HTTPException, Request, status

from app.config import Settings, get_settings


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True)


def current_user(request: Request) -> str:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if settings.auth_mode == "dev":
        return "dev-user@example.com"

    if settings.auth_mode == "trusted-header":
        user = request.headers.get(settings.auth_user_header)
        if not user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing identity header")
        return user

    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = auth.split(" ", 1)[1]
    try:
        key = _jwks_client(settings.jwt_jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings.jwt_audience or None,
            issuer=settings.jwt_issuer or None,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {exc}") from exc
    return claims.get("preferred_username") or claims.get("email") or claims["sub"]
