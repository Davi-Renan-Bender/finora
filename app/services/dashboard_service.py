from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.brazil_calendar import (
    calculate_payday,
    format_reference_month,
    parse_reference_month,
)
from app.core.database import get_db_cursor
from app.services.family_service import require_family_member
from app.services.transaction_service import parse_month_range

_TWO_PLACES = Decimal("0.01")


def get_dashboard_summary(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    start_dt, end_dt = parse_month_range(month_label)
    today = datetime.now(UTC).date()

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            fid_str = str(family_id)

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(
                            CASE WHEN type = 'income' THEN amount ELSE -amount END
                        ),
                        0
                    ) AS current_balance,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'income'
                              AND occurred_at >= %s
                              AND occurred_at < %s
                        ),
                        0
                    ) AS month_income,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'expense'
                              AND occurred_at >= %s
                              AND occurred_at < %s
                        ),
                        0
                    ) AS month_expense
                FROM transactions
                WHERE family_id = %s
                """,
                (start_dt, end_dt, start_dt, end_dt, fid_str),
            )
            tx_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(fe.estimated_amount) FILTER (
                            WHERE fe.is_active = TRUE
                              AND COALESCE(fep.status, 'pending') <> 'paid'
                        ),
                        0
                    ) AS pending_fixed_expenses,
                    COALESCE(
                        SUM(fep.paid_amount) FILTER (WHERE fep.status = 'paid'),
                        0
                    ) AS paid_fixed_expenses,
                    COUNT(*) FILTER (
                        WHERE fe.is_active = TRUE
                          AND COALESCE(fep.status, 'pending') <> 'paid'
                    ) AS pending_fixed_count
                FROM fixed_expenses fe
                LEFT JOIN fixed_expense_payments fep
                  ON fep.fixed_expense_id = fe.id
                 AND fep.reference_month = %s
                WHERE fe.family_id = %s
                """,
                (ref_month, fid_str),
            )
            fixed_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(cci.amount) FILTER (WHERE cci.is_paid = FALSE),
                        0
                    ) AS open_credit_card_bills,
                    COALESCE(
                        SUM(cci.amount) FILTER (WHERE cci.is_paid = TRUE),
                        0
                    ) AS paid_credit_card_bills
                FROM credit_card_installments cci
                INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
                WHERE cc.family_id = %s AND cci.statement_month = %s
                """,
                (fid_str, ref_month),
            )
            card_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT COALESCE(SUM(sp.net_amount), 0) AS expected_salary_pending
                FROM salary_profiles sp
                INNER JOIN family_members fm
                  ON fm.family_id = sp.family_id AND fm.user_id = sp.user_id
                LEFT JOIN salary_confirmations sc
                  ON sc.user_id = sp.user_id AND sc.reference_month = %s
                WHERE sp.family_id = %s
                  AND sp.is_active = TRUE
                  AND sc.id IS NULL
                """,
                (ref_month, fid_str),
            )
            salary_pending_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT sp.net_amount, sp.payday_rule, sp.payday_value,
                       sp.business_days_mode, sp.consider_national_holidays,
                       sp.is_active, sp.family_id,
                       (sc.id IS NOT NULL) AS is_confirmed
                FROM salary_profiles sp
                LEFT JOIN salary_confirmations sc
                  ON sc.user_id = sp.user_id AND sc.reference_month = %s
                WHERE sp.user_id = %s AND sp.family_id = %s
                """,
                (ref_month, str(user_id), fid_str),
            )
            own_salary = cursor.fetchone()
        else:
            uid_str = str(user_id)

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(
                            CASE WHEN type = 'income' THEN amount ELSE -amount END
                        ),
                        0
                    ) AS current_balance,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'income'
                              AND occurred_at >= %s
                              AND occurred_at < %s
                        ),
                        0
                    ) AS month_income,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'expense'
                              AND occurred_at >= %s
                              AND occurred_at < %s
                        ),
                        0
                    ) AS month_expense
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL
                """,
                (start_dt, end_dt, start_dt, end_dt, uid_str),
            )
            tx_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(fe.estimated_amount) FILTER (
                            WHERE fe.is_active = TRUE
                              AND COALESCE(fep.status, 'pending') <> 'paid'
                        ),
                        0
                    ) AS pending_fixed_expenses,
                    COALESCE(
                        SUM(fep.paid_amount) FILTER (WHERE fep.status = 'paid'),
                        0
                    ) AS paid_fixed_expenses,
                    COUNT(*) FILTER (
                        WHERE fe.is_active = TRUE
                          AND COALESCE(fep.status, 'pending') <> 'paid'
                    ) AS pending_fixed_count
                FROM fixed_expenses fe
                LEFT JOIN fixed_expense_payments fep
                  ON fep.fixed_expense_id = fe.id
                 AND fep.reference_month = %s
                WHERE fe.user_id = %s AND fe.family_id IS NULL
                """,
                (ref_month, uid_str),
            )
            fixed_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(cci.amount) FILTER (WHERE cci.is_paid = FALSE),
                        0
                    ) AS open_credit_card_bills,
                    COALESCE(
                        SUM(cci.amount) FILTER (WHERE cci.is_paid = TRUE),
                        0
                    ) AS paid_credit_card_bills
                FROM credit_card_installments cci
                INNER JOIN credit_cards cc ON cc.id = cci.credit_card_id
                WHERE cc.user_id = %s
                  AND cc.family_id IS NULL
                  AND cci.statement_month = %s
                """,
                (uid_str, ref_month),
            )
            card_stats = cursor.fetchone()

            cursor.execute(
                """
                SELECT COALESCE(SUM(sp.net_amount), 0) AS expected_salary_pending
                FROM salary_profiles sp
                LEFT JOIN salary_confirmations sc
                  ON sc.user_id = sp.user_id AND sc.reference_month = %s
                WHERE sp.user_id = %s
                  AND sp.family_id IS NULL
                  AND sp.is_active = TRUE
                  AND sc.id IS NULL
                """,
                (ref_month, uid_str),
            )
            salary_pending_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT sp.net_amount, sp.payday_rule, sp.payday_value,
                       sp.business_days_mode, sp.consider_national_holidays,
                       sp.is_active, sp.family_id,
                       (sc.id IS NOT NULL) AS is_confirmed
                FROM salary_profiles sp
                LEFT JOIN salary_confirmations sc
                  ON sc.user_id = sp.user_id AND sc.reference_month = %s
                WHERE sp.user_id = %s AND sp.family_id IS NULL
                """,
                (ref_month, str(user_id)),
            )
            own_salary = cursor.fetchone()

    current_balance = Decimal(tx_stats["current_balance"]).quantize(_TWO_PLACES)
    month_income = Decimal(tx_stats["month_income"]).quantize(_TWO_PLACES)
    month_expense = Decimal(tx_stats["month_expense"]).quantize(_TWO_PLACES)
    pending_fixed = Decimal(fixed_stats["pending_fixed_expenses"]).quantize(
        _TWO_PLACES
    )
    paid_fixed = Decimal(fixed_stats["paid_fixed_expenses"]).quantize(_TWO_PLACES)
    pending_fixed_count = int(fixed_stats["pending_fixed_count"])
    open_cards = Decimal(card_stats["open_credit_card_bills"]).quantize(_TWO_PLACES)
    paid_cards = Decimal(card_stats["paid_credit_card_bills"]).quantize(_TWO_PLACES)

    total_committed = (pending_fixed + open_cards).quantize(_TWO_PLACES)
    projected_free = (current_balance - total_committed).quantize(_TWO_PLACES)
    expected_salary_pending = Decimal(
        salary_pending_row["expected_salary_pending"]
    ).quantize(_TWO_PLACES)
    projected_with_salary = (projected_free + expected_salary_pending).quantize(
        _TWO_PLACES
    )

    salary_card: dict[str, Any] = {
        "has_profile": False,
        "is_confirmed": False,
        "should_prompt_confirmation": False,
        "expected_payday": None,
        "expected_net_amount": None,
    }
    if own_salary is not None:
        expected_payday = calculate_payday(
            ref_month.year,
            ref_month.month,
            payday_rule=str(own_salary["payday_rule"]),
            payday_value=own_salary["payday_value"],
            business_days_mode=str(own_salary["business_days_mode"]),
            consider_national_holidays=bool(
                own_salary["consider_national_holidays"]
            ),
        )
        is_confirmed = bool(own_salary["is_confirmed"])
        salary_card = {
            "has_profile": True,
            "is_confirmed": is_confirmed,
            "should_prompt_confirmation": (
                bool(own_salary["is_active"])
                and not is_confirmed
                and today >= expected_payday
            ),
            "expected_payday": expected_payday,
            "expected_net_amount": Decimal(own_salary["net_amount"]).quantize(
                _TWO_PLACES
            ),
        }

    return {
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "month": month_label,
        "current_balance": current_balance,
        "month_income": month_income,
        "month_expense": month_expense,
        "pending_fixed_expenses": pending_fixed,
        "paid_fixed_expenses": paid_fixed,
        "pending_fixed_count": pending_fixed_count,
        "open_credit_card_bills": open_cards,
        "paid_credit_card_bills": paid_cards,
        "total_committed": total_committed,
        "projected_free_balance": projected_free,
        "expected_salary_pending": expected_salary_pending,
        "projected_balance_with_salary": projected_with_salary,
        "salary_card": salary_card,
    }