from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class GoalCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target_amount: Decimal = Field(gt=Decimal("0"), max_digits=12, decimal_places=2)
    target_date: date | None = None
    family_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            msg = "O nome da meta deve ter pelo menos 2 caracteres."
            raise ValueError(msg)
        return cleaned


class GoalUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    target_amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=12,
        decimal_places=2,
    )
    target_date: date | None = None
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            msg = "O nome da meta deve ter pelo menos 2 caracteres."
            raise ValueError(msg)
        return cleaned


class GoalContributionCreateRequest(BaseModel):
    type: Literal["deposit", "withdrawal"]
    amount: Decimal = Field(gt=Decimal("0"), max_digits=12, decimal_places=2)
    note: str = Field(default="", max_length=255)
    contributed_at: datetime | None = None
    sync_transaction: bool = True

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        return value.strip()


class GoalContributionResponse(BaseModel):
    id: UUID
    goal_id: UUID
    user_id: UUID
    type: Literal["deposit", "withdrawal"]
    amount: Decimal
    note: str
    transaction_id: UUID | None
    contributed_at: datetime
    created_at: datetime


class GoalResponse(BaseModel):
    id: UUID
    user_id: UUID
    family_id: UUID | None
    name: str
    target_amount: Decimal
    target_date: date | None
    is_archived: bool
    saved_amount: Decimal
    remaining_amount: Decimal
    progress_percent: Decimal
    contributions_count: int
    status: Literal["in_progress", "completed"]
    created_at: datetime
    updated_at: datetime


class GoalDetailResponse(GoalResponse):
    contributions: list[GoalContributionResponse]


class GoalListResponse(BaseModel):
    scope: Literal["personal", "family"]
    family_id: UUID | None
    total_target: Decimal
    total_saved: Decimal
    items: list[GoalResponse]


class GoalContributionCreatedResponse(BaseModel):
    contribution: GoalContributionResponse
    goal: GoalResponse


class GoalDeleteResponse(BaseModel):
    status: Literal["deleted", "archived"]
    message: str