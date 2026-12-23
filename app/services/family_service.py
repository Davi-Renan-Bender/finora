import secrets
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.database import get_db_cursor

_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_INVITE_LENGTH = 10


class FamilyAccessDeniedError(Exception):
    pass


class FamilyOwnerRequiredError(Exception):
    pass


class FamilyNotFoundError(Exception):
    pass


class AlreadyFamilyMemberError(Exception):
    pass


class SoleOwnerCannotLeaveError(Exception):
    pass


def _generate_invite_code() -> str:
    return "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(_INVITE_LENGTH))


def get_member_role(cursor: Any, family_id: UUID, user_id: UUID) -> str | None:
    cursor.execute(
        """
        SELECT role
        FROM family_members
        WHERE family_id = %s AND user_id = %s
        """,
        (str(family_id), str(user_id)),
    )
    row = cursor.fetchone()
    return str(row["role"]) if row is not None else None


def require_family_member(cursor: Any, family_id: UUID, user_id: UUID) -> str:
    role = get_member_role(cursor, family_id, user_id)
    if role is None:
        raise FamilyAccessDeniedError
    return role


def _format_family_row(row: dict[str, Any]) -> dict[str, Any]:
    role = str(row["role"])
    return {
        "id": row["id"],
        "name": row["name"],
        "role": role,
        "invite_code": row["invite_code"] if role == "owner" else None,
        "members_count": int(row["members_count"]),
        "created_at": row["created_at"],
    }


def create_family(user_id: UUID, name: str) -> dict[str, Any]:
    for _ in range(5):
        invite_code = _generate_invite_code()
        try:
            with get_db_cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO families (name, invite_code)
                    VALUES (%s, %s)
                    RETURNING id, name, invite_code, created_at
                    """,
                    (name, invite_code),
                )
                family = cursor.fetchone()
                if family is None:
                    msg = "Falha inesperada ao criar família."
                    raise RuntimeError(msg)

                cursor.execute(
                    """
                    INSERT INTO family_members (family_id, user_id, role)
                    VALUES (%s, %s, 'owner')
                    """,
                    (str(family["id"]), str(user_id)),
                )
                return {
                    "id": family["id"],
                    "name": family["name"],
                    "role": "owner",
                    "invite_code": family["invite_code"],
                    "members_count": 1,
                    "created_at": family["created_at"],
                }
        except errors.UniqueViolation:
            continue

    msg = "Não foi possível gerar um código de convite único."
    raise RuntimeError(msg)


def list_user_families(user_id: UUID) -> list[dict[str, Any]]:
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                f.id,
                f.name,
                f.invite_code,
                f.created_at,
                fm.role,
                (
                    SELECT COUNT(*)
                    FROM family_members fm2
                    WHERE fm2.family_id = f.id
                ) AS members_count
            FROM families f
            INNER JOIN family_members fm ON fm.family_id = f.id
            WHERE fm.user_id = %s
            ORDER BY f.created_at ASC
            """,
            (str(user_id),),
        )
        rows = cursor.fetchall()
    return [_format_family_row(dict(row)) for row in rows]


def get_family_detail(family_id: UUID, user_id: UUID) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        role = require_family_member(cursor, family_id, user_id)
        cursor.execute(
            """
            SELECT id, name, invite_code, created_at
            FROM families
            WHERE id = %s
            """,
            (str(family_id),),
        )
        family = cursor.fetchone()
        if family is None:
            raise FamilyNotFoundError

        cursor.execute(
            """
            SELECT fm.user_id, u.full_name, fm.role, fm.joined_at
            FROM family_members fm
            INNER JOIN users u ON u.id = fm.user_id
            WHERE fm.family_id = %s
            ORDER BY fm.joined_at ASC
            """,
            (str(family_id),),
        )
        members = [dict(row) for row in cursor.fetchall()]

    return {
        "id": family["id"],
        "name": family["name"],
        "role": role,
        "invite_code": family["invite_code"] if role == "owner" else None,
        "members_count": len(members),
        "created_at": family["created_at"],
        "members": members,
    }


def join_family_by_code(user_id: UUID, invite_code: str) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, name, invite_code, created_at
            FROM families
            WHERE invite_code = %s
            """,
            (invite_code,),
        )
        family = cursor.fetchone()
        if family is None:
            raise FamilyNotFoundError

        try:
            cursor.execute(
                """
                INSERT INTO family_members (family_id, user_id, role)
                VALUES (%s, %s, 'member')
                """,
                (str(family["id"]), str(user_id)),
            )
        except errors.UniqueViolation as exc:
            raise AlreadyFamilyMemberError from exc

        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM family_members
            WHERE family_id = %s
            """,
            (str(family["id"]),),
        )
        count_row = cursor.fetchone()
        members_count = int(count_row["total"]) if count_row is not None else 1

    return {
        "id": family["id"],
        "name": family["name"],
        "role": "member",
        "invite_code": None,
        "members_count": members_count,
        "created_at": family["created_at"],
    }


def rotate_invite_code(family_id: UUID, user_id: UUID) -> dict[str, Any]:
    for _ in range(5):
        new_code = _generate_invite_code()
        try:
            with get_db_cursor() as cursor:
                role = require_family_member(cursor, family_id, user_id)
                if role != "owner":
                    raise FamilyOwnerRequiredError

                cursor.execute(
                    """
                    UPDATE families
                    SET invite_code = %s
                    WHERE id = %s
                    RETURNING id, name, invite_code, created_at
                    """,
                    (new_code, str(family_id)),
                )
                family = cursor.fetchone()
                if family is None:
                    raise FamilyNotFoundError

                cursor.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM family_members
                    WHERE family_id = %s
                    """,
                    (str(family_id),),
                )
                count_row = cursor.fetchone()
                members_count = (
                    int(count_row["total"]) if count_row is not None else 1
                )

                return {
                    "id": family["id"],
                    "name": family["name"],
                    "role": "owner",
                    "invite_code": family["invite_code"],
                    "members_count": members_count,
                    "created_at": family["created_at"],
                }
        except errors.UniqueViolation:
            continue

    msg = "Não foi possível rotacionar o código de convite."
    raise RuntimeError(msg)


def leave_family(family_id: UUID, user_id: UUID) -> None:
    with get_db_cursor() as cursor:
        role = require_family_member(cursor, family_id, user_id)

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_members,
                COUNT(*) FILTER (WHERE role = 'owner') AS total_owners
            FROM family_members
            WHERE family_id = %s
            """,
            (str(family_id),),
        )
        stats = cursor.fetchone()
        total_members = int(stats["total_members"]) if stats is not None else 0
        total_owners = int(stats["total_owners"]) if stats is not None else 0

        if role == "owner" and total_owners <= 1 and total_members > 1:
            raise SoleOwnerCannotLeaveError

        cursor.execute(
            """
            DELETE FROM family_members
            WHERE family_id = %s AND user_id = %s
            """,
            (str(family_id), str(user_id)),
        )