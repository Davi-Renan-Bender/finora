import hmac
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)
from fastapi import Response

from app.core.config import get_settings

_password_hasher = PasswordHasher()


@lru_cache(maxsize=1)
def _get_dummy_hash() -> str:
    return _password_hasher.hash(secrets.token_urlsafe(32))


def hash_password(plain: str) -> str:
    return _password_hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _password_hasher.verify(hashed, plain)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(plain: str) -> None:
    verify_password(plain, _get_dummy_hash())


def needs_rehash(hashed: str) -> bool:
    return _password_hasher.check_needs_rehash(hashed)


def create_access_jwt(user_id: UUID | str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_hex(16),
        "kind": "access",
    }
    return jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_jwt(encoded: str) -> UUID | None:
    settings = get_settings()
    try:
        payload = jwt.decode(
            encoded,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "iat", "exp", "jti", "kind"]},
        )
    except jwt.InvalidTokenError:
        return None

    if payload.get("kind") != "access":
        return None

    try:
        return UUID(str(payload["sub"]))
    except (ValueError, TypeError, KeyError):
        return None


def generate_csrf_value() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf_match(cookie_val: str | None, header_val: str | None) -> bool:
    if not cookie_val or not header_val:
        return False
    return hmac.compare_digest(cookie_val, header_val)


def set_auth_cookies(response: Response, user_id: UUID | str) -> None:
    settings = get_settings()
    max_age = settings.jwt_expire_minutes * 60
    encoded = create_access_jwt(user_id)
    csrf_value = generate_csrf_value()

    response.set_cookie(
        key=settings.session_cookie_name,
        value=encoded,
        max_age=max_age,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_value,
        max_age=max_age,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )