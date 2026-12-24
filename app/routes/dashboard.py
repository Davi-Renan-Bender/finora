from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.dashboard import DashboardSummaryResponse
from app.services.dashboard_service import get_dashboard_summary
from app.services.family_service import FamilyAccessDeniedError

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary_route(
    current_user: CurrentUser,
    family_id: UUID | None = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> DashboardSummaryResponse:
    try:
        summary = get_dashboard_summary(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            month=month,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return DashboardSummaryResponse(**summary)