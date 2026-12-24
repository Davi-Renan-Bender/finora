from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class CreditCardCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    last_four_digits: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    credit_limit: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    closing_day: int = Field(ge=1, le=31)
    due_day: int = Field(ge=1, le=31)
    family_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class CreditCardUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    last_four_digits: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    credit_limit: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    closing_day: int | None = Field(default=None, ge=1, le=31)
    due_day: int | None = Field(default=None, ge=1, le=31)
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class CreditCardResponse(BaseModel):
    id: UUID
    user_id: UUID
    family_id: UUID | None
    name: str
    last_four_digits: str | None
    credit_limit: Decimal | None
    closing_day: int
    due_day: int
    is_active: bool
    open_statement_total: Decimal
    total_unpaid: Decimal
    created_at: datetime


class CreditCardDeleteResponse(BaseModel):
    status: Literal["deleted", "archived"]
    message: str


class CreditCardPurchaseCreateRequest(BaseModel):
    description: str = Field(min_length=2, max_length=255)
    total_amount: Decimal = Field(
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    installments_count: int = Field(default=1, ge=1, le=60)
    purchased_at: date | None = None
    category_id: UUID | None = None

    @field_validator("description", mode="before")
    @classmethod
    def strip_description(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def validate_min_per_installment(self) -> "CreditCardPurchaseCreateRequest":
        total_cents = int((self.total_amount * 100).to_integral_value())
        if total_cents < self.installments_count:
            msg = "O valor total deve ser de pelo menos R$ 0,01 por parcela."
            raise ValueError(msg)
        return self


class InstallmentResponse(BaseModel):
    id: UUID
    purchase_id: UUID
    installment_number: int
    installments_count: int
    description: str
    category_name: str
    purchased_at: date
    amount: Decimal
    statement_month: date
    due_date: date
    is_paid: bool
    paid_at: datetime | None


class CreditCardPurchaseResponse(BaseModel):
    id: UUID
    credit_card_id: UUID
    user_id: UUID
    family_id: UUID | None
    category_id: UUID | None
    category_name: str
    description: str
    total_amount: Decimal
    installments_count: int
    purchased_at: date
    created_at: datetime
    installments: list[InstallmentResponse]


class CreditCardStatementResponse(BaseModel):
    card_id: UUID
    card_name: str
    month: str
    due_date: date
    total_amount: Decimal
    paid_amount: Decimal
    unpaid_amount: Decimal
    status: Literal["empty", "open", "partial", "paid"]
    installments: list[InstallmentResponse]


class CreditCardStatementPayRequest(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class CreditCardStatementPayResponse(BaseModel):
    card_id: UUID
    month: str
    paid_installments_count: int
    paid_amount: Decimal
    transaction_id: UUID