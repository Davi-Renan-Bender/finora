from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    CategoryExpensePoint,
    MonthlyCashflowPoint,
)
from app.services.analytics_service import get_analytics_overview
from app.services.family_service import FamilyAccessDeniedError

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def get_analytics_overview_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
    months: Annotated[int, Query(ge=3, le=12)] = 6,
) -> AnalyticsOverviewResponse:
    try:
        overview = get_analytics_overview(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            month=month,
            months=months,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return AnalyticsOverviewResponse(
        scope=overview["scope"],
        family_id=overview["family_id"],
        month=overview["month"],
        months_window=overview["months_window"],
        total_category_expenses=overview["total_category_expenses"],
        total_goals_saved=overview["total_goals_saved"],
        expenses_by_category=[
            CategoryExpensePoint(**pt) for pt in overview["expenses_by_category"]
        ],
        monthly_series=[
            MonthlyCashflowPoint(**pt) for pt in overview["monthly_series"]
        ],
    )