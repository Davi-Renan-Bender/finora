from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.brazil_calendar import (
    build_occurred_at_for_month,
    calculate_payday,
    format_reference_month,
    parse_reference_month,
)
from app.core.database import get_db_cursor
from app.services.family_service import require_family_member

_TWO_PLACES = Decimal("0.01")


class SalaryProfileNotFoundError(Exception):
    pass


class SalaryAlreadyConfirmedError(Exception):
    pass


def upsert_salary_profile(
    *,
    user_id: UUID,
    gross_amount: Decimal,
    net_amount: Decimal,
    payday_rule: str,
    payday_value: int | None,
    business_days_mode: str,
    consider_national_holidays: bool,
    family_id: UUID | None,
    is_active: bool,
) -> dict[str, Any]:
    gross = gross_amount.quantize(_TWO_PLACES)
    net = net_amount.quantize(_TWO_PLACES)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        cursor.execute(
            """
            INSERT INTO salary_profiles (
                user_id, family_id, gross_amount, net_amount,
                payday_rule, payday_value, business_days_mode,
                consider_national_holidays, is_active
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE
            SET family_id = EXCLUDED.family_id,
                gross_amount = EXCLUDED.gross_amount,
                net_amount = EXCLUDED.net_amount,
                payday_rule = EXCLUDED.payday_rule,
                payday_value = EXCLUDED.payday_value,
                business_days_mode = EXCLUDED.business_days_mode,
                consider_national_holidays = EXCLUDED.consider_national_holidays,
                is_active = EXCLUDED.is_active,
                updated_at = NOW()
            RETURNING id, user_id, family_id, gross_amount, net_amount,
                      payday_rule, payday_value, business_days_mode,
                      consider_national_holidays, is_active,
                      created_at, updated_at
            """,
            (
                str(user_id),
                str(family_id) if family_id is not None else None,
                gross,
                net,
                payday_rule,
                payday_value,
                business_days_mode,
                consider_national_holidays,
                is_active,
            ),
        )
        row = cursor.fetchone()

    if row is None:
        msg = "Falha inesperada ao salvar perfil salarial."
        raise RuntimeError(msg)
    return dict(row)


