from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class CategoryExpensePoint(BaseModel):
    category_id: UUID | None
    category_name: str
    color: str
    icon: str
    total: Decimal
    percentage: Decimal


class MonthlyCashflowPoint(BaseModel):
    month: str
    income: Decimal
    expense: Decimal
    net_savings: Decimal
    cumulative_balance: Decimal


class AnalyticsOverviewResponse(BaseModel):
    scope: Literal["personal", "family"]
    family_id: UUID | None
    month: str
    months_window: int
    total_category_expenses: Decimal
    total_goals_saved: Decimal
    expenses_by_category: list[CategoryExpensePoint]
    monthly_series: list[MonthlyCashflowPoint]