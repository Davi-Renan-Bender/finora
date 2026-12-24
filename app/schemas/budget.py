from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class BudgetUpsertRequest(BaseModel):
    category_id: UUID
    monthly_limit: Decimal = Field(gt=Decimal("0"), max_digits=12, decimal_places=2)
    family_id: UUID | None = None


class BudgetItemResponse(BaseModel):
    id: UUID
    user_id: UUID
    family_id: UUID | None
    category_id: UUID
    category_name: str
    category_color: str
    category_icon: str
    monthly_limit: Decimal
    spent_amount: Decimal
    remaining_amount: Decimal
    percent_used: Decimal
    alert_level: Literal["ok", "warning", "exceeded"]
    created_at: datetime
    updated_at: datetime


class BudgetListResponse(BaseModel):
    scope: Literal["personal", "family"]
    family_id: UUID | None
    month: str
    total_limit: Decimal
    total_spent: Decimal
    items: list[BudgetItemResponse]