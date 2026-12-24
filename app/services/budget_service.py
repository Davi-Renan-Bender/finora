from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.brazil_calendar import format_reference_month, parse_reference_month
from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member
from app.services.transaction_service import InvalidCategoryError, parse_month_range

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")
_WARNING_THRESHOLD = Decimal("80")


class BudgetNotFoundError(Exception):
    pass


class BudgetPermissionError(Exception):
    pass


def _validate_expense_category(
    cursor: Any,
    *,
    user_id: UUID,
    family_id: UUID | None,
    category_id: UUID,
) -> dict[str, Any]:
    cursor.execute(
        """
        SELECT id, user_id, family_id, name, type, color, icon, is_system, is_active
        FROM categories
        WHERE id = %s
        """,
        (str(category_id),),
    )
    row = cursor.fetchone()
    if row is None or not row["is_active"]:
        msg = "Categoria não encontrada ou inativa."
        raise InvalidCategoryError(msg)

    if not row["is_system"]:
        if family_id is not None:
            if row["family_id"] is None or str(row["family_id"]) != str(family_id):
                msg = "Categoria não pertence a esta família."
                raise InvalidCategoryError(msg)
        else:
            if row["family_id"] is not None or str(row["user_id"]) != str(user_id):
                msg = "Categoria não disponível para limites pessoais."
                raise InvalidCategoryError(msg)

    if row["type"] not in ("expense", "both"):
        msg = "Limites mensais só podem ser definidos para categorias de despesa."
        raise InvalidCategoryError(msg)

    return dict(row)


def _compute_spent_by_category(
    cursor: Any,
    *,
    user_id: UUID,
    family_id: UUID | None,
    ref_month: Any,
    start_dt: Any,
    end_dt: Any,
) -> dict[str, Decimal]:
    spent: dict[str, Decimal] = {}

    if family_id is not None:
        fid_str = str(family_id)
        cursor.execute(
            """
            SELECT category_id, COALESCE(SUM(amount), 0) AS total
            FROM transactions
            WHERE family_id = %s
              AND type = 'expense'
              AND source <> 'credit_card_bill'
              AND category_id IS NOT NULL
              AND occurred_at >= %s
              AND occurred_at < %s
            GROUP BY category_id
            """,
            (fid_str, start_dt, end_dt),
        )
        tx_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT ccp.category_id, COALESCE(SUM(cci.amount), 0) AS total
            FROM credit_card_installments cci
            INNER JOIN credit_card_purchases ccp ON ccp.id = cci.purchase_id
            INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
            WHERE cc.family_id = %s
              AND cci.statement_month = %s
              AND ccp.category_id IS NOT NULL
            GROUP BY ccp.category_id
            """,
            (fid_str, ref_month),
        )
        card_rows = cursor.fetchall()
    else:
        uid_str = str(user_id)
        cursor.execute(
            """
            SELECT category_id, COALESCE(SUM(amount), 0) AS total
            FROM transactions
            WHERE user_id = %s
              AND family_id IS NULL
              AND type = 'expense'
              AND source <> 'credit_card_bill'
              AND category_id IS NOT NULL
              AND occurred_at >= %s
              AND occurred_at < %s
            GROUP BY category_id
            """,
            (uid_str, start_dt, end_dt),
        )
        tx_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT ccp.category_id, COALESCE(SUM(cci.amount), 0) AS total
            FROM credit_card_installments cci
            INNER JOIN credit_card_purchases ccp ON ccp.id = cci.purchase_id
            INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
            WHERE cc.user_id = %s
              AND cc.family_id IS NULL
              AND cci.statement_month = %s
              AND ccp.category_id IS NOT NULL
            GROUP BY ccp.category_id
            """,
            (uid_str, ref_month),
        )
        card_rows = cursor.fetchall()

    for row in tx_rows:
        key = str(row["category_id"])
        spent[key] = spent.get(key, Decimal("0.00")) + Decimal(row["total"])

    for row in card_rows:
        key = str(row["category_id"])
        spent[key] = spent.get(key, Decimal("0.00")) + Decimal(row["total"])

    return {k: v.quantize(_TWO_PLACES) for k, v in spent.items()}


