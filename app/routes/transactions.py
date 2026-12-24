from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.dependencies.auth import CurrentUser
from app.schemas.auth import MessageResponse
from app.schemas.transaction import (
    BalanceResponse,
    TransactionCreateRequest,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdateRequest,
)
from app.services.family_service import FamilyAccessDeniedError
from app.services.transaction_service import (
    InvalidCategoryError,
    TransactionLinkedError,
    TransactionNotFoundError,
    TransactionPermissionError,
    create_transaction,
    delete_transaction,
    export_transactions_csv,
    get_balance,
    get_transaction,
    list_transactions,
    update_transaction,
)

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.post(
    "",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_transaction_route(
    payload: TransactionCreateRequest,
    current_user: CurrentUser,
) -> TransactionResponse:
    try:
        tx = create_transaction(
            user_id=UUID(str(current_user["id"])),
            tx_type=payload.type,
            amount=payload.amount,
            family_id=payload.family_id,
            category_id=payload.category_id,
            category_name=payload.category,
            description=payload.description,
            occurred_at=payload.occurred_at,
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
    return TransactionResponse(**tx)


@router.get("", response_model=TransactionListResponse)
def list_transactions_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    tx_type: Annotated[
        Literal["income", "expense"] | None,
        Query(alias="type"),
    ] = None,
    category_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TransactionListResponse:
    try:
        result = list_transactions(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            tx_type=tx_type,
            category_id=category_id,
            month=month,
            limit=limit,
            offset=offset,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return TransactionListResponse(
        items=[TransactionResponse(**item) for item in result["items"]],
        total=result["total"],
        limit=result["limit"],
        offset=result["offset"],
    )


@router.get("/balance", response_model=BalanceResponse)
def get_balance_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> BalanceResponse:
    try:
        balance = get_balance(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            month=month,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return BalanceResponse(**balance)


@router.get("/export")
def export_transactions_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    tx_type: Annotated[
        Literal["income", "expense"] | None,
        Query(alias="type"),
    ] = None,
    category_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> Response:
    try:
        filename, csv_content = export_transactions_csv(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            tx_type=tx_type,
            category_id=category_id,
            month=month,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None

    return Response(
        content=csv_content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction_route(
    transaction_id: UUID,
    current_user: CurrentUser,
) -> TransactionResponse:
    try:
        tx = get_transaction(
            user_id=UUID(str(current_user["id"])),
            transaction_id=transaction_id,
        )
    except TransactionNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transação não encontrada.",
        ) from None
    return TransactionResponse(**tx)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction_route(
    transaction_id: UUID,
    payload: TransactionUpdateRequest,
    current_user: CurrentUser,
) -> TransactionResponse:
    try:
        tx = update_transaction(
            user_id=UUID(str(current_user["id"])),
            transaction_id=transaction_id,
            updates=payload.model_dump(),
            provided_fields=set(payload.model_fields_set),
        )
    except TransactionNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transação não encontrada.",
        ) from None
    except TransactionPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode alterar.",
        ) from None
    except TransactionLinkedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Não é possível alterar valor ou tipo de transação "
                "gerada automaticamente."
            ),
        ) from None
    except InvalidCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    return TransactionResponse(**tx)


@router.delete("/{transaction_id}", response_model=MessageResponse)
def delete_transaction_route(
    transaction_id: UUID,
    current_user: CurrentUser,
) -> MessageResponse:
    try:
        delete_transaction(
            user_id=UUID(str(current_user["id"])),
            transaction_id=transaction_id,
        )
    except TransactionNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transação não encontrada.",
        ) from None
    except TransactionPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode excluir.",
        ) from None
    except TransactionLinkedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transação vinculada a outro módulo; não pode ser excluída.",
        ) from None
    return MessageResponse(message="Transação removida com sucesso.")