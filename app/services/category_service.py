from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member

DEFAULT_SYSTEM_CATEGORIES: tuple[tuple[str, str, str, str], ...] = (
    ("Moradia", "expense", "#6366F1", "home"),
    ("Alimentação", "expense", "#F97316", "utensils"),
    ("Transporte", "expense", "#0EA5E9", "car"),
    ("Saúde", "expense", "#EF4444", "heart"),
    ("Vestuário", "expense", "#EC4899", "shirt"),
    ("Lazer", "expense", "#8B5CF6", "gamepad"),
    ("Educação", "expense", "#14B8A6", "book"),
    ("Assinaturas", "expense", "#F59E0B", "repeat"),
    ("Outros", "both", "#64748B", "tag"),
    ("Salário", "income", "#10B981", "wallet"),
    ("Extra", "income", "#22C55E", "sparkles"),
)


class CategoryAlreadyExistsError(Exception):
    pass


class CategoryNotFoundError(Exception):
    pass


class SystemCategoryProtectedError(Exception):
    pass


def seed_default_categories() -> int:
    with get_db_cursor() as cursor:
        for name, cat_type, color, icon in DEFAULT_SYSTEM_CATEGORIES:
            cursor.execute(
                """
                INSERT INTO categories (
                    user_id, family_id, name, type, color, icon, is_system
                )
                VALUES (NULL, NULL, %s, %s, %s, %s, TRUE)
                ON CONFLICT (LOWER(name), type) WHERE is_system = TRUE
                DO NOTHING
                """,
                (name, cat_type, color, icon),
            )
        cursor.execute(
            """
            SELECT COUNT(*) AS total
            FROM categories
            WHERE is_system = TRUE
            """
        )
        row = cursor.fetchone()
    return int(row["total"]) if row is not None else 0


def list_categories(
    user_id: UUID,
    family_id: UUID | None = None,
    category_type: str | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT id, user_id, family_id, name, type, color, icon,
                       is_system, is_active, created_at
                FROM categories
                WHERE (is_system = TRUE OR family_id = %s)
                  AND (%s OR is_active = TRUE)
                  AND (
                      %s::text IS NULL
                      OR type = %s
                      OR (%s <> 'both' AND type = 'both')
                  )
                ORDER BY is_system DESC, LOWER(name) ASC
                """,
                (
                    str(family_id),
                    include_inactive,
                    category_type,
                    category_type,
                    category_type,
                ),
            )
        else:
            cursor.execute(
                """
                SELECT id, user_id, family_id, name, type, color, icon,
                       is_system, is_active, created_at
                FROM categories
                WHERE (
                    is_system = TRUE
                    OR (user_id = %s AND family_id IS NULL)
                )
                  AND (%s OR is_active = TRUE)
                  AND (
                      %s::text IS NULL
                      OR type = %s
                      OR (%s <> 'both' AND type = 'both')
                  )
                ORDER BY is_system DESC, LOWER(name) ASC
                """,
                (
                    str(user_id),
                    include_inactive,
                    category_type,
                    category_type,
                    category_type,
                ),
            )
        rows = cursor.fetchall()
    return [dict(row) for row in rows]


def create_category(
    user_id: UUID,
    name: str,
    category_type: str,
    color: str,
    icon: str,
    family_id: UUID | None = None,
) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
        try:
            cursor.execute(
                """
                INSERT INTO categories (
                    user_id, family_id, name, type, color, icon, is_system
                )
                VALUES (%s, %s, %s, %s, %s, %s, FALSE)
                RETURNING id, user_id, family_id, name, type, color, icon,
                          is_system, is_active, created_at
                """,
                (
                    str(user_id),
                    str(family_id) if family_id is not None else None,
                    name,
                    category_type,
                    color,
                    icon,
                ),
            )
            row = cursor.fetchone()
        except errors.UniqueViolation as exc:
            raise CategoryAlreadyExistsError from exc

    if row is None:
        msg = "Falha inesperada ao criar categoria."
        raise RuntimeError(msg)
    return dict(row)


def _fetch_editable_category(
    cursor: Any,
    user_id: UUID,
    category_id: UUID,
) -> dict[str, Any]:
    cursor.execute(
        """
        SELECT id, user_id, family_id, name, type, color, icon,
               is_system, is_active, created_at
        FROM categories
        WHERE id = %s
        FOR UPDATE
        """,
        (str(category_id),),
    )
    row = cursor.fetchone()
    if row is None:
        raise CategoryNotFoundError

    if row["is_system"]:
        raise SystemCategoryProtectedError

    if row["family_id"] is not None:
        role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
        if role is None:
            raise CategoryNotFoundError
    elif str(row["user_id"]) != str(user_id):
        raise CategoryNotFoundError

    return dict(row)


def update_category(
    user_id: UUID,
    category_id: UUID,
    *,
    name: str | None,
    color: str | None,
    icon: str | None,
    is_active: bool | None,
) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        current = _fetch_editable_category(cursor, user_id, category_id)
        new_name = name if name is not None else current["name"]
        new_color = color if color is not None else current["color"]
        new_icon = icon if icon is not None else current["icon"]
        new_active = (
            is_active if is_active is not None else bool(current["is_active"])
        )

        try:
            cursor.execute(
                """
                UPDATE categories
                SET name = %s,
                    color = %s,
                    icon = %s,
                    is_active = %s
                WHERE id = %s
                RETURNING id, user_id, family_id, name, type, color, icon,
                          is_system, is_active, created_at
                """,
                (new_name, new_color, new_icon, new_active, str(category_id)),
            )
            updated = cursor.fetchone()
        except errors.UniqueViolation as exc:
            raise CategoryAlreadyExistsError from exc

    if updated is None:
        raise CategoryNotFoundError
    return dict(updated)


def delete_category(user_id: UUID, category_id: UUID) -> str:
    with get_db_cursor() as cursor:
        _fetch_editable_category(cursor, user_id, category_id)
        cursor.execute("SAVEPOINT sp_delete_category")
        try:
            cursor.execute(
                """
                DELETE FROM categories
                WHERE id = %s
                """,
                (str(category_id),),
            )
            cursor.execute("RELEASE SAVEPOINT sp_delete_category")
            return "deleted"
        except errors.ForeignKeyViolation:
            cursor.execute("ROLLBACK TO SAVEPOINT sp_delete_category")
            cursor.execute(
                """
                UPDATE categories
                SET is_active = FALSE
                WHERE id = %s
                """,
                (str(category_id),),
            )
            return "archived"