def _build_budget_item(
    row: dict[str, Any],
    spent_amount: Decimal,
) -> dict[str, Any]:
    monthly_limit = Decimal(row["monthly_limit"]).quantize(_TWO_PLACES)
    spent = spent_amount.quantize(_TWO_PLACES)
    remaining = (monthly_limit - spent).quantize(_TWO_PLACES)
    percent_used = ((spent * _HUNDRED) / monthly_limit).quantize(_TWO_PLACES)

    if percent_used >= _HUNDRED:
        alert_level = "exceeded"
    elif percent_used >= _WARNING_THRESHOLD:
        alert_level = "warning"
    else:
        alert_level = "ok"

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "family_id": row["family_id"],
        "category_id": row["category_id"],
        "category_name": row["category_name"],
        "category_color": row["category_color"],
        "category_icon": row["category_icon"],
        "monthly_limit": monthly_limit,
        "spent_amount": spent,
        "remaining_amount": remaining,
        "percent_used": percent_used,
        "alert_level": alert_level,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def upsert_budget(
    *,
    user_id: UUID,
    category_id: UUID,
    monthly_limit: Decimal,
    family_id: UUID | None = None,
) -> dict[str, Any]:
    quantized_limit = monthly_limit.quantize(_TWO_PLACES)
    ref_month = parse_reference_month(None)
    month_label = format_reference_month(ref_month)
    start_dt, end_dt = parse_month_range(month_label)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        category = _validate_expense_category(
            cursor,
            user_id=user_id,
            family_id=family_id,
            category_id=category_id,
        )

        if family_id is not None:
            cursor.execute(
                """
                INSERT INTO category_budgets (
                    user_id, family_id, category_id, monthly_limit
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (family_id, category_id) WHERE family_id IS NOT NULL
                DO UPDATE SET
                    monthly_limit = EXCLUDED.monthly_limit,
                    updated_at = NOW()
                RETURNING id, user_id, family_id, category_id, monthly_limit,
                          created_at, updated_at
                """,
                (str(user_id), str(family_id), str(category_id), quantized_limit),
            )
        else:
            cursor.execute(
                """
                INSERT INTO category_budgets (
                    user_id, family_id, category_id, monthly_limit
                )
                VALUES (%s, NULL, %s, %s)
                ON CONFLICT (user_id, category_id) WHERE family_id IS NULL
                DO UPDATE SET
                    monthly_limit = EXCLUDED.monthly_limit,
                    updated_at = NOW()
                RETURNING id, user_id, family_id, category_id, monthly_limit,
                          created_at, updated_at
                """,
                (str(user_id), str(category_id), quantized_limit),
            )
        row = cursor.fetchone()
        spent_map = _compute_spent_by_category(
            cursor,
            user_id=user_id,
            family_id=family_id,
            ref_month=ref_month,
            start_dt=start_dt,
            end_dt=end_dt,
        )

    if row is None:
        msg = "Falha inesperada ao salvar limite de categoria."
        raise RuntimeError(msg)

    enriched = dict(row)
    enriched["category_name"] = category["name"]
    enriched["category_color"] = category["color"]
    enriched["category_icon"] = category["icon"]
    spent_val = spent_map.get(str(category_id), Decimal("0.00"))
    return _build_budget_item(enriched, spent_val)


def list_budgets(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    start_dt, end_dt = parse_month_range(month_label)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT cb.id, cb.user_id, cb.family_id, cb.category_id,
                       cb.monthly_limit, cb.created_at, cb.updated_at,
                       c.name AS category_name, c.color AS category_color,
                       c.icon AS category_icon
                FROM category_budgets cb
                INNER JOIN categories c ON c.id = cb.category_id
                WHERE cb.family_id = %s
                ORDER BY c.name ASC
                """,
                (str(family_id),),
            )
        else:
            cursor.execute(
                """
                SELECT cb.id, cb.user_id, cb.family_id, cb.category_id,
                       cb.monthly_limit, cb.created_at, cb.updated_at,
                       c.name AS category_name, c.color AS category_color,
                       c.icon AS category_icon
                FROM category_budgets cb
                INNER JOIN categories c ON c.id = cb.category_id
                WHERE cb.user_id = %s AND cb.family_id IS NULL
                ORDER BY c.name ASC
                """,
                (str(user_id),),
            )
        rows = cursor.fetchall()
        spent_map = _compute_spent_by_category(
            cursor,
            user_id=user_id,
            family_id=family_id,
            ref_month=ref_month,
            start_dt=start_dt,
            end_dt=end_dt,
        )

    items: list[dict[str, Any]] = []
    total_limit = Decimal("0.00")
    total_spent = Decimal("0.00")

    for row in rows:
        spent_val = spent_map.get(str(row["category_id"]), Decimal("0.00"))
        item = _build_budget_item(dict(row), spent_val)
        items.append(item)
        total_limit += item["monthly_limit"]
        total_spent += item["spent_amount"]

    items.sort(key=lambda entry: (-entry["percent_used"], entry["category_name"]))

    return {
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "month": month_label,
        "total_limit": total_limit.quantize(_TWO_PLACES),
        "total_spent": total_spent.quantize(_TWO_PLACES),
        "items": items,
    }


def delete_budget(*, user_id: UUID, budget_id: UUID) -> None:
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, user_id, family_id
            FROM category_budgets
            WHERE id = %s
            FOR UPDATE
            """,
            (str(budget_id),),
        )
        row = cursor.fetchone()
        if row is None:
            raise BudgetNotFoundError

        if row["family_id"] is not None:
            role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
            if role is None:
                raise BudgetNotFoundError
            if str(row["user_id"]) != str(user_id) and role != "owner":
                raise BudgetPermissionError
        elif str(row["user_id"]) != str(user_id):
            raise BudgetNotFoundError

        cursor.execute(
            """
            DELETE FROM category_budgets
            WHERE id = %s
            """,
            (str(budget_id),),
        )