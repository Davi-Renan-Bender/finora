from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


class GoalNotFoundError(Exception):
    pass


class GoalPermissionError(Exception):
    pass


class GoalArchivedError(Exception):
    pass


class InsufficientGoalBalanceError(Exception):
    pass


class ContributionNotFoundError(Exception):
    pass


def _build_goal_response(
    row: dict[str, Any],
    *,
    saved_amount: Decimal,
    contributions_count: int,
) -> dict[str, Any]:
    target = Decimal(row["target_amount"]).quantize(_TWO_PLACES)
    saved = saved_amount.quantize(_TWO_PLACES)
    remaining = max(Decimal("0.00"), target - saved).quantize(_TWO_PLACES)
    raw_percent = ((saved * _HUNDRED) / target).quantize(_TWO_PLACES)
    progress_percent = min(_HUNDRED, max(Decimal("0.00"), raw_percent)).quantize(
        _TWO_PLACES
    )
    goal_status = "completed" if saved >= target else "in_progress"

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "family_id": row["family_id"],
        "name": row["name"],
        "target_amount": target,
        "target_date": row["target_date"],
        "is_archived": bool(row["is_archived"]),
        "saved_amount": saved,
        "remaining_amount": remaining,
        "progress_percent": progress_percent,
        "contributions_count": contributions_count,
        "status": goal_status,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _fetch_accessible_goal(
    cursor: Any,
    *,
    user_id: UUID,
    goal_id: UUID,
    for_update: bool = False,
    require_write: bool = False,
) -> dict[str, Any]:
    if for_update:
        cursor.execute(
            """
            SELECT id, user_id, family_id, name, target_amount, target_date,
                   is_archived, created_at, updated_at
            FROM goals
            WHERE id = %s
            FOR UPDATE
            """,
            (str(goal_id),),
        )
    else:
        cursor.execute(
            """
            SELECT id, user_id, family_id, name, target_amount, target_date,
                   is_archived, created_at, updated_at
            FROM goals
            WHERE id = %s
            """,
            (str(goal_id),),
        )
    row = cursor.fetchone()
    if row is None:
        raise GoalNotFoundError

    if row["family_id"] is not None:
        role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
        if role is None:
            raise GoalNotFoundError
        if require_write and str(row["user_id"]) != str(user_id) and role != "owner":
            raise GoalPermissionError
    elif str(row["user_id"]) != str(user_id):
        raise GoalNotFoundError

    return dict(row)


def _get_goal_stats(cursor: Any, goal_id: UUID) -> tuple[Decimal, int]:
    cursor.execute(
        """
        SELECT
            COALESCE(
                SUM(CASE WHEN type = 'deposit' THEN amount ELSE -amount END),
                0
            ) AS saved_amount,
            COUNT(*) AS contributions_count
        FROM goal_contributions
        WHERE goal_id = %s
        """,
        (str(goal_id),),
    )
    row = cursor.fetchone()
    saved = Decimal(row["saved_amount"]).quantize(_TWO_PLACES)
    count = int(row["contributions_count"])
    return saved, count


def _find_default_goal_category(cursor: Any) -> tuple[str | None, str]:
    cursor.execute(
        """
        SELECT id, name
        FROM categories
        WHERE is_system = TRUE AND LOWER(name) = 'outros'
        LIMIT 1
        """
    )
    row = cursor.fetchone()
    if row is None:
        return None, "Outros"
    return str(row["id"]), str(row["name"])


def create_goal(
    *,
    user_id: UUID,
    name: str,
    target_amount: Decimal,
    target_date: date | None = None,
    family_id: UUID | None = None,
) -> dict[str, Any]:
    quantized_target = target_amount.quantize(_TWO_PLACES)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        cursor.execute(
            """
            INSERT INTO goals (user_id, family_id, name, target_amount, target_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, user_id, family_id, name, target_amount, target_date,
                      is_archived, created_at, updated_at
            """,
            (
                str(user_id),
                str(family_id) if family_id is not None else None,
                name,
                quantized_target,
                target_date,
            ),
        )
        row = cursor.fetchone()

    if row is None:
        msg = "Falha inesperada ao criar meta."
        raise RuntimeError(msg)
    return _build_goal_response(
        dict(row),
        saved_amount=Decimal("0.00"),
        contributions_count=0,
    )


