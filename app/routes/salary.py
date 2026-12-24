from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.salary import (
    SalaryConfirmationResponse,
    SalaryConfirmRequest,
    SalaryProfileResponse,
    SalaryProfileUpsertRequest,
    SalaryStatusResponse,
)
from app.services.family_service import FamilyAccessDeniedError
from app.services.salary_service import (
    SalaryAlreadyConfirmedError,
    SalaryProfileNotFoundError,
    confirm_salary_for_month,
    get_salary_status,
    upsert_salary_profile,
)

router = APIRouter(prefix="/api/salary", tags=["salary"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.put("/profile", response_model=SalaryProfileResponse)
def upsert_salary_profile_route(
    payload: SalaryProfileUpsertRequest,
    current_user: CurrentUser,
) -> SalaryProfileResponse:
    try:
        profile = upsert_salary_profile(
            user_id=UUID(str(current_user["id"])),
            gross_amount=payload.gross_amount,
            net_amount=payload.net_amount,
            payday_rule=payload.payday_rule,
            payday_value=payload.payday_value,
            business_days_mode=payload.business_days_mode,
            consider_national_holidays=payload.consider_national_holidays,
            family_id=payload.family_id,
            is_active=payload.is_active,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return SalaryProfileResponse(**profile)


@router.get("/status", response_model=SalaryStatusResponse)
def get_salary_status_route(
    current_user: CurrentUser,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> SalaryStatusResponse:
    data = get_salary_status(
        user_id=UUID(str(current_user["id"])),
        month=month,
    )
    return SalaryStatusResponse(**data)


@router.post(
    "/confirm",
    response_model=SalaryConfirmationResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_salary_route(
    payload: SalaryConfirmRequest,
    current_user: CurrentUser,
) -> SalaryConfirmationResponse:
    try:
        confirmation = confirm_salary_for_month(
            user_id=UUID(str(current_user["id"])),
            month=payload.month,
            confirmed_net_amount=payload.confirmed_net_amount,
            notes=payload.notes,
        )
    except SalaryProfileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Configure um perfil salarial ativo antes de confirmar.",
        ) from None
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Atualize seu perfil salarial: acesso à família revogado.",
        ) from None
    except SalaryAlreadyConfirmedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O salário deste mês já foi confirmado.",
        ) from None
    return SalaryConfirmationResponse(**confirmation)