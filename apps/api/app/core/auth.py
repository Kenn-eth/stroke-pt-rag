"""Supabase Auth integration.

Verifies Supabase JWT access tokens against the project JWKS and extracts
claims (role, site_id) injected by the custom access-token hook.

The RAG engine creates a user-scoped Supabase client from the verified token
for all clinician-facing reads, so RLS applies automatically. The service-role
key is used only for ingestion, publishing, eval, and admin operations.
"""

import time
from typing import Any

import httpx
from fastapi import HTTPException, status
from jose import jwt
from jose.exceptions import JWSError, ExpiredSignatureError, JWTClaimsError

from .config import get_settings

_settings = get_settings()

# In-memory JWKS cache with simple TTL
_jwks_cache: dict[str, Any] = {"keys": [], "fetched_at": 0}
_JWKS_TTL_SECONDS = 3600


def get_jwks_url() -> str:
    if _settings.supabase_jwks_url:
        return _settings.supabase_jwks_url
    return f"{_settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"


async def fetch_jwks() -> dict[str, Any]:
    now = time.time()
    if _jwks_cache["keys"] and (now - _jwks_cache["fetched_at"]) < _JWKS_TTL_SECONDS:
        return _jwks_cache
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(get_jwks_url())
        resp.raise_for_status()
        _jwks_cache.update(resp.json())
        _jwks_cache["fetched_at"] = now
        return _jwks_cache


async def get_signing_key(kid: str) -> str:
    jwks = await fetch_jwks()
    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            from jose.utils import base64url_decode
            import json

            # Build a PEM-formatted public key from JWK
            from jose.jwk import RSAKey
            rsa_key = RSAKey(key)
            return rsa_key.public_key()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to find appropriate signing key",
    )


async def verify_supabase_token(token: str) -> dict[str, Any]:
    """Verify a Supabase access token and return its claims.

    Raises HTTPException(401) on any verification failure.
    """
    try:
        unverified_header = jwt.get_unverified_header(token)
    except JWSError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token header",
        )

    kid = unverified_header.get("kid")
    if not kid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing kid",
        )

    public_key = await get_signing_key(kid)

    try:
        claims = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="authenticated",
            options={"verify_aud": True},
        )
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
        )
    except JWTClaimsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims",
        )
    except JWSError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature",
        )

    return claims


def extract_user_context(claims: dict[str, Any]) -> dict[str, Any]:
    """Extract role and site_id from verified Supabase JWT claims."""
    return {
        "user_id": claims.get("sub"),
        "email": claims.get("email"),
        "role": claims.get("role", "viewer"),
        "site_id": claims.get("site_id"),
    }
