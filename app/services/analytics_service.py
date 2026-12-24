from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.brazil_calendar import format_reference_month, parse_reference_month
from app.core.database import get_db_cursor
from app.services.family_service import require_family_member
from app.services.transaction_service import parse_month_range

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


def _shift_month(ref_month: date, delta: int) -> date:
    total_months = (ref_month.year * 12 + (ref_month.month - 1)) + delta
    year, month_zero = divmod(total_months, 12)
    return date(year, month_zero + 1, 1)


def get_analytics_overview(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
    months: int = 6,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    month_start, month_end = parse_month_range(month_label)

    window_months = [
        _shift_month(ref_month, offset) for offset in range(-(months - 1), 1)
    ]
    window_labels = [format_reference_month(m) for m in window_months]
    window_start, _ = parse_month_range(window_labels[0])
    _, window_end = parse_month_range(window_labels[-1])

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            fid_str = str(family_id)

            cursor.execute(
                """
                SELECT t.category_id,
                       COALESCE(c.name, t.category) AS category_name,
                       COALESCE(c.color, '#64748b') AS color,
                       COALESCE(c.icon, 'tag') AS icon,
                       COALESCE(SUM(t.amount), 0) AS total
                FROM transactions t
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.family_id = %s
                  AND t.type = 'expense'
                  AND t.source <> 'credit_card_bill'
                  AND t.occurred_at >= %s
                  AND t.occurred_at < %s
                GROUP BY t.category_id, COALESCE(c.name, t.category),
                         COALESCE(c.color, '#64748b'), COALESCE(c.icon, 'tag')
                """,
                (fid_str, month_start, month_end),
            )
            direct_cat_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT ccp.category_id,
                       COALESCE(c.name, 'Outros') AS category_name,
                       COALESCE(c.color, '#64748b') AS color,
                       COALESCE(c.icon, 'tag') AS icon,
                       COALESCE(SUM(cci.amount), 0) AS total
                FROM credit_card_installments cci
                INNER JOIN credit_card_purchases ccp ON ccp.id = cci.purchase_id
                INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
                LEFT JOIN categories c ON c.id = ccp.category_id
                WHERE cc.family_id = %s
                  AND cci.statement_month = %s
                GROUP BY ccp.category_id, COALESCE(c.name, 'Outros'),
                         COALESCE(c.color, '#64748b'), COALESCE(c.icon, 'tag')
                """,
                (fid_str, ref_month),
            )
            card_cat_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT COALESCE(
                    SUM(CASE WHEN type = 'income' THEN amount ELSE -amount END),
                    0
                ) AS opening_balance
                FROM transactions
                WHERE family_id = %s AND occurred_at < %s
                """,
                (fid_str, window_start),
            )
            opening_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT TO_CHAR(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM') AS ym,
                       COALESCE(
                           SUM(amount) FILTER (WHERE type = 'income'),
                           0
                       ) AS income,
                       COALESCE(
                           SUM(amount) FILTER (WHERE type = 'expense'),
                           0
                       ) AS expense
                FROM transactions
                WHERE family_id = %s
                  AND occurred_at >= %s
                  AND occurred_at < %s
                GROUP BY ym
                ORDER BY ym ASC
                """,
                (fid_str, window_start, window_end),
            )
            series_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT COALESCE(
                    SUM(
                        CASE
                            WHEN gc.type = 'deposit' THEN gc.amount
                            WHEN gc.type = 'withdrawal' THEN -gc.amount
                            ELSE 0
                        END
                    ),
                    0
                ) AS total_goals_saved
                FROM goals g
                LEFT JOIN goal_contributions gc ON gc.goal_id = g.id
                WHERE g.family_id = %s AND g.is_archived = FALSE
                """,
                (fid_str,),
            )
            goals_row = cursor.fetchone()
        else:
            uid_str = str(user_id)

            cursor.execute(
                """
                SELECT t.category_id,
                       COALESCE(c.name, t.category) AS category_name,
                       COALESCE(c.color, '#64748b') AS color,
                       COALESCE(c.icon, 'tag') AS icon,
                       COALESCE(SUM(t.amount), 0) AS total
                FROM transactions t
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.user_id = %s
                  AND t.family_id IS NULL
                  AND t.type = 'expense'
                  AND t.source <> 'credit_card_bill'
                  AND t.occurred_at >= %s
                  AND t.occurred_at < %s
                GROUP BY t.category_id, COALESCE(c.name, t.category),
                         COALESCE(c.color, '#64748b'), COALESCE(c.icon, 'tag')
                """,
                (uid_str, month_start, month_end),
            )
            direct_cat_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT ccp.category_id,
                       COALESCE(c.name, 'Outros') AS category_name,
                       COALESCE(c.color, '#64748b') AS color,
                       COALESCE(c.icon, 'tag') AS icon,
                       COALESCE(SUM(cci.amount), 0) AS total
                FROM credit_card_installments cci
                INNER JOIN credit_card_purchases ccp ON ccp.id = cci.purchase_id
                INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
                LEFT JOIN categories c ON c.id = ccp.category_id
                WHERE cc.user_id = %s
                  AND cc.family_id IS NULL
                  AND cci.statement_month = %s
                GROUP BY ccp.category_id, COALESCE(c.name, 'Outros'),
                         COALESCE(c.color, '#64748b'), COALESCE(c.icon, 'tag')
                """,
                (uid_str, ref_month),
            )
            card_cat_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT COALESCE(
                    SUM(CASE WHEN type = 'income' THEN amount ELSE -amount END),
                    0
                ) AS opening_balance
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL AND occurred_at < %s
                """,
                (uid_str, window_start),
            )
            opening_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT TO_CHAR(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM') AS ym,
                       COALESCE(
                           SUM(amount) FILTER (WHERE type = 'income'),
                           0
                       ) AS income,
                       COALESCE(
                           SUM(amount) FILTER (WHERE type = 'expense'),
                           0
                       ) AS expense
                FROM transactions
                WHERE user_id = %s
                  AND family_id IS NULL
                  AND occurred_at >= %s
                  AND occurred_at < %s
                GROUP BY ym
                ORDER BY ym ASC
                """,
                (uid_str, window_start, window_end),
            )
            series_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT COALESCE(
                    SUM(
                        CASE
                            WHEN gc.type = 'deposit' THEN gc.amount
                            WHEN gc.type = 'withdrawal' THEN -gc.amount
                            ELSE 0
                        END
                    ),
                    0
                ) AS total_goals_saved
                FROM goals g
                LEFT JOIN goal_contributions gc ON gc.goal_id = g.id
                WHERE g.user_id = %s
                  AND g.family_id IS NULL
                  AND g.is_archived = FALSE
                """,
                (uid_str,),
            )
            goals_row = cursor.fetchone()

    merged_cats: dict[tuple[str | None, str], dict[str, Any]] = {}
    for row in [*direct_cat_rows, *card_cat_rows]:
        cat_id_str = str(row["category_id"]) if row["category_id"] is not None else None
        key = (cat_id_str, str(row["category_name"]))
        if key not in merged_cats:
            merged_cats[key] = {
                "category_id": row["category_id"],
                "category_name": str(row["category_name"]),
                "color": str(row["color"]),
                "icon": str(row["icon"]),
                "total": Decimal("0.00"),
            }
        merged_cats[key]["total"] += Decimal(row["total"])

    total_cat_expenses = sum(
        (entry["total"] for entry in merged_cats.values()),
        Decimal("0.00"),
    ).quantize(_TWO_PLACES)

    expenses_by_category: list[dict[str, Any]] = []
    for entry in merged_cats.values():
        total_val = entry["total"].quantize(_TWO_PLACES)
        if total_val <= Decimal("0.00"):
            continue
        pct = (
            ((total_val * _HUNDRED) / total_cat_expenses).quantize(_TWO_PLACES)
            if total_cat_expenses > Decimal("0.00")
            else Decimal("0.00")
        )
        expenses_by_category.append(
            {
                "category_id": entry["category_id"],
                "category_name": entry["category_name"],
                "color": entry["color"],
                "icon": entry["icon"],
                "total": total_val,
                "percentage": pct,
            }
        )
    expenses_by_category.sort(key=lambda item: (-item["total"], item["category_name"]))

    series_by_ym = {
        str(row["ym"]): (
            Decimal(row["income"]).quantize(_TWO_PLACES),
            Decimal(row["expense"]).quantize(_TWO_PLACES),
        )
        for row in series_rows
    }

    running_balance = Decimal(opening_row["opening_balance"]).quantize(_TWO_PLACES)
    monthly_series: list[dict[str, Any]] = []
    for ym in window_labels:
        income, expense = series_by_ym.get(ym, (Decimal("0.00"), Decimal("0.00")))
        net_savings = (income - expense).quantize(_TWO_PLACES)
        running_balance = (running_balance + net_savings).quantize(_TWO_PLACES)
        monthly_series.append(
            {
                "month": ym,
                "income": income,
                "expense": expense,
                "net_savings": net_savings,
                "cumulative_balance": running_balance,
            }
        )

    total_goals_saved = Decimal(goals_row["total_goals_saved"]).quantize(_TWO_PLACES)

    return {
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "month": month_label,
        "months_window": months,
        "total_category_expenses": total_cat_expenses,
        "total_goals_saved": total_goals_saved,
        "expenses_by_category": expenses_by_category,
        "monthly_series": monthly_series,
    }