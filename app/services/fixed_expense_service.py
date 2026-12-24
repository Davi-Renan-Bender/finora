from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.brazil_calendar import (
    build_occurred_at_for_month,
    clamp_date,
    format_reference_month,
    parse_reference_month,
)
from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member

_TWO_PLACES = Decimal("0.01")


class FixedExpenseNotFoundError(Exception):
    pass


class FixedExpensePermissionError(Exception):
    pass


class FixedExpenseCategoryError(Exception):
    pass


class FixedExpensePaymentStateError(Exception):
    pass


def _validate_expense_category(
    cursor: Any,
    *,
    user_id: UUID,
    family_id: UUID | None,
    category_id: UUID | None,
) -> tuple[str | None, str]:
    if category_id is None:
        return None, "Outros"

    cursor.execute(
        """
        SELECT id, user_id, family_id, name, type, is_system, is_active
        FROM categories
        WHERE id = %s
        """,
        (str(category_id),),
    )
    row = cursor.fetchone()
    if row is None or not row["is_active"]:
        msg = "Categoria não encontrada ou inativa."
        raise FixedExpenseCategoryError(msg)

    if not row["is_system"]:
        if family_id is not None:
            if row["family_id"] is None or str(row["family_id"]) != str(family_id):
                msg = "Categoria não pertence a esta família."
                raise FixedExpenseCategoryError(msg)
        elif row["family_id"] is not None or str(row["user_id"]) != str(user_id):
            msg = "Categoria não disponível para despesas pessoais."
            raise FixedExpenseCategoryError(msg)

    if row["type"] not in ("expense", "both"):
        msg = "A categoria da despesa fixa deve ser do tipo despesa ou ambos."
        raise FixedExpenseCategoryError(msg)

    return str(row["id"]), str(row["name"])


def _fetch_accessible_fixed_expense(
    cursor: Any,
    user_id: UUID,
    fixed_expense_id: UUID,
    *,
    for_update: bool = False,
    require_write: bool = False,
) -> dict[str, Any]:
    if for_update:
        cursor.execute(
            """
            SELECT fe.id, fe.user_id, fe.family_id, fe.category_id,
                   fe.name, fe.estimated_amount, fe.due_day, fe.is_active,
                   COALESCE(c.name, 'Outros') AS category_name
            FROM fixed_expenses fe
            LEFT JOIN categories c ON c.id = fe.category_id
            WHERE fe.id = %s
            FOR UPDATE OF fe
            """,
            (str(fixed_expense_id),),
        )
    else:
        cursor.execute(
            """
            SELECT fe.id, fe.user_id, fe.family_id, fe.category_id,
                   fe.name, fe.estimated_amount, fe.due_day, fe.is_active,
                   COALESCE(c.name, 'Outros') AS category_name
            FROM fixed_expenses fe
            LEFT JOIN categories c ON c.id = fe.category_id
            WHERE fe.id = %s
            """,
            (str(fixed_expense_id),),
        )
    row = cursor.fetchone()
    if row is None:
        raise FixedExpenseNotFoundError

    if row["family_id"] is not None:
        role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
        if role is None:
            raise FixedExpenseNotFoundError
        if require_write and str(row["user_id"]) != str(user_id) and role != "owner":
            raise FixedExpensePermissionError
    elif str(row["user_id"]) != str(user_id):
        raise FixedExpenseNotFoundError

    return dict(row)


def _format_checklist_item(
    row: dict[str, Any],
    ref_month: Any,
) -> dict[str, Any]:
    status_val = str(row["payment_status"]) if row.get("payment_status") else "pending"
    paid_amount = (
        Decimal(row["paid_amount"]).quantize(_TWO_PLACES)
        if row.get("paid_amount") is not None
        else None
    )
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "family_id": row["family_id"],
        "category_id": row["category_id"],
        "category_name": str(row["category_name"]),
        "name": str(row["name"]),
        "estimated_amount": Decimal(row["estimated_amount"]).quantize(_TWO_PLACES),
        "due_day": int(row["due_day"]),
        "due_date": clamp_date(ref_month.year, ref_month.month, int(row["due_day"])),
        "is_active": bool(row["is_active"]),
        "status": status_val,
        "paid_amount": paid_amount,
        "paid_at": row.get("paid_at"),
        "transaction_id": row.get("transaction_id"),
    }