def list_goals(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    include_archived: bool = False,
) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT g.id, g.user_id, g.family_id, g.name, g.target_amount,
                       g.target_date, g.is_archived, g.created_at, g.updated_at,
                       COALESCE(
                           SUM(
                               CASE
                                   WHEN gc.type = 'deposit' THEN gc.amount
                                   WHEN gc.type = 'withdrawal' THEN -gc.amount
                                   ELSE 0
                               END
                           ),
                           0
                       ) AS saved_amount,
                       COUNT(gc.id) AS contributions_count
                FROM goals g
                LEFT JOIN goal_contributions gc ON gc.goal_id = g.id
                WHERE g.family_id = %s
                  AND (%s = TRUE OR g.is_archived = FALSE)
                GROUP BY g.id
                ORDER BY g.is_archived ASC, g.target_date ASC NULLS LAST, g.name ASC
                """,
                (str(family_id), include_archived),
            )
        else:
            cursor.execute(
                """
                SELECT g.id, g.user_id, g.family_id, g.name, g.target_amount,
                       g.target_date, g.is_archived, g.created_at, g.updated_at,
                       COALESCE(
                           SUM(
                               CASE
                                   WHEN gc.type = 'deposit' THEN gc.amount
                                   WHEN gc.type = 'withdrawal' THEN -gc.amount
                                   ELSE 0
                               END
                           ),
                           0
                       ) AS saved_amount,
                       COUNT(gc.id) AS contributions_count
                FROM goals g
                LEFT JOIN goal_contributions gc ON gc.goal_id = g.id
                WHERE g.user_id = %s
                  AND g.family_id IS NULL
                  AND (%s = TRUE OR g.is_archived = FALSE)
                GROUP BY g.id
                ORDER BY g.is_archived ASC, g.target_date ASC NULLS LAST, g.name ASC
                """,
                (str(user_id), include_archived),
            )
        rows = cursor.fetchall()

    items: list[dict[str, Any]] = []
    total_target = Decimal("0.00")
    total_saved = Decimal("0.00")

    for row in rows:
        item = _build_goal_response(
            dict(row),
            saved_amount=Decimal(row["saved_amount"]),
            contributions_count=int(row["contributions_count"]),
        )
        items.append(item)
        if not item["is_archived"]:
            total_target += item["target_amount"]
            total_saved += item["saved_amount"]

    return {
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "total_target": total_target.quantize(_TWO_PLACES),
        "total_saved": total_saved.quantize(_TWO_PLACES),
        "items": items,
    }


def get_goal_detail(*, user_id: UUID, goal_id: UUID) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        goal_row = _fetch_accessible_goal(cursor, user_id=user_id, goal_id=goal_id)
        saved_amount, count = _get_goal_stats(cursor, goal_id)
        cursor.execute(
            """
            SELECT id, goal_id, user_id, type, amount, note,
                   transaction_id, contributed_at, created_at
            FROM goal_contributions
            WHERE goal_id = %s
            ORDER BY contributed_at DESC, created_at DESC
            """,
            (str(goal_id),),
        )
        contrib_rows = cursor.fetchall()

    goal_data = _build_goal_response(
        goal_row,
        saved_amount=saved_amount,
        contributions_count=count,
    )
    goal_data["contributions"] = [dict(c) for c in contrib_rows]
    return goal_data


def update_goal(
    *,
    user_id: UUID,
    goal_id: UUID,
    updates: dict[str, Any],
    provided_fields: set[str],
) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        current = _fetch_accessible_goal(
            cursor,
            user_id=user_id,
            goal_id=goal_id,
            for_update=True,
            require_write=True,
        )

        new_name = (
            updates["name"]
            if "name" in provided_fields and updates["name"] is not None
            else str(current["name"])
        )
        new_target = (
            Decimal(updates["target_amount"]).quantize(_TWO_PLACES)
            if "target_amount" in provided_fields
            and updates["target_amount"] is not None
            else Decimal(current["target_amount"]).quantize(_TWO_PLACES)
        )
        new_target_date = (
            updates["target_date"]
            if "target_date" in provided_fields
            else current["target_date"]
        )
        new_archived = (
            bool(updates["is_archived"])
            if "is_archived" in provided_fields and updates["is_archived"] is not None
            else bool(current["is_archived"])
        )

        cursor.execute(
            """
            UPDATE goals
            SET name = %s,
                target_amount = %s,
                target_date = %s,
                is_archived = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id, user_id, family_id, name, target_amount, target_date,
                      is_archived, created_at, updated_at
            """,
            (new_name, new_target, new_target_date, new_archived, str(goal_id)),
        )
        updated = cursor.fetchone()
        saved_amount, count = _get_goal_stats(cursor, goal_id)

    if updated is None:
        raise GoalNotFoundError
    return _build_goal_response(
        dict(updated),
        saved_amount=saved_amount,
        contributions_count=count,
    )


def delete_goal(*, user_id: UUID, goal_id: UUID) -> str:
    with get_db_cursor() as cursor:
        _fetch_accessible_goal(
            cursor,
            user_id=user_id,
            goal_id=goal_id,
            for_update=True,
            require_write=True,
        )
        cursor.execute("SAVEPOINT sp_delete_goal")
        try:
            cursor.execute("DELETE FROM goals WHERE id = %s", (str(goal_id),))
            cursor.execute("RELEASE SAVEPOINT sp_delete_goal")
            return "deleted"
        except errors.ForeignKeyViolation:
            cursor.execute("ROLLBACK TO SAVEPOINT sp_delete_goal")
            cursor.execute(
                """
                UPDATE goals
                SET is_archived = TRUE, updated_at = NOW()
                WHERE id = %s
                """,
                (str(goal_id),),
            )
            return "archived"


def add_contribution(
    *,
    user_id: UUID,
    goal_id: UUID,
    contrib_type: str,
    amount: Decimal,
    note: str = "",
    contributed_at: datetime | None = None,
    sync_transaction: bool = True,
) -> dict[str, Any]:
    quantized_amount = amount.quantize(_TWO_PLACES)
    when = contributed_at if contributed_at is not None else datetime.now(UTC)

    with get_db_cursor() as cursor:
        goal_row = _fetch_accessible_goal(
            cursor,
            user_id=user_id,
            goal_id=goal_id,
            for_update=True,
            require_write=False,
        )
        if goal_row["is_archived"]:
            raise GoalArchivedError

        current_saved, current_count = _get_goal_stats(cursor, goal_id)
        if contrib_type == "withdrawal" and quantized_amount > current_saved:
            raise InsufficientGoalBalanceError

        transaction_id: str | None = None
        if sync_transaction:
            cat_id, cat_name = _find_default_goal_category(cursor)
            tx_type = "expense" if contrib_type == "deposit" else "income"
            prefix = (
                "Aporte na meta" if contrib_type == "deposit" else "Resgate da meta"
            )
            base_desc = f"{prefix}: {goal_row['name']}"
            full_desc = f"{base_desc} — {note}" if note else base_desc

            cursor.execute(
                """
                INSERT INTO transactions (
                    family_id, user_id, category_id, type, amount,
                    category, description, source, occurred_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'goal', %s)
                RETURNING id
                """,
                (
                    str(goal_row["family_id"])
                    if goal_row["family_id"] is not None
                    else None,
                    str(user_id),
                    cat_id,
                    tx_type,
                    quantized_amount,
                    cat_name,
                    full_desc[:255],
                    when,
                ),
            )
            tx_row = cursor.fetchone()
            transaction_id = str(tx_row["id"])

        cursor.execute(
            """
            INSERT INTO goal_contributions (
                goal_id, user_id, type, amount, note, transaction_id, contributed_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, goal_id, user_id, type, amount, note,
                      transaction_id, contributed_at, created_at
            """,
            (
                str(goal_id),
                str(user_id),
                contrib_type,
                quantized_amount,
                note,
                transaction_id,
                when,
            ),
        )
        contrib_row = cursor.fetchone()

        new_saved = (
            current_saved + quantized_amount
            if contrib_type == "deposit"
            else current_saved - quantized_amount
        )
        goal_summary = _build_goal_response(
            goal_row,
            saved_amount=new_saved,
            contributions_count=current_count + 1,
        )

    if contrib_row is None:
        msg = "Falha inesperada ao registrar movimentação na meta."
        raise RuntimeError(msg)

    return {
        "contribution": dict(contrib_row),
        "goal": goal_summary,
    }


def delete_contribution(
    *,
    user_id: UUID,
    goal_id: UUID,
    contribution_id: UUID,
) -> None:
    with get_db_cursor() as cursor:
        goal_row = _fetch_accessible_goal(
            cursor,
            user_id=user_id,
            goal_id=goal_id,
            for_update=True,
            require_write=False,
        )

        cursor.execute(
            """
            SELECT id, goal_id, user_id, type, amount, transaction_id
            FROM goal_contributions
            WHERE id = %s AND goal_id = %s
            FOR UPDATE
            """,
            (str(contribution_id), str(goal_id)),
        )
        contrib = cursor.fetchone()
        if contrib is None:
            raise ContributionNotFoundError

        is_contrib_author = str(contrib["user_id"]) == str(user_id)
        is_goal_owner = str(goal_row["user_id"]) == str(user_id)
        is_family_owner = False
        if goal_row["family_id"] is not None:
            role = get_member_role(cursor, UUID(str(goal_row["family_id"])), user_id)
            is_family_owner = role == "owner"

        if not (is_contrib_author or is_goal_owner or is_family_owner):
            raise GoalPermissionError

        if contrib["type"] == "deposit":
            current_saved, _ = _get_goal_stats(cursor, goal_id)
            if current_saved - Decimal(contrib["amount"]) < Decimal("0.00"):
                raise InsufficientGoalBalanceError

        cursor.execute(
            """
            DELETE FROM goal_contributions
            WHERE id = %s
            """,
            (str(contribution_id),),
        )

        if contrib["transaction_id"] is not None:
            cursor.execute(
                """
                DELETE FROM transactions
                WHERE id = %s AND source = 'goal'
                """,
                (str(contrib["transaction_id"]),),
            )