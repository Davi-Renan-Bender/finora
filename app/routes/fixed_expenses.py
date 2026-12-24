from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.fixed_expense import (
    FixedExpenseChecklistResponse,
    FixedExpenseCreateRequest,
    FixedExpenseDeleteResponse,
    FixedExpenseItemResponse,
    FixedExpensePayRequest,
    FixedExpenseUnpayRequest,
    FixedExpenseUpdateRequest,
)
from app.services.family_service import FamilyAccessDeniedError
from app.services.fixed_expense_service import (
    FixedExpenseCategoryError,
    FixedExpenseNotFoundError,
    FixedExpensePaymentStateError,
    FixedExpensePermissionError,
    create_fixed_expense,
    delete_fixed_expense,
    list_fixed_expenses_checklist,
    pay_fixed_expense,
    unpay_fixed_expense,
    update_fixed_expense,
)

router = APIRouter(prefix="/api/fixed-expenses", tags=["fixed-expenses"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.post(
    "",
    response_model=FixedExpenseItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_fixed_expense_route(
    payload: FixedExpenseCreateRequest,
    current_user: CurrentUser,
) -> FixedExpenseItemResponse:
    try:
        item = create_fixed_expense(
            user_id=UUID(str(current_user["id"])),
            name=payload.name,
            estimated_amount=payload.estimated_amount,
            due_day=payload.due_day,
            family_id=payload.family_id,
            category_id=payload.category_id,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except FixedExpenseCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    return FixedExpenseItemResponse(**item)


@router.get("", response_model=FixedExpenseChecklistResponse)
def list_fixed_expenses_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
    include_inactive: Annotated[bool, Query()] = False,
) -> FixedExpenseChecklistResponse:
    try:
        checklist = list_fixed_expenses_checklist(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            month=month,
            include_inactive=include_inactive,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return FixedExpenseChecklistResponse(**checklist)


@router.patch("/{fixed_expense_id}", response_model=FixedExpenseItemResponse)
def update_fixed_expense_route(
    fixed_expense_id: UUID,
    payload: FixedExpenseUpdateRequest,
    current_user: CurrentUser,
) -> FixedExpenseItemResponse:
    try:
        item = update_fixed_expense(
            user_id=UUID(str(current_user["id"])),
            fixed_expense_id=fixed_expense_id,
            updates=payload.model_dump(),
            provided_fields=set(payload.model_fields_set),
        )
    except FixedExpenseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Despesa fixa não encontrada.",
        ) from None
    except FixedExpensePermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode alterar.",
        ) from None
    except FixedExpenseCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    return FixedExpenseItemResponse(**item)


@router.delete("/{fixed_expense_id}", response_model=FixedExpenseDeleteResponse)
def delete_fixed_expense_route(
    fixed_expense_id: UUID,
    current_user: CurrentUser,
) -> FixedExpenseDeleteResponse:
    try:
        outcome = delete_fixed_expense(
            user_id=UUID(str(current_user["id"])),
            fixed_expense_id=fixed_expense_id,
        )
    except FixedExpenseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Despesa fixa não encontrada.",
        ) from None
    except FixedExpensePermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode remover.",
        ) from None

    if outcome == "archived":
        return FixedExpenseDeleteResponse(
            status="archived",
            message="Despesa fixa arquivada para preservar o histórico mensal.",
        )
    return FixedExpenseDeleteResponse(
        status="deleted",
        message="Despesa fixa removida com sucesso.",
    )


@router.post("/{fixed_expense_id}/pay", response_model=FixedExpenseItemResponse)
def pay_fixed_expense_route(
    fixed_expense_id: UUID,
    payload: FixedExpensePayRequest,
    current_user: CurrentUser,
) -> FixedExpenseItemResponse:
    try:
        item = pay_fixed_expense(
            user_id=UUID(str(current_user["id"])),
            fixed_expense_id=fixed_expense_id,
            month=payload.month,
            paid_amount=payload.paid_amount,
        )
    except FixedExpenseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Despesa fixa não encontrada.",
        ) from None
    except FixedExpensePaymentStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return FixedExpenseItemResponse(**item)


@router.post("/{fixed_expense_id}/unpay", response_model=FixedExpenseItemResponse)
def unpay_fixed_expense_route(
    fixed_expense_id: UUID,
    payload: FixedExpenseUnpayRequest,
    current_user: CurrentUser,
) -> FixedExpenseItemResponse:
    try:
        item = unpay_fixed_expense(
            user_id=UUID(str(current_user["id"])),
            fixed_expense_id=fixed_expense_id,
            month=payload.month,
        )
    except FixedExpenseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Despesa fixa não encontrada.",
        ) from None
    except FixedExpensePermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sem permissão para estornar este pagamento.",
        ) from None
    except FixedExpensePaymentStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return FixedExpenseItemResponse(**item)