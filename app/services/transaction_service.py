import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg2 import errors

from app.core.database import get_db_cursor
from app.services.family_service import get_member_role, require_family_member

_TWO_PLACES = Decimal("0.01")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CSV_SOURCE_LABELS = {
    "manual": "Manual",
    "salary": "Salário",
    "fixed_expense": "Despesa fixa",
    "credit_card_bill": "Fatura de cartão",
    "goal": "Meta",
}


class TransactionNotFoundError(Exception):
    pass


class TransactionPermissionError(Exception):
    pass


class InvalidCategoryError(Exception):
    pass


class TransactionLinkedError(Exception):
    pass


def parse_month_range(month: str) -> tuple[datetime, datetime]:
    year_str, month_str = month.split("-")
    year = int(year_str)
    month_num = int(month_str)
    start = datetime(year, month_num, 1, tzinfo=UTC)
    if month_num == 12:
        end = datetime(year + 1, 1, 1, tzinfo=UTC)
    else:
        end = datetime(year, month_num + 1, 1, tzinfo=UTC)
    return start, end


def sanitize_csv_cell(value: object) -> str:
    text = str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    if not text:
        return ""
    stripped = text.lstrip(" ")
    if text[0] in _CSV_FORMULA_PREFIXES or (
        stripped and stripped[0] in _CSV_FORMULA_PREFIXES
    ):
        return f"'{text}"
    return text


def _resolve_category(
    cursor: Any,
    *,
    user_id: UUID,
    family_id: UUID | None,
    tx_type: str,
    category_id: UUID | None,
    category_name: str | None,
    allow_inactive: bool = False,
) -> tuple[str | None, str]:
    if category_id is None:
        return None, category_name or "Outros"

    cursor.execute(
        """
        SELECT id, user_id, family_id, name, type, is_system, is_active
        FROM categories
        WHERE id = %s
        """,
        (str(category_id),),
    )
    row = cursor.fetchone()
    if row is None or (not allow_inactive and not row["is_active"]):
        msg = "Categoria não encontrada ou inativa."
        raise InvalidCategoryError(msg)

    if not row["is_system"]:
        if family_id is not None:
            if row["family_id"] is None or str(row["family_id"]) != str(family_id):
                msg = "Categoria não pertence a esta família."
                raise InvalidCategoryError(msg)
        else:
            if row["family_id"] is not None or str(row["user_id"]) != str(user_id):
                msg = "Categoria não disponível para lançamentos pessoais."
                raise InvalidCategoryError(msg)

    if row["type"] not in (tx_type, "both"):
        msg = "Tipo da categoria incompatível com o tipo da transação."
        raise InvalidCategoryError(msg)

    return str(row["id"]), str(row["name"])


def create_transaction(
    *,
    user_id: UUID,
    tx_type: str,
    amount: Decimal,
    family_id: UUID | None = None,
    category_id: UUID | None = None,
    category_name: str | None = None,
    description: str = "",
    occurred_at: datetime | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    when = occurred_at if occurred_at is not None else datetime.now(UTC)
    quantized_amount = amount.quantize(_TWO_PLACES)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)

        resolved_cat_id, resolved_cat_name = _resolve_category(
            cursor,
            user_id=user_id,
            family_id=family_id,
            tx_type=tx_type,
            category_id=category_id,
            category_name=category_name,
        )

        cursor.execute(
            """
            INSERT INTO transactions (
                family_id, user_id, category_id, type, amount,
                category, description, source, occurred_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, family_id, user_id, category_id, type, amount,
                      category, description, source, occurred_at, created_at
            """,
            (
                str(family_id) if family_id is not None else None,
                str(user_id),
                resolved_cat_id,
                tx_type,
                quantized_amount,
                resolved_cat_name,
                description,
                source,
                when,
            ),
        )
        row = cursor.fetchone()

    if row is None:
        msg = "Falha inesperada ao criar transação."
        raise RuntimeError(msg)
    return dict(row)


