from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.brazil_calendar import (
    add_months,
    build_occurred_at_for_month,
    clamp_date,
    format_reference_month,
    parse_reference_month,
)
from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member

_TWO_PLACES = Decimal("0.01")


class CreditCardNotFoundError(Exception):
    pass


class CreditCardPermissionError(Exception):
    pass


class CreditCardCategoryError(Exception):
    pass


class CreditCardPurchaseNotFoundError(Exception):
    pass


class CreditCardStateError(Exception):
    pass


def compute_first_statement_month(
    purchased_at: date,
    closing_day: int,
    due_day: int,
) -> date:
    effective_closing = clamp_date(
        purchased_at.year,
        purchased_at.month,
        closing_day,
    )
    closing_month = date(purchased_at.year, purchased_at.month, 1)
    if purchased_at >= effective_closing:
        closing_month = add_months(closing_month, 1)

    if due_day < closing_day:
        return add_months(closing_month, 1)
    return closing_month


def split_installment_amounts(
    total_amount: Decimal,
    installments_count: int,
) -> list[Decimal]:
    quantized = total_amount.quantize(_TWO_PLACES)
    total_cents = int((quantized * 100).to_integral_value())
    base_cents, remainder = divmod(total_cents, installments_count)
    amounts = [
        (Decimal(base_cents + remainder) / Decimal(100)).quantize(_TWO_PLACES)
    ]
    base_value = (Decimal(base_cents) / Decimal(100)).quantize(_TWO_PLACES)
    for _ in range(installments_count - 1):
        amounts.append(base_value)
    return amounts


def _validate_card_category(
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
        raise CreditCardCategoryError(msg)

    if not row["is_system"]:
        if family_id is not None:
            if row["family_id"] is None or str(row["family_id"]) != str(family_id):
                msg = "Categoria não pertence a esta família."
                raise CreditCardCategoryError(msg)
        elif row["family_id"] is not None or str(row["user_id"]) != str(user_id):
            msg = "Categoria não disponível para cartão pessoal."
            raise CreditCardCategoryError(msg)

    if row["type"] not in ("expense", "both"):
        msg = "A categoria da compra deve ser do tipo despesa ou ambos."
        raise CreditCardCategoryError(msg)

    return str(row["id"]), str(row["name"])


def _fetch_accessible_card(
    cursor: Any,
    user_id: UUID,
    card_id: UUID,
    *,
    for_update: bool = False,
    require_write: bool = False,
) -> dict[str, Any]:
    if for_update:
        cursor.execute(
            """
            SELECT id, user_id, family_id, name, last_four_digits,
                   credit_limit, closing_day, due_day, is_active, created_at
            FROM credit_cards
            WHERE id = %s
            FOR UPDATE
            """,
            (str(card_id),),
        )
    else:
        cursor.execute(
            """
            SELECT id, user_id, family_id, name, last_four_digits,
                   credit_limit, closing_day, due_day, is_active, created_at
            FROM credit_cards
            WHERE id = %s
            """,
            (str(card_id),),
        )
    row = cursor.fetchone()
    if row is None:
        raise CreditCardNotFoundError

    if row["family_id"] is not None:
        role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
        if role is None:
            raise CreditCardNotFoundError
        if require_write and str(row["user_id"]) != str(user_id) and role != "owner":
            raise CreditCardPermissionError
    elif str(row["user_id"]) != str(user_id):
        raise CreditCardNotFoundError

    return dict(row)


def _format_card(row: dict[str, Any]) -> dict[str, Any]:
    credit_limit = (
        Decimal(row["credit_limit"]).quantize(_TWO_PLACES)
        if row["credit_limit"] is not None
        else None
    )
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "family_id": row["family_id"],
        "name": str(row["name"]),
        "last_four_digits": row["last_four_digits"],
        "credit_limit": credit_limit,
        "closing_day": int(row["closing_day"]),
        "due_day": int(row["due_day"]),
        "is_active": bool(row["is_active"]),
        "open_statement_total": Decimal(
            row.get("open_statement_total", 0)
        ).quantize(_TWO_PLACES),
        "total_unpaid": Decimal(row.get("total_unpaid", 0)).quantize(_TWO_PLACES),
        "created_at": row["created_at"],
    }


