from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryDeleteResponse,
    CategoryResponse,
    CategoryUpdateRequest,
)
from app.services.category_service import (
    CategoryAlreadyExistsError,
    CategoryNotFoundError,
    SystemCategoryProtectedError,
    create_category,
    delete_category,
    list_categories,
    update_category,
)
from app.services.family_service import FamilyAccessDeniedError

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("", response_model=list[CategoryResponse])
def list_categories_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    category_type: Annotated[
        Literal["income", "expense", "both"] | None,
        Query(alias="type"),
    ] = None,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[CategoryResponse]:
    try:
        items = list_categories(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            category_type=category_type,
            include_inactive=include_inactive,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return [CategoryResponse(**item) for item in items]


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_category_route(
    payload: CategoryCreateRequest,
    current_user: CurrentUser,
) -> CategoryResponse:
    try:
        item = create_category(
            user_id=UUID(str(current_user["id"])),
            name=payload.name,
            category_type=payload.type,
            color=payload.color,
            icon=payload.icon,
            family_id=payload.family_id,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except CategoryAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma categoria com esse nome e tipo.",
        ) from None
    return CategoryResponse(**item)


@router.patch("/{category_id}", response_model=CategoryResponse)
def update_category_route(
    category_id: UUID,
    payload: CategoryUpdateRequest,
    current_user: CurrentUser,
) -> CategoryResponse:
    try:
        item = update_category(
            user_id=UUID(str(current_user["id"])),
            category_id=category_id,
            name=payload.name,
            color=payload.color,
            icon=payload.icon,
            is_active=payload.is_active,
        )
    except SystemCategoryProtectedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Categorias padrão do sistema não podem ser alteradas.",
        ) from None
    except CategoryNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Categoria não encontrada.",
        ) from None
    except CategoryAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma categoria com esse nome e tipo.",
        ) from None
    return CategoryResponse(**item)


@router.delete("/{category_id}", response_model=CategoryDeleteResponse)
def delete_category_route(
    category_id: UUID,
    current_user: CurrentUser,
) -> CategoryDeleteResponse:
    try:
        outcome = delete_category(
            user_id=UUID(str(current_user["id"])),
            category_id=category_id,
        )
    except SystemCategoryProtectedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Categorias padrão do sistema não podem ser removidas.",
        ) from None
    except CategoryNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Categoria não encontrada.",
        ) from None

    if outcome == "archived":
        return CategoryDeleteResponse(
            status="archived",
            message="Categoria arquivada para preservar o histórico financeiro.",
        )
    return CategoryDeleteResponse(
        status="deleted",
        message="Categoria removida com sucesso.",
    )