def list_transactions(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    tx_type: str | None = None,
    category_id: UUID | None = None,
    month: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    start_dt, end_dt = parse_month_range(month) if month is not None else (None, None)
    cat_param = str(category_id) if category_id is not None else None

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            scope_id = str(family_id)
            cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM transactions
                WHERE family_id = %s
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                """,
                (
                    scope_id,
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                ),
            )
            total_row = cursor.fetchone()
            cursor.execute(
                """
                SELECT id, family_id, user_id, category_id, type, amount,
                       category, description, source, occurred_at, created_at
                FROM transactions
                WHERE family_id = %s
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                ORDER BY occurred_at DESC, created_at DESC
                LIMIT %s OFFSET %s
                """,
                (
                    scope_id,
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    limit,
                    offset,
                ),
            )
        else:
            scope_id = str(user_id)
            cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                """,
                (
                    scope_id,
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                ),
            )
            total_row = cursor.fetchone()
            cursor.execute(
                """
                SELECT id, family_id, user_id, category_id, type, amount,
                       category, description, source, occurred_at, created_at
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                ORDER BY occurred_at DESC, created_at DESC
                LIMIT %s OFFSET %s
                """,
                (
                    scope_id,
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    limit,
                    offset,
                ),
            )
        rows = cursor.fetchall()

    total = int(total_row["total"]) if total_row is not None else 0
    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def export_transactions_csv(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    tx_type: str | None = None,
    category_id: UUID | None = None,
    month: str | None = None,
) -> tuple[str, str]:
    start_dt, end_dt = parse_month_range(month) if month is not None else (None, None)
    cat_param = str(category_id) if category_id is not None else None

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT occurred_at, type, category, description, amount, source
                FROM transactions
                WHERE family_id = %s
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                ORDER BY occurred_at DESC, created_at DESC
                LIMIT 10000
                """,
                (
                    str(family_id),
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                ),
            )
        else:
            cursor.execute(
                """
                SELECT occurred_at, type, category, description, amount, source
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL
                  AND (%s::text IS NULL OR type = %s)
                  AND (%s::uuid IS NULL OR category_id = %s)
                  AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                  AND (%s::timestamptz IS NULL OR occurred_at < %s)
                ORDER BY occurred_at DESC, created_at DESC
                LIMIT 10000
                """,
                (
                    str(user_id),
                    tx_type,
                    tx_type,
                    cat_param,
                    cat_param,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                ),
            )
        rows = cursor.fetchall()

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["Data", "Tipo", "Categoria", "Descrição", "Valor", "Origem"])

    for row in rows:
        occurred_at = row["occurred_at"]
        date_str = (
            occurred_at.strftime("%Y-%m-%d %H:%M")
            if isinstance(occurred_at, datetime)
            else str(occurred_at)
        )
        type_label = "Receita" if row["type"] == "income" else "Despesa"
        amount_str = f"{Decimal(row['amount']).quantize(_TWO_PLACES):.2f}"
        source_label = _CSV_SOURCE_LABELS.get(str(row["source"]), str(row["source"]))
        writer.writerow(
            [
                sanitize_csv_cell(date_str),
                sanitize_csv_cell(type_label),
                sanitize_csv_cell(row["category"]),
                sanitize_csv_cell(row["description"]),
                amount_str,
                sanitize_csv_cell(source_label),
            ]
        )

    scope_slug = "familia" if family_id is not None else "pessoal"
    period_slug = month if month is not None else "completo"
    filename = f"finora-extrato-{scope_slug}-{period_slug}.csv"
    return filename, buffer.getvalue()


def get_balance(
    *,
    user_id: UUID,
    family_id: UUID | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = parse_month_range(month) if month is not None else (None, None)

    with get_db_cursor() as cursor:
        if family_id is not None:
            require_family_member(cursor, family_id, user_id)
            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'income'
                              AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                              AND (%s::timestamptz IS NULL OR occurred_at < %s)
                        ),
                        0
                    ) AS total_income,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'expense'
                              AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                              AND (%s::timestamptz IS NULL OR occurred_at < %s)
                        ),
                        0
                    ) AS total_expense,
                    COALESCE(
                        SUM(
                            CASE WHEN type = 'income' THEN amount ELSE -amount END
                        ),
                        0
                    ) AS current_balance,
                    COUNT(*) FILTER (
                        WHERE (%s::timestamptz IS NULL OR occurred_at >= %s)
                          AND (%s::timestamptz IS NULL OR occurred_at < %s)
                    ) AS transactions_count
                FROM transactions
                WHERE family_id = %s
                """,
                (
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    str(family_id),
                ),
            )
        else:
            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'income'
                              AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                              AND (%s::timestamptz IS NULL OR occurred_at < %s)
                        ),
                        0
                    ) AS total_income,
                    COALESCE(
                        SUM(amount) FILTER (
                            WHERE type = 'expense'
                              AND (%s::timestamptz IS NULL OR occurred_at >= %s)
                              AND (%s::timestamptz IS NULL OR occurred_at < %s)
                        ),
                        0
                    ) AS total_expense,
                    COALESCE(
                        SUM(
                            CASE WHEN type = 'income' THEN amount ELSE -amount END
                        ),
                        0
                    ) AS current_balance,
                    COUNT(*) FILTER (
                        WHERE (%s::timestamptz IS NULL OR occurred_at >= %s)
                          AND (%s::timestamptz IS NULL OR occurred_at < %s)
                    ) AS transactions_count
                FROM transactions
                WHERE user_id = %s AND family_id IS NULL
                """,
                (
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    start_dt,
                    start_dt,
                    end_dt,
                    end_dt,
                    str(user_id),
                ),
            )
        row = cursor.fetchone()

    total_income = Decimal(row["total_income"]).quantize(_TWO_PLACES)
    total_expense = Decimal(row["total_expense"]).quantize(_TWO_PLACES)
    period_balance = (total_income - total_expense).quantize(_TWO_PLACES)
    current_balance = Decimal(row["current_balance"]).quantize(_TWO_PLACES)

    return {
        "scope": "family" if family_id is not None else "personal",
        "family_id": family_id,
        "month": month,
        "total_income": total_income,
        "total_expense": total_expense,
        "period_balance": period_balance,
        "current_balance": current_balance,
        "transactions_count": int(row["transactions_count"]),
    }


def _fetch_accessible_transaction(
    cursor: Any,
    user_id: UUID,
    transaction_id: UUID,
    *,
    for_update: bool = False,
    require_write: bool = False,
) -> dict[str, Any]:
    if for_update:
        cursor.execute(
            """
            SELECT id, family_id, user_id, category_id, type, amount,
                   category, description, source, occurred_at, created_at
            FROM transactions
            WHERE id = %s
            FOR UPDATE
            """,
            (str(transaction_id),),
        )
    else:
        cursor.execute(
            """
            SELECT id, family_id, user_id, category_id, type, amount,
                   category, description, source, occurred_at, created_at
            FROM transactions
            WHERE id = %s
            """,
            (str(transaction_id),),
        )
    row = cursor.fetchone()
    if row is None:
        raise TransactionNotFoundError

    if row["family_id"] is not None:
        role = get_member_role(cursor, UUID(str(row["family_id"])), user_id)
        if role is None:
            raise TransactionNotFoundError
        if require_write and str(row["user_id"]) != str(user_id) and role != "owner":
            raise TransactionPermissionError
    elif str(row["user_id"]) != str(user_id):
        raise TransactionNotFoundError

    return dict(row)


def get_transaction(user_id: UUID, transaction_id: UUID) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        return _fetch_accessible_transaction(cursor, user_id, transaction_id)


def update_transaction(
    *,
    user_id: UUID,
    transaction_id: UUID,
    updates: dict[str, Any],
    provided_fields: set[str],
) -> dict[str, Any]:
    with get_db_cursor() as cursor:
        current = _fetch_accessible_transaction(
            cursor,
            user_id,
            transaction_id,
            for_update=True,
            require_write=True,
        )

        if str(current["source"]) != "manual" and (
            "type" in provided_fields or "amount" in provided_fields
        ):
            raise TransactionLinkedError

        new_type = (
            updates["type"]
            if "type" in provided_fields and updates["type"] is not None
            else str(current["type"])
        )
        new_amount = (
            Decimal(updates["amount"]).quantize(_TWO_PLACES)
            if "amount" in provided_fields and updates["amount"] is not None
            else Decimal(current["amount"]).quantize(_TWO_PLACES)
        )
        new_description = (
            updates["description"]
            if "description" in provided_fields and updates["description"] is not None
            else str(current["description"])
        )
        new_occurred_at = (
            updates["occurred_at"]
            if "occurred_at" in provided_fields and updates["occurred_at"] is not None
            else current["occurred_at"]
        )

        raw_cat_id = (
            updates["category_id"]
            if "category_id" in provided_fields
            else (
                UUID(str(current["category_id"]))
                if current["category_id"] is not None
                else None
            )
        )
        raw_cat_name = (
            updates["category"]
            if "category" in provided_fields
            else str(current["category"])
        )

        family_uuid = (
            UUID(str(current["family_id"]))
            if current["family_id"] is not None
            else None
        )
        resolved_cat_id, resolved_cat_name = _resolve_category(
            cursor,
            user_id=user_id,
            family_id=family_uuid,
            tx_type=new_type,
            category_id=raw_cat_id,
            category_name=raw_cat_name,
            allow_inactive=("category_id" not in provided_fields),
        )

        cursor.execute(
            """
            UPDATE transactions
            SET type = %s,
                amount = %s,
                category_id = %s,
                category = %s,
                description = %s,
                occurred_at = %s
            WHERE id = %s
            RETURNING id, family_id, user_id, category_id, type, amount,
                      category, description, source, occurred_at, created_at
            """,
            (
                new_type,
                new_amount,
                resolved_cat_id,
                resolved_cat_name,
                new_description,
                new_occurred_at,
                str(transaction_id),
            ),
        )
        updated = cursor.fetchone()

    if updated is None:
        raise TransactionNotFoundError
    return dict(updated)


def delete_transaction(user_id: UUID, transaction_id: UUID) -> None:
    with get_db_cursor() as cursor:
        _fetch_accessible_transaction(
            cursor,
            user_id,
            transaction_id,
            for_update=True,
            require_write=True,
        )
        try:
            cursor.execute(
                """
                DELETE FROM transactions
                WHERE id = %s
                """,
                (str(transaction_id),),
            )
        except errors.ForeignKeyViolation as exc:
            raise TransactionLinkedError from exc