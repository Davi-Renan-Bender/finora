from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class FixedExpenseCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    estimated_amount: Decimal = Field(
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    due_day: int = Field(ge=1, le=31)
    family_id: UUID | None = None
    category_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class FixedExpenseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    estimated_amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    due_day: int | None = Field(default=None, ge=1, le=31)
    category_id: UUID | None = None
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class FixedExpensePayRequest(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    paid_amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )


class FixedExpenseUnpayRequest(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class FixedExpenseItemResponse(BaseModel):
    id: UUID
    user_id: UUID
    family_id: UUID | None
    category_id: UUID | None
    category_name: str
    name: str
    estimated_amount: Decimal
    due_day: int
    due_date: date
    is_active: bool
    status: Literal["pending", "paid"]
    paid_amount: Decimal | None
    paid_at: datetime | None
    transaction_id: UUID | None


class FixedExpenseChecklistResponse(BaseModel):
    month: str
    scope: Literal["personal", "family"]
    family_id: UUID | None
    total_estimated: Decimal
    total_paid: Decimal
    total_pending: Decimal
    paid_count: int
    pending_count: int
    items: list[FixedExpenseItemResponse]


class FixedExpenseDeleteResponse(BaseModel):
    status: Literal["deleted", "archived"]
    message: str