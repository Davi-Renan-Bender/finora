from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class DashboardSalaryCard(BaseModel):
    has_profile: bool
    is_confirmed: bool
    should_prompt_confirmation: bool
    expected_payday: date | None
    expected_net_amount: Decimal | None


class DashboardSummaryResponse(BaseModel):
    scope: Literal["personal", "family"]
    family_id: UUID | None
    month: str
    current_balance: Decimal
    month_income: Decimal
    month_expense: Decimal
    pending_fixed_expenses: Decimal
    paid_fixed_expenses: Decimal
    pending_fixed_count: int
    open_credit_card_bills: Decimal
    paid_credit_card_bills: Decimal
    total_committed: Decimal
    projected_free_balance: Decimal
    expected_salary_pending: Decimal
    projected_balance_with_salary: Decimal
    salary_card: DashboardSalaryCard