def get_salary_status(
    *,
    user_id: UUID,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    today = datetime.now(UTC).date()

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, user_id, family_id, gross_amount, net_amount,
                   payday_rule, payday_value, business_days_mode,
                   consider_national_holidays, is_active,
                   created_at, updated_at
            FROM salary_profiles
            WHERE user_id = %s
            """,
            (str(user_id),),
        )
        profile_row = cursor.fetchone()

        cursor.execute(
            """
            SELECT id, salary_profile_id, user_id, reference_month,
                   expected_payday, expected_net_amount,
                   confirmed_net_amount, transaction_id, notes, confirmed_at
            FROM salary_confirmations
            WHERE user_id = %s AND reference_month = %s
            """,
            (str(user_id), ref_month),
        )
        confirmation_row = cursor.fetchone()

    if profile_row is None:
        return {
            "has_profile": False,
            "reference_month": month_label,
            "expected_payday": None,
            "expected_net_amount": None,
            "is_confirmed": False,
            "should_prompt_confirmation": False,
            "profile": None,
            "confirmation": None,
        }

    profile = dict(profile_row)
    expected_payday = calculate_payday(
        ref_month.year,
        ref_month.month,
        payday_rule=str(profile["payday_rule"]),
        payday_value=profile["payday_value"],
        business_days_mode=str(profile["business_days_mode"]),
        consider_national_holidays=bool(profile["consider_national_holidays"]),
    )
    is_confirmed = confirmation_row is not None
    should_prompt = (
        bool(profile["is_active"])
        and not is_confirmed
        and today >= expected_payday
    )
    confirmation = dict(confirmation_row) if confirmation_row is not None else None

    return {
        "has_profile": True,
        "reference_month": month_label,
        "expected_payday": expected_payday,
        "expected_net_amount": Decimal(profile["net_amount"]).quantize(_TWO_PLACES),
        "is_confirmed": is_confirmed,
        "should_prompt_confirmation": should_prompt,
        "profile": profile,
        "confirmation": confirmation,
    }


def confirm_salary_for_month(
    *,
    user_id: UUID,
    month: str | None = None,
    confirmed_net_amount: Decimal | None = None,
    notes: str = "",
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, user_id, family_id, net_amount, payday_rule,
                   payday_value, business_days_mode,
                   consider_national_holidays, is_active
            FROM salary_profiles
            WHERE user_id = %s AND is_active = TRUE
            FOR UPDATE
            """,
            (str(user_id),),
        )
        profile = cursor.fetchone()
        if profile is None:
            raise SalaryProfileNotFoundError

        family_id = (
            UUID(str(profile["family_id"]))
            if profile["family_id"] is not None
            else None
        )
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        cursor.execute(
            """
            SELECT id
            FROM salary_confirmations
            WHERE user_id = %s AND reference_month = %s
            """,
            (str(user_id), ref_month),
        )
        if cursor.fetchone() is not None:
            raise SalaryAlreadyConfirmedError

        expected_payday = calculate_payday(
            ref_month.year,
            ref_month.month,
            payday_rule=str(profile["payday_rule"]),
            payday_value=profile["payday_value"],
            business_days_mode=str(profile["business_days_mode"]),
            consider_national_holidays=bool(profile["consider_national_holidays"]),
        )
        expected_net = Decimal(profile["net_amount"]).quantize(_TWO_PLACES)
        final_net = (
            confirmed_net_amount.quantize(_TWO_PLACES)
            if confirmed_net_amount is not None
            else expected_net
        )

        cursor.execute(
            """
            SELECT id, name
            FROM categories
            WHERE is_system = TRUE AND LOWER(name) = 'salário' AND type = 'income'
            LIMIT 1
            """
        )
        cat_row = cursor.fetchone()
        cat_id = str(cat_row["id"]) if cat_row is not None else None
        cat_name = str(cat_row["name"]) if cat_row is not None else "Salário"

        description = (
            f"Salário {month_label} - {notes}" if notes else f"Salário {month_label}"
        )[:255]
        occurred_at = build_occurred_at_for_month(ref_month, expected_payday.day)

        cursor.execute(
            """
            INSERT INTO transactions (
                family_id, user_id, category_id, type, amount,
                category, description, source, occurred_at
            )
            VALUES (%s, %s, %s, 'income', %s, %s, %s, 'salary', %s)
            RETURNING id
            """,
            (
                str(family_id) if family_id is not None else None,
                str(user_id),
                cat_id,
                final_net,
                cat_name,
                description,
                occurred_at,
            ),
        )
        tx_row = cursor.fetchone()
        if tx_row is None:
            msg = "Falha inesperada ao lançar receita de salário."
            raise RuntimeError(msg)

        try:
            cursor.execute(
                """
                INSERT INTO salary_confirmations (
                    salary_profile_id, user_id, reference_month,
                    expected_payday, expected_net_amount,
                    confirmed_net_amount, transaction_id, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, salary_profile_id, user_id, reference_month,
                          expected_payday, expected_net_amount,
                          confirmed_net_amount, transaction_id,
                          notes, confirmed_at
                """,
                (
                    str(profile["id"]),
                    str(user_id),
                    ref_month,
                    expected_payday,
                    expected_net,
                    final_net,
                    str(tx_row["id"]),
                    notes,
                ),
            )
            confirmation = cursor.fetchone()
        except errors.UniqueViolation as exc:
            raise SalaryAlreadyConfirmedError from exc

    if confirmation is None:
        msg = "Falha inesperada ao confirmar salário."
        raise RuntimeError(msg)
    return dict(confirmation)