def create_credit_card(
    *,
    user_id: UUID,
    name: str,
    last_four_digits: str | None,
    credit_limit: Decimal | None,
    closing_day: int,
    due_day: int,
    family_id: UUID | None = None,
) -> dict[str, Any]:
    limit_val = (
        credit_limit.quantize(_TWO_PLACES) if credit_limit is not None else None
    )
    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        cursor.execute(
            """
            INSERT INTO credit_cards (
                user_id, family_id, name, last_four_digits,
                credit_limit, closing_day, due_day
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, user_id, family_id, name, last_four_digits,
                      credit_limit, closing_day, due_day, is_active, created_at
            """,
            (
                str(user_id),
                str(family_id) if family_id is not None else None,
                name,
                last_four_digits,
                limit_val,
                closing_day,
                due_day,
            ),
        )
        row = cursor.fetchone()

    if row is None:
        msg = "Falha inesperada ao criar cartão de crédito."
        raise RuntimeError(msg)
    return _format_card(dict(row))


def list_credit_cards(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    ref_month = parse_reference_month(month)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT cc.id, cc.user_id, cc.family_id, cc.name,
                       cc.last_four_digits, cc.credit_limit, cc.closing_day,
                       cc.due_day, cc.is_active, cc.created_at,
                       COALESCE(
                           SUM(cci.amount) FILTER (
                               WHERE cci.is_paid = FALSE
                                 AND cci.statement_month = %s
                           ),
                           0
                       ) AS open_statement_total,
                       COALESCE(
                           SUM(cci.amount) FILTER (WHERE cci.is_paid = FALSE),
                           0
                       ) AS total_unpaid
                FROM credit_cards cc
                LEFT JOIN credit_card_installments cci
                  ON cci.credit_card_id = cc.id
                WHERE cc.family_id = %s
                  AND (%s OR cc.is_active = TRUE)
                GROUP BY cc.id
                ORDER BY LOWER(cc.name) ASC
                """,
                (ref_month, str(family_id), include_inactive),
            )
        else:
            cursor.execute(
                """
                SELECT cc.id, cc.user_id, cc.family_id, cc.name,
                       cc.last_four_digits, cc.credit_limit, cc.closing_day,
                       cc.due_day, cc.is_active, cc.created_at,
                       COALESCE(
                           SUM(cci.amount) FILTER (
                               WHERE cci.is_paid = FALSE
                                 AND cci.statement_month = %s
                           ),
                           0
                       ) AS open_statement_total,
                       COALESCE(
                           SUM(cci.amount) FILTER (WHERE cci.is_paid = FALSE),
                           0
                       ) AS total_unpaid
                FROM credit_cards cc
                LEFT JOIN credit_card_installments cci
                  ON cci.credit_card_id = cc.id
                WHERE cc.user_id = %s AND cc.family_id IS NULL
                  AND (%s OR cc.is_active = TRUE)
                GROUP BY cc.id
                ORDER BY LOWER(cc.name) ASC
                """,
                (ref_month, str(user_id), include_inactive),
            )
        rows = cursor.fetchall()

    return [_format_card(dict(row)) for row in rows]


def update_credit_card(
    *,
    user_id: UUID,
    card_id: UUID,
    updates: dict[str, Any],
    provided_fields: set[str],
) -> dict[str, Any]:
    ref_month = parse_reference_month(None)

    with get_db_cursor() as cursor:
        current = _fetch_accessible_card(
            cursor,
            user_id,
            card_id,
            for_update=True,
            require_write=True,
        )
        new_name = (
            updates["name"]
            if "name" in provided_fields and updates["name"] is not None
            else str(current["name"])
        )
        new_digits = (
            updates["last_four_digits"]
            if "last_four_digits" in provided_fields
            else current["last_four_digits"]
        )
        new_limit = (
            Decimal(updates["credit_limit"]).quantize(_TWO_PLACES)
            if "credit_limit" in provided_fields and updates["credit_limit"] is not None
            else (
                None
                if "credit_limit" in provided_fields
                else current["credit_limit"]
            )
        )
        new_closing = (
            int(updates["closing_day"])
            if "closing_day" in provided_fields and updates["closing_day"] is not None
            else int(current["closing_day"])
        )
        new_due = (
            int(updates["due_day"])
            if "due_day" in provided_fields and updates["due_day"] is not None
            else int(current["due_day"])
        )
        new_active = (
            bool(updates["is_active"])
            if "is_active" in provided_fields and updates["is_active"] is not None
            else bool(current["is_active"])
        )

        cursor.execute(
            """
            UPDATE credit_cards
            SET name = %s,
                last_four_digits = %s,
                credit_limit = %s,
                closing_day = %s,
                due_day = %s,
                is_active = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id, user_id, family_id, name, last_four_digits,
                      credit_limit, closing_day, due_day, is_active, created_at
            """,
            (
                new_name,
                new_digits,
                new_limit,
                new_closing,
                new_due,
                new_active,
                str(card_id),
            ),
        )
        updated = cursor.fetchone()
        if updated is None:
            raise CreditCardNotFoundError

        cursor.execute(
            """
            SELECT
                COALESCE(
                    SUM(amount) FILTER (
                        WHERE is_paid = FALSE AND statement_month = %s
                    ),
                    0
                ) AS open_statement_total,
                COALESCE(
                    SUM(amount) FILTER (WHERE is_paid = FALSE),
                    0
                ) AS total_unpaid
            FROM credit_card_installments
            WHERE credit_card_id = %s
            """,
            (ref_month, str(card_id)),
        )
        totals = cursor.fetchone()

    merged = dict(updated)
    if totals is not None:
        merged.update(dict(totals))
    return _format_card(merged)


def delete_credit_card(user_id: UUID, card_id: UUID) -> str:
    with get_db_cursor() as cursor:
        _fetch_accessible_card(
            cursor,
            user_id,
            card_id,
            for_update=True,
            require_write=True,
        )
        cursor.execute("SAVEPOINT sp_delete_credit_card")
        try:
            cursor.execute(
                """
                DELETE FROM credit_cards
                WHERE id = %s
                """,
                (str(card_id),),
            )
            cursor.execute("RELEASE SAVEPOINT sp_delete_credit_card")
            return "deleted"
        except errors.ForeignKeyViolation:
            cursor.execute("ROLLBACK TO SAVEPOINT sp_delete_credit_card")
            cursor.execute(
                """
                UPDATE credit_cards
                SET is_active = FALSE,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (str(card_id),),
            )
            return "archived"


