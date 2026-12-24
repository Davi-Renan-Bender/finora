from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.auth import MessageResponse
from app.schemas.credit_card import (
    CreditCardCreateRequest,
    CreditCardDeleteResponse,
    CreditCardPurchaseCreateRequest,
    CreditCardPurchaseResponse,
    CreditCardResponse,
    CreditCardStatementPayRequest,
    CreditCardStatementPayResponse,
    CreditCardStatementResponse,
    CreditCardUpdateRequest,
)
from app.services.credit_card_service import (
    CreditCardCategoryError,
    CreditCardNotFoundError,
    CreditCardPermissionError,
    CreditCardPurchaseNotFoundError,
    CreditCardStateError,
    create_credit_card,
    create_credit_card_purchase,
    delete_credit_card,
    delete_credit_card_purchase,
    get_credit_card_statement,
    list_credit_cards,
    pay_credit_card_statement,
    update_credit_card,
)
from app.services.family_service import FamilyAccessDeniedError

router = APIRouter(prefix="/api/credit-cards", tags=["credit-cards"])

_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.post(
    "",
    response_model=CreditCardResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_credit_card_route(
    payload: CreditCardCreateRequest,
    current_user: CurrentUser,
) -> CreditCardResponse:
    try:
        card = create_credit_card(
            user_id=UUID(str(current_user["id"])),
            name=payload.name,
            last_four_digits=payload.last_four_digits,
            credit_limit=payload.credit_limit,
            closing_day=payload.closing_day,
            due_day=payload.due_day,
            family_id=payload.family_id,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return CreditCardResponse(**card)


@router.get("", response_model=list[CreditCardResponse])
def list_credit_cards_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[CreditCardResponse]:
    try:
        cards = list_credit_cards(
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
    return [CreditCardResponse(**card) for card in cards]


@router.delete("/purchases/{purchase_id}", response_model=MessageResponse)
def delete_credit_card_purchase_route(
    purchase_id: UUID,
    current_user: CurrentUser,
) -> MessageResponse:
    try:
        delete_credit_card_purchase(
            user_id=UUID(str(current_user["id"])),
            purchase_id=purchase_id,
        )
    except CreditCardPurchaseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compra no cartão não encontrada.",
        ) from None
    except CreditCardPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode excluir.",
        ) from None
    except CreditCardStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return MessageResponse(message="Compra removida com sucesso.")


@router.patch("/{card_id}", response_model=CreditCardResponse)
def update_credit_card_route(
    card_id: UUID,
    payload: CreditCardUpdateRequest,
    current_user: CurrentUser,
) -> CreditCardResponse:
    try:
        card = update_credit_card(
            user_id=UUID(str(current_user["id"])),
            card_id=card_id,
            updates=payload.model_dump(),
            provided_fields=set(payload.model_fields_set),
        )
    except CreditCardNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cartão de crédito não encontrado.",
        ) from None
    except CreditCardPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode alterar.",
        ) from None
    return CreditCardResponse(**card)


@router.delete("/{card_id}", response_model=CreditCardDeleteResponse)
def delete_credit_card_route(
    card_id: UUID,
    current_user: CurrentUser,
) -> CreditCardDeleteResponse:
    try:
        outcome = delete_credit_card(
            user_id=UUID(str(current_user["id"])),
            card_id=card_id,
        )
    except CreditCardNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cartão de crédito não encontrado.",
        ) from None
    except CreditCardPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador da família pode remover.",
        ) from None

    if outcome == "archived":
        return CreditCardDeleteResponse(
            status="archived",
            message="Cartão arquivado para preservar o histórico de faturas.",
        )
    return CreditCardDeleteResponse(
        status="deleted",
        message="Cartão removido com sucesso.",
    )


@router.post(
    "/{card_id}/purchases",
    response_model=CreditCardPurchaseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_credit_card_purchase_route(
    card_id: UUID,
    payload: CreditCardPurchaseCreateRequest,
    current_user: CurrentUser,
) -> CreditCardPurchaseResponse:
    try:
        purchase = create_credit_card_purchase(
            user_id=UUID(str(current_user["id"])),
            card_id=card_id,
            description=payload.description,
            total_amount=payload.total_amount,
            installments_count=payload.installments_count,
            purchased_at=payload.purchased_at,
            category_id=payload.category_id,
        )
    except CreditCardNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cartão de crédito não encontrado.",
        ) from None
    except CreditCardCategoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    except CreditCardStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return CreditCardPurchaseResponse(**purchase)


@router.get("/{card_id}/statement", response_model=CreditCardStatementResponse)
def get_credit_card_statement_route(
    card_id: UUID,
    current_user: CurrentUser,
    month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
) -> CreditCardStatementResponse:
    try:
        statement = get_credit_card_statement(
            user_id=UUID(str(current_user["id"])),
            card_id=card_id,
            month=month,
        )
    except CreditCardNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cartão de crédito não encontrado.",
        ) from None
    return CreditCardStatementResponse(**statement)


@router.post(
    "/{card_id}/statement/pay",
    response_model=CreditCardStatementPayResponse,
)
def pay_credit_card_statement_route(
    card_id: UUID,
    payload: CreditCardStatementPayRequest,
    current_user: CurrentUser,
) -> CreditCardStatementPayResponse:
    try:
        result = pay_credit_card_statement(
            user_id=UUID(str(current_user["id"])),
            card_id=card_id,
            month=payload.month,
        )
    except CreditCardNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cartão de crédito não encontrado.",
        ) from None
    except CreditCardStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return CreditCardStatementPayResponse(**result)