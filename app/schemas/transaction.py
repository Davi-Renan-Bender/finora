from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class TransactionCreateRequest(BaseModel):
    type: Literal["income", "expense"]
    amount: Decimal = Field(
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    family_id: UUID | None = None
    category_id: UUID | None = None
    category: str | None = Field(default=None, min_length=1, max_length=50)
    description: str = Field(default="", max_length=255)
    occurred_at: datetime | None = None

    @field_validator("category", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class TransactionUpdateRequest(BaseModel):
    type: Literal["income", "expense"] | None = None
    amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    category_id: UUID | None = None
    category: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=255)
    occurred_at: datetime | None = None

    @field_validator("category", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class TransactionResponse(BaseModel):
    id: UUID
    family_id: UUID | None
    user_id: UUID
    category_id: UUID | None
    type: Literal["income", "expense"]
    amount: Decimal
    category: str
    description: str
    source: Literal[
        "manual",
        "salary",
        "fixed_expense",
        "credit_card_bill",
        "goal",
    ]
    occurred_at: datetime
    created_at: datetime


class TransactionListResponse(BaseModel):
    items: list[TransactionResponse]
    total: int
    limit: int
    offset: int


class BalanceResponse(BaseModel):
    scope: Literal["personal", "family"]
    family_id: UUID | None
    month: str | None
    total_income: Decimal
    total_expense: Decimal
    period_balance: Decimal
    current_balance: Decimal
    transactions_count: int