def create_credit_card_purchase(
    *,
    user_id: UUID,
    card_id: UUID,
    description: str,
    total_amount: Decimal,
    installments_count: int = 1,
    purchased_at: date | None = None,
    category_id: UUID | None = None,
) -> dict[str, Any]:
    purchase_date = (
        purchased_at if purchased_at is not None else datetime.now(UTC).date()
    )
    quantized_total = total_amount.quantize(_TWO_PLACES)
    installment_amounts = split_installment_amounts(
        quantized_total,
        installments_count,
    )

    with get_db_cursor() as cursor:
        card = _fetch_accessible_card(
            cursor,
            user_id,
            card_id,
            for_update=False,
            require_write=False,
        )
        if not card["is_active"]:
            msg = "Este cartão está inativo."
            raise CreditCardStateError(msg)

        family_uuid = (
            UUID(str(card["family_id"])) if card["family_id"] is not None else None
        )
        resolved_cat_id, cat_name = _validate_card_category(
            cursor,
            user_id=user_id,
            family_id=family_uuid,
            category_id=category_id,
        )

        cursor.execute(
            """
            INSERT INTO credit_card_purchases (
                credit_card_id, user_id, family_id, category_id,
                description, total_amount, installments_count, purchased_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, credit_card_id, user_id, family_id, category_id,
                      description, total_amount, installments_count,
                      purchased_at, created_at
            """,
            (
                str(card_id),
                str(user_id),
                str(family_uuid) if family_uuid is not None else None,
                resolved_cat_id,
                description,
                quantized_total,
                installments_count,
                purchase_date,
            ),
        )
        purchase = cursor.fetchone()
        if purchase is None:
            msg = "Falha inesperada ao registrar compra no cartão."
            raise RuntimeError(msg)

        first_statement = compute_first_statement_month(
            purchase_date,
            int(card["closing_day"]),
            int(card["due_day"]),
        )

        installments: list[dict[str, Any]] = []
        for idx, part_amount in enumerate(installment_amounts, start=1):
            stmt_month = add_months(first_statement, idx - 1)
            due_date = clamp_date(
                stmt_month.year,
                stmt_month.month,
                int(card["due_day"]),
            )
            cursor.execute(
                """
                INSERT INTO credit_card_installments (
                    purchase_id, credit_card_id, installment_number,
                    amount, statement_month, due_date
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, purchase_id, installment_number, amount,
                          statement_month, due_date, is_paid, paid_at
                """,
                (
                    str(purchase["id"]),
                    str(card_id),
                    idx,
                    part_amount,
                    stmt_month,
                    due_date,
                ),
            )
            inst_row = cursor.fetchone()
            if inst_row is not None:
                installments.append(
                    {
                        "id": inst_row["id"],
                        "purchase_id": inst_row["purchase_id"],
                        "installment_number": int(inst_row["installment_number"]),
                        "installments_count": installments_count,
                        "description": description,
                        "category_name": cat_name,
                        "purchased_at": purchase_date,
                        "amount": Decimal(inst_row["amount"]).quantize(_TWO_PLACES),
                        "statement_month": inst_row["statement_month"],
                        "due_date": inst_row["due_date"],
                        "is_paid": bool(inst_row["is_paid"]),
                        "paid_at": inst_row["paid_at"],
                    }
                )

    result = dict(purchase)
    result["category_name"] = cat_name
    result["total_amount"] = Decimal(result["total_amount"]).quantize(_TWO_PLACES)
    result["installments"] = installments
    return result