def create_fixed_expense(
    *,
    user_id: UUID,
    name: str,
    estimated_amount: Decimal,
    due_day: int,
    family_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[str, Any]:
    amount = estimated_amount.quantize(_TWO_PLACES)
    ref_month = parse_reference_month(None)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        resolved_cat_id, cat_name = _validate_expense_category(
            cursor,
            user_id=user_id,
            family_id=family_id,
            category_id=category_id,
        )

        cursor.execute(
            """
            INSERT INTO fixed_expenses (
                user_id, family_id, category_id, name, estimated_amount, due_day
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, user_id, family_id, category_id,
                      name, estimated_amount, due_day, is_active
            """,
            (
                str(user_id),
                str(family_id) if family_id is not None else None,
                resolved_cat_id,
                name,
                amount,
                due_day,
            ),
        )
        row = cursor.fetchone()

    if row is None:
        msg = "Falha inesperada ao criar despesa fixa."
        raise RuntimeError(msg)

    item = dict(row)
    item["category_name"] = cat_name
    return _format_checklist_item(item, ref_month)


def list_fixed_expenses_checklist(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
    include_inactive: bool = False,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT fe.id, fe.user_id, fe.family_id, fe.category_id,
                       COALESCE(c.name, 'Outros') AS category_name,
                       fe.name, fe.estimated_amount, fe.due_day, fe.is_active,
                       COALESCE(fep.status, 'pending') AS payment_status,
                       fep.paid_amount, fep.paid_at, fep.transaction_id
                FROM fixed_expenses fe
                LEFT JOIN categories c ON c.id = fe.category_id
                LEFT JOIN fixed_expense_payments fep
                  ON fep.fixed_expense_id = fe.id
                 AND fep.reference_month = %s
                WHERE fe.family_id = %s
                  AND (%s OR fe.is_active = TRUE)
                ORDER BY fe.due_day ASC, LOWER(fe.name) ASC
                """,
                (ref_month, str(family_id), include_inactive),
            )
        else:
            cursor.execute(
                """
                SELECT fe.id, fe.user_id, fe.family_id, fe.category_id,
                       COALESCE(c.name, 'Outros') AS category_name,
                       fe.name, fe.estimated_amount, fe.due_day, fe.is_active,
                       COALESCE(fep.status, 'pending') AS payment_status,
                       fep.paid_amount, fep.paid_at, fep.transaction_id
                FROM fixed_expenses fe
                LEFT JOIN categories c ON c.id = fe.category_id
                LEFT JOIN fixed_expense_payments fep
                  ON fep.fixed_expense_id = fe.id
                 AND fep.reference_month = %s
                WHERE fe.user_id = %s AND fe.family_id IS NULL
                  AND (%s OR fe.is_active = TRUE)
                ORDER BY fe.due_day ASC, LOWER(fe.name) ASC
                """,
                (ref_month, str(user_id), include_inactive),
            )
        rows = cursor.fetchall()

    items = [_format_checklist_item(dict(row), ref_month) for row in rows]
    total_estimated = Decimal("0.00")
    total_paid = Decimal("0.00")
    total_pending = Decimal("0.00")
    paid_count = 0
    pending_count = 0

    for item in items:
        if not item["is_active"] and item["status"] != "paid":
            continue
        total_estimated += item["estimated_amount"]
        if item["status"] == "paid" and item["paid_amount"] is not None:
            total_paid += item["paid_amount"]
            paid_count += 1
        else:
            total_pending += item["estimated_amount"]
            pending_count += 1

    return {
        "month": month_label,
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "total_estimated": total_estimated.quantize(_TWO_PLACES),
        "total_paid": total_paid.quantize(_TWO_PLACES),
        "total_pending": total_pending.quantize(_TWO_PLACES),
        "paid_count": paid_count,
        "pending_count": pending_count,
        "items": items,
    }


def update_fixed_expense(
    *,
    user_id: UUID,
    fixed_expense_id: UUID,
    updates: dict[str, Any],
    provided_fields: set[str],
) -> dict[str, Any]:
    ref_month = parse_reference_month(None)

    with get_db_cursor() as cursor:
        current = _fetch_accessible_fixed_expense(
            cursor,
            user_id,
            fixed_expense_id,
            for_update=True,
            require_write=True,
        )
        new_name = (
            updates["name"]
            if "name" in provided_fields and updates["name"] is not None
            else str(current["name"])
        )
        new_amount = (
            Decimal(updates["estimated_amount"]).quantize(_TWO_PLACES)
            if "estimated_amount" in provided_fields
            and updates["estimated_amount"] is not None
            else Decimal(current["estimated_amount"]).quantize(_TWO_PLACES)
        )
        new_due_day = (
            int(updates["due_day"])
            if "due_day" in provided_fields and updates["due_day"] is not None
            else int(current["due_day"])
        )
        new_active = (
            bool(updates["is_active"])
            if "is_active" in provided_fields and updates["is_active"] is not None
            else bool(current["is_active"])
        )

        if "category_id" in provided_fields:
            family_uuid = (
                UUID(str(current["family_id"]))
                if current["family_id"] is not None
                else None
            )
            resolved_cat_id, cat_name = _validate_expense_category(
                cursor,
                user_id=user_id,
                family_id=family_uuid,
                category_id=updates["category_id"],
            )
        else:
            resolved_cat_id = (
                str(current["category_id"])
                if current["category_id"] is not None
                else None
            )
            cat_name = str(current["category_name"])

        cursor.execute(
            """
            UPDATE fixed_expenses
            SET name = %s,
                estimated_amount = %s,
                due_day = %s,
                category_id = %s,
                is_active = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id, user_id, family_id, category_id,
                      name, estimated_amount, due_day, is_active
            """,
            (
                new_name,
                new_amount,
                new_due_day,
                resolved_cat_id,
                new_active,
                str(fixed_expense_id),
            ),
        )
        updated = cursor.fetchone()
        if updated is None:
            raise FixedExpenseNotFoundError

        cursor.execute(
            """
            SELECT status AS payment_status, paid_amount, paid_at, transaction_id
            FROM fixed_expense_payments
            WHERE fixed_expense_id = %s AND reference_month = %s
            """,
            (str(fixed_expense_id), ref_month),
        )
        payment = cursor.fetchone()

    merged = dict(updated)
    merged["category_name"] = cat_name
    if payment is not None:
        merged.update(dict(payment))
    return _format_checklist_item(merged, ref_month)


def delete_fixed_expense(user_id: UUID, fixed_expense_id: UUID) -> str:
    with get_db_cursor() as cursor:
        _fetch_accessible_fixed_expense(
            cursor,
            user_id,
            fixed_expense_id,
            for_update=True,
            require_write=True,
        )
        cursor.execute("SAVEPOINT sp_delete_fixed_expense")
        try:
            cursor.execute(
                """
                DELETE FROM fixed_expenses
                WHERE id = %s
                """,
                (str(fixed_expense_id),),
            )
            cursor.execute("RELEASE SAVEPOINT sp_delete_fixed_expense")
            return "deleted"
        except errors.ForeignKeyViolation:
            cursor.execute("ROLLBACK TO SAVEPOINT sp_delete_fixed_expense")
            cursor.execute(
                """
                UPDATE fixed_expenses
                SET is_active = FALSE,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (str(fixed_expense_id),),
            )
            return "archived"


def pay_fixed_expense(
    *,
    user_id: UUID,
    fixed_expense_id: UUID,
    month: str | None = None,
    paid_amount: Decimal | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    now = datetime.now(UTC)

    with get_db_cursor() as cursor:
        expense = _fetch_accessible_fixed_expense(
            cursor,
            user_id,
            fixed_expense_id,
            for_update=True,
            require_write=False,
        )
        cursor.execute(
            """
            SELECT id, status
            FROM fixed_expense_payments
            WHERE fixed_expense_id = %s AND reference_month = %s
            FOR UPDATE
            """,
            (str(fixed_expense_id), ref_month),
        )
        existing = cursor.fetchone()
        if existing is not None and existing["status"] == "paid":
            msg = "Esta despesa fixa já foi paga neste mês."
            raise FixedExpensePaymentStateError(msg)

        final_amount = (
            paid_amount.quantize(_TWO_PLACES)
            if paid_amount is not None
            else Decimal(expense["estimated_amount"]).quantize(_TWO_PLACES)
        )
        occurred_at = build_occurred_at_for_month(ref_month, int(expense["due_day"]))
        description = f"{expense['name']} ({month_label})"[:255]

        cursor.execute(
            """
            INSERT INTO transactions (
                family_id, user_id, category_id, type, amount,
                category, description, source, occurred_at
            )
            VALUES (%s, %s, %s, 'expense', %s, %s, %s, 'fixed_expense', %s)
            RETURNING id
            """,
            (
                str(expense["family_id"])
                if expense["family_id"] is not None
                else None,
                str(user_id),
                str(expense["category_id"])
                if expense["category_id"] is not None
                else None,
                final_amount,
                str(expense["category_name"]),
                description,
                occurred_at,
            ),
        )
        tx_row = cursor.fetchone()
        if tx_row is None:
            msg = "Falha inesperada ao lançar pagamento de despesa fixa."
            raise RuntimeError(msg)

        cursor.execute(
            """
            INSERT INTO fixed_expense_payments (
                fixed_expense_id, user_id, reference_month, status,
                paid_amount, paid_at, transaction_id
            )
            VALUES (%s, %s, %s, 'paid', %s, %s, %s)
            ON CONFLICT (fixed_expense_id, reference_month) DO UPDATE
            SET user_id = EXCLUDED.user_id,
                status = 'paid',
                paid_amount = EXCLUDED.paid_amount,
                paid_at = EXCLUDED.paid_at,
                transaction_id = EXCLUDED.transaction_id
            RETURNING status AS payment_status, paid_amount, paid_at, transaction_id
            """,
            (
                str(fixed_expense_id),
                str(user_id),
                ref_month,
                final_amount,
                now,
                str(tx_row["id"]),
            ),
        )
        payment = cursor.fetchone()

    merged = dict(expense)
    if payment is not None:
        merged.update(dict(payment))
    return _format_checklist_item(merged, ref_month)


def unpay_fixed_expense(
    *,
    user_id: UUID,
    fixed_expense_id: UUID,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)

    with get_db_cursor() as cursor:
        expense = _fetch_accessible_fixed_expense(
            cursor,
            user_id,
            fixed_expense_id,
            for_update=True,
            require_write=False,
        )
        cursor.execute(
            """
            SELECT id, user_id, status, transaction_id
            FROM fixed_expense_payments
            WHERE fixed_expense_id = %s AND reference_month = %s
            FOR UPDATE
            """,
            (str(fixed_expense_id), ref_month),
        )
        payment = cursor.fetchone()
        if payment is None or payment["status"] != "paid":
            msg = "Esta despesa fixa não está marcada como paga neste mês."
            raise FixedExpensePaymentStateError(msg)

        if expense["family_id"] is not None:
            role = get_member_role(
                cursor,
                UUID(str(expense["family_id"])),
                user_id,
            )
            is_payer = str(payment["user_id"]) == str(user_id)
            is_creator = str(expense["user_id"]) == str(user_id)
            if not (is_payer or is_creator or role == "owner"):
                raise FixedExpensePermissionError

        tx_id = (
            str(payment["transaction_id"])
            if payment["transaction_id"] is not None
            else None
        )
        cursor.execute(
            """
            UPDATE fixed_expense_payments
            SET status = 'pending',
                paid_amount = NULL,
                paid_at = NULL,
                transaction_id = NULL
            WHERE id = %s
            """,
            (str(payment["id"]),),
        )
        if tx_id is not None:
            cursor.execute(
                """
                DELETE FROM transactions
                WHERE id = %s AND source = 'fixed_expense'
                """,
                (tx_id,),
            )

    merged = dict(expense)
    merged.update(
        {
            "payment_status": "pending",
            "paid_amount": None,
            "paid_at": None,
            "transaction_id": None,
        }
    )
    return _format_checklist_item(merged, ref_month)