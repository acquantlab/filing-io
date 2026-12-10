"""Accounts.

Supabase Auth (https://supabase.com/docs/guides/auth) signs users up and in: email and password, later Sign in with
Apple and Google, password reset, email confirmation. This server never sees a password. Every API request that
needs an account carries the user's access token (Authorization: Bearer …), a JWT that Supabase signs with its
private key; the server checks the signature with Supabase's public keys (JWKS), the audience, the issuer and the
expiry. The same token works from the website and from the iOS app.

Who is an administrator is decided here, from FILINGIO_ADMIN_IDS (Supabase user ids), never by the page or the app.
The plan comes from the token's app_metadata.plan, which only the server side of Supabase can set (a user can edit
their user_metadata, never their app_metadata).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import httpx
import jwt

from analyst import config

log = logging.getLogger("filingio.auth")

# Supabase's public keys by key id. Fetched again at most once a minute, when a token names a key not seen yet (a
# rotation) or once the set is an hour old; if Supabase does not answer, the keys already known keep working.
KEYS_TTL, REFETCH_GAP = 3600, 60
_keys: dict[str, object] = {}
_keys_at = _tried_at = 0.0
_keys_lock = threading.Lock()


@dataclass(frozen=True)
class User:
    id: str
    email: str
    plan: str
    admin: bool


def enabled() -> bool:
    return bool(config.SUPABASE_URL)


def _fetch_jwks() -> dict:
    r = httpx.get(f"{config.SUPABASE_URL}/auth/v1/.well-known/jwks.json", timeout=3, follow_redirects=False)
    r.raise_for_status()
    return r.json()


def _key(kid: str):
    """The public key with this id, or None."""
    global _keys, _keys_at, _tried_at
    with _keys_lock:
        now = time.time()
        stale = kid not in _keys or now - _keys_at > KEYS_TTL
        if stale and now - _tried_at > REFETCH_GAP:
            _tried_at = now
            try:
                _keys = {k.key_id: k.key for k in jwt.PyJWKSet.from_dict(_fetch_jwks()).keys if k.key_id}
                _keys_at = now
            except (httpx.HTTPError, ValueError, jwt.PyJWTError):
                log.warning("Supabase public keys unavailable")
        return _keys.get(kid)


def verify(token: str) -> Optional[User]:
    """The user a valid access token belongs to, else None."""
    if not enabled() or not token or len(token) > 8000:
        return None
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = _key(kid) if isinstance(kid, str) and len(kid) <= 100 else None
        if key is None:
            return None
        claims = jwt.decode(token, key, algorithms=["ES256", "RS256", "EdDSA"], audience="authenticated",
                            issuer=f"{config.SUPABASE_URL}/auth/v1", options={"require": ["exp", "sub", "aud", "iss"]})
    except jwt.PyJWTError:
        return None
    if claims.get("role") != "authenticated" or claims.get("is_anonymous"):
        return None
    sub = str(claims["sub"])
    meta = claims.get("app_metadata") if isinstance(claims.get("app_metadata"), dict) else {}
    plan = meta.get("plan") if meta.get("plan") in config.PLANS else "free"
    return User(id=sub, email=str(claims.get("email") or ""), plan=plan, admin=sub in config.ADMIN_IDS)


def from_header(value: str) -> Optional[User]:
    scheme, _, token = (value or "").partition(" ")
    return verify(token.strip()) if scheme.lower() == "bearer" else None
