from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class SalaryProfileUpsertRequest(BaseModel):
    gross_amount: Decimal = Field(
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    net_amount: Decimal = Field(
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    payday_rule: Literal["fixed_day", "nth_business_day", "last_business_day"]
    payday_value: int | None = None
    business_days_mode: Literal["mon_fri", "mon_sat"] = "mon_fri"
    consider_national_holidays: bool = True
    family_id: UUID | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_rules(self) -> "SalaryProfileUpsertRequest":
        if self.net_amount > self.gross_amount:
            msg = "O salário líquido não pode ser maior que o salário bruto."
            raise ValueError(msg)

        if self.payday_rule == "last_business_day":
            if self.payday_value is not None:
                msg = "payday_value deve ser nulo para last_business_day."
                raise ValueError(msg)
        elif self.payday_rule == "fixed_day":
            if self.payday_value is None or not (1 <= self.payday_value <= 31):
                msg = "Para fixed_day, payday_value deve estar entre 1 e 31."
                raise ValueError(msg)
        elif self.payday_rule == "nth_business_day":
            max_day = 23 if self.business_days_mode == "mon_fri" else 27
            if self.payday_value is None or not (1 <= self.payday_value <= max_day):
                msg = (
                    f"Para nth_business_day ({self.business_days_mode}), "
                    f"payday_value deve estar entre 1 e {max_day}."
                )
                raise ValueError(msg)
        return self


class SalaryProfileResponse(BaseModel):
    id: UUID
    user_id: UUID
    family_id: UUID | None
    gross_amount: Decimal
    net_amount: Decimal
    payday_rule: Literal["fixed_day", "nth_business_day", "last_business_day"]
    payday_value: int | None
    business_days_mode: Literal["mon_fri", "mon_sat"]
    consider_national_holidays: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SalaryConfirmRequest(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    confirmed_net_amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
    )
    notes: str = Field(default="", max_length=255)

    @field_validator("notes", mode="before")
    @classmethod
    def strip_notes(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class SalaryConfirmationResponse(BaseModel):
    id: UUID
    salary_profile_id: UUID
    user_id: UUID
    reference_month: date
    expected_payday: date
    expected_net_amount: Decimal
    confirmed_net_amount: Decimal
    transaction_id: UUID | None
    notes: str
    confirmed_at: datetime


class SalaryStatusResponse(BaseModel):
    has_profile: bool
    reference_month: str
    expected_payday: date | None
    expected_net_amount: Decimal | None
    is_confirmed: bool
    should_prompt_confirmation: bool
    profile: SalaryProfileResponse | None
    confirmation: SalaryConfirmationResponse | None