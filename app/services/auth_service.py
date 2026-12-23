from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.config import get_settings
from app.core.database import get_db_cursor
from app.core.security import (
    hash_password,
    needs_rehash,
    verify_dummy_password,
    verify_password,
)


class EmailAlreadyExistsError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class AccountLockedError(Exception):
    pass


def register_user(full_name: str, email: str, password: str) -> dict[str, Any]:
    password_hash = hash_password(password)
    with get_db_cursor() as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO users (full_name, email, password_hash)
                VALUES (%s, %s, %s)
                RETURNING id, full_name, email, created_at
                """,
                (full_name, email.lower(), password_hash),
            )
            row = cursor.fetchone()
        except errors.UniqueViolation as exc:
            raise EmailAlreadyExistsError from exc

    if row is None:
        msg = "Falha inesperada ao registrar usuário."
        raise RuntimeError(msg)
    return dict(row)


def authenticate_user(email: str, password: str) -> dict[str, Any]:
    settings = get_settings()
    now = datetime.now(UTC)
    authenticated: dict[str, Any] | None = None
    failure_kind: str | None = None

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, full_name, email, password_hash, is_active,
                   failed_logins, locked_until, created_at
            FROM users
            WHERE LOWER(email) = %s
            FOR UPDATE
            """,
            (email.lower(),),
        )
        user = cursor.fetchone()

        if user is None or not user["is_active"]:
            verify_dummy_password(password)
            failure_kind = "invalid"
        elif user["locked_until"] is not None and user["locked_until"] > now:
            verify_dummy_password(password)
            failure_kind = "locked"
        elif not verify_password(password, user["password_hash"]):
            reset_counter = (
                user["locked_until"] is not None and user["locked_until"] <= now
            )
            attempts = 1 if reset_counter else user["failed_logins"] + 1
            locked_until = None
            if attempts >= settings.max_failed_logins:
                locked_until = now + timedelta(minutes=settings.lockout_minutes)
                failure_kind = "locked"
            else:
                failure_kind = "invalid"

            cursor.execute(
                """
                UPDATE users
                SET failed_logins = %s,
                    locked_until = %s,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (attempts, locked_until, user["id"]),
            )
        else:
            if needs_rehash(user["password_hash"]):
                cursor.execute(
                    """
                    UPDATE users
                    SET failed_logins = 0,
                        locked_until = NULL,
                        password_hash = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (hash_password(password), user["id"]),
                )
            elif user["failed_logins"] != 0 or user["locked_until"] is not None:
                cursor.execute(
                    """
                    UPDATE users
                    SET failed_logins = 0,
                        locked_until = NULL,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (user["id"],),
                )
            authenticated = {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "created_at": user["created_at"],
            }

    if failure_kind == "locked":
        raise AccountLockedError
    if failure_kind == "invalid" or authenticated is None:
        raise InvalidCredentialsError
    return authenticated


def get_active_user_by_id(user_id: UUID) -> dict[str, Any] | None:
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, full_name, email, created_at
            FROM users
            WHERE id = %s AND is_active = TRUE
            """,
            (str(user_id),),
        )
        row = cursor.fetchone()
    return dict(row) if row is not None else None