def get_credit_card_statement(
    *,
    user_id: UUID,
    card_id: UUID,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)

    with get_db_cursor() as cursor:
        card = _fetch_accessible_card(cursor, user_id, card_id)
        cursor.execute(
            """
            SELECT cci.id, cci.purchase_id, cci.installment_number,
                   ccp.installments_count, ccp.description,
                   COALESCE(c.name, 'Outros') AS category_name,
                   ccp.purchased_at, cci.amount, cci.statement_month,
                   cci.due_date, cci.is_paid, cci.paid_at
            FROM credit_card_installments cci
            INNER JOIN credit_card_purchases ccp ON ccp.id = cci.purchase_id
            LEFT JOIN categories c ON c.id = ccp.category_id
            WHERE cci.credit_card_id = %s AND cci.statement_month = %s
            ORDER BY ccp.purchased_at DESC, cci.installment_number ASC
            """,
            (str(card_id), ref_month),
        )
        rows = cursor.fetchall()

    installments: list[dict[str, Any]] = []
    total_amount = Decimal("0.00")
    paid_amount = Decimal("0.00")
    unpaid_amount = Decimal("0.00")

    for row in rows:
        amt = Decimal(row["amount"]).quantize(_TWO_PLACES)
        total_amount += amt
        if row["is_paid"]:
            paid_amount += amt
        else:
            unpaid_amount += amt
        installments.append(
            {
                "id": row["id"],
                "purchase_id": row["purchase_id"],
                "installment_number": int(row["installment_number"]),
                "installments_count": int(row["installments_count"]),
                "description": str(row["description"]),
                "category_name": str(row["category_name"]),
                "purchased_at": row["purchased_at"],
                "amount": amt,
                "statement_month": row["statement_month"],
                "due_date": row["due_date"],
                "is_paid": bool(row["is_paid"]),
                "paid_at": row["paid_at"],
            }
        )

    if not installments:
        stmt_status = "empty"
    elif unpaid_amount == Decimal("0.00"):
        stmt_status = "paid"
    elif paid_amount == Decimal("0.00"):
        stmt_status = "open"
    else:
        stmt_status = "partial"

    due_date = clamp_date(ref_month.year, ref_month.month, int(card["due_day"]))
    return {
        "card_id": card["id"],
        "card_name": str(card["name"]),
        "month": month_label,
        "due_date": due_date,
        "total_amount": total_amount.quantize(_TWO_PLACES),
        "paid_amount": paid_amount.quantize(_TWO_PLACES),
        "unpaid_amount": unpaid_amount.quantize(_TWO_PLACES),
        "status": stmt_status,
        "installments": installments,
    }


