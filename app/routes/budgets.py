from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.auth import MessageResponse
from app.schemas.budget import (
    BudgetItemResponse,
    BudgetListResponse,
    BudgetUpsertRequest,
)
from app.services.budget_service import (
    BudgetNotFoundError,
    BudgetPermissionError,
    delete_budget,
    list_budgets,
    upsert_budget,
)
from app.services.family_service import FamilyAccessDeniedError
from app.services.transaction_service import InvalidCategoryError

router = APIRouter(prefix="/api/budgets", tags=["budgets"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.put("", response_model=BudgetItemResponse)
def upsert_budget_route(
    payload: BudgetUpsertRequest,
    current_user: CurrentUser,
) -> BudgetItemResponse:
    try:
        item = upsert_budget(
            user_id=UUID(str(current_user["id"])),
            category_id=payload.category_id,
            monthly_limit=payload.monthly_limit,
            family_id=payload.family_id,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except InvalidCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    return BudgetItemResponse(**item)


@router.get("", response_model=BudgetListResponse)
def list_budgets_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> BudgetListResponse:
    try:
        result = list_budgets(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            month=month,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return BudgetListResponse(
        scope=result["scope"],
        family_id=result["family_id"],
        month=result["month"],
        total_limit=result["total_limit"],
        total_spent=result["total_spent"],
        items=[BudgetItemResponse(**item) for item in result["items"]],
    )


@router.delete("/{budget_id}", response_model=MessageResponse)
def delete_budget_route(
    budget_id: UUID,
    current_user: CurrentUser,
) -> MessageResponse:
    try:
        delete_budget(
            user_id=UUID(str(current_user["id"])),
            budget_id=budget_id,
        )
    except BudgetNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Limite não encontrado.",
        ) from None
    except BudgetPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode remover.",
        ) from None
    return MessageResponse(message="Limite mensal removido com sucesso.")