def pay_credit_card_statement(
    *,
    user_id: UUID,
    card_id: UUID,
    month: str | None = None,
) -> dict[str, Any]:
    ref_month = parse_reference_month(month)
    month_label = format_reference_month(ref_month)
    now = datetime.now(UTC)

    with get_db_cursor() as cursor:
        card = _fetch_accessible_card(
            cursor,
            user_id,
            card_id,
            for_update=True,
            require_write=False,
        )
        cursor.execute(
            """
            SELECT id, amount
            FROM credit_card_installments
            WHERE credit_card_id = %s
              AND statement_month = %s
              AND is_paid = FALSE
            FOR UPDATE
            """,
            (str(card_id), ref_month),
        )
        open_rows = cursor.fetchall()
        if not open_rows:
            msg = "Não há parcelas em aberto nesta fatura."
            raise CreditCardStateError(msg)

        unpaid_total = sum(
            (Decimal(row["amount"]) for row in open_rows),
            Decimal("0.00"),
        ).quantize(_TWO_PLACES)
        installment_ids = [str(row["id"]) for row in open_rows]

        cursor.execute(
            """
            SELECT id, name
            FROM categories
            WHERE is_system = TRUE AND LOWER(name) = 'outros'
            LIMIT 1
            """
        )
        cat_row = cursor.fetchone()
        cat_id = str(cat_row["id"]) if cat_row is not None else None
        cat_name = str(cat_row["name"]) if cat_row is not None else "Outros"

        description = f"Fatura {card['name']} ({month_label})"[:255]
        occurred_at = build_occurred_at_for_month(ref_month, int(card["due_day"]))

        cursor.execute(
            """
            INSERT INTO transactions (
                family_id, user_id, category_id, type, amount,
                category, description, source, occurred_at
            )
            VALUES (%s, %s, %s, 'expense', %s, %s, %s, 'credit_card_bill', %s)
            RETURNING id
            """,
            (
                str(card["family_id"]) if card["family_id"] is not None else None,
                str(user_id),
                cat_id,
                unpaid_total,
                cat_name,
                description,
                occurred_at,
            ),
        )
        tx_row = cursor.fetchone()
        if tx_row is None:
            msg = "Falha inesperada ao lançar pagamento da fatura."
            raise RuntimeError(msg)

        cursor.execute(
            """
            UPDATE credit_card_installments
            SET is_paid = TRUE,
                paid_at = %s,
                payment_transaction_id = %s
            WHERE id = ANY(%s::uuid[])
            """,
            (now, str(tx_row["id"]), installment_ids),
        )

    return {
        "card_id": card["id"],
        "month": month_label,
        "paid_installments_count": len(installment_ids),
        "paid_amount": unpaid_total,
        "transaction_id": tx_row["id"],
    }


def delete_credit_card_purchase(user_id: UUID, purchase_id: UUID) -> None:
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, user_id, family_id
            FROM credit_card_purchases
            WHERE id = %s
            FOR UPDATE
            """,
            (str(purchase_id),),
        )
        purchase = cursor.fetchone()
        if purchase is None:
            raise CreditCardPurchaseNotFoundError

        if purchase["family_id"] is not None:
            role = get_member_role(
                cursor,
                UUID(str(purchase["family_id"])),
                user_id,
            )
            if role is None:
                raise CreditCardPurchaseNotFoundError
            if str(purchase["user_id"]) != str(user_id) and role != "owner":
                raise CreditCardPermissionError
        elif str(purchase["user_id"]) != str(user_id):
            raise CreditCardPurchaseNotFoundError

        cursor.execute(
            """
            SELECT COUNT(*) AS paid_count
            FROM credit_card_installments
            WHERE purchase_id = %s AND is_paid = TRUE
            """,
            (str(purchase_id),),
        )
        stats = cursor.fetchone()
        if stats is not None and int(stats["paid_count"]) > 0:
            msg = "Não é possível excluir compra que já possui parcela paga."
            raise CreditCardStateError(msg)

        cursor.execute(
            """
            DELETE FROM credit_card_installments
            WHERE purchase_id = %s
            """,
            (str(purchase_id),),
        )
        cursor.execute(
            """
            DELETE FROM credit_card_purchases
            WHERE id = %s
            """,
            (str(purchase_id),),
        )