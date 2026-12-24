from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.dependencies.auth import CurrentUser
from app.schemas.auth import MessageResponse
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyDetailResponse,
    FamilyJoinRequest,
    FamilyResponse,
)
from app.services.family_service import (
    AlreadyFamilyMemberError,
    FamilyAccessDeniedError,
    FamilyNotFoundError,
    FamilyOwnerRequiredError,
    SoleOwnerCannotLeaveError,
    create_family,
    get_family_detail,
    join_family_by_code,
    leave_family,
    list_user_families,
    rotate_invite_code,
)

router = APIRouter(prefix="/api/families", tags=["families"])


@router.post(
    "",
    response_model=FamilyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_family_route(
    payload: FamilyCreateRequest,
    current_user: CurrentUser,
) -> FamilyResponse:
    family = create_family(
        user_id=UUID(str(current_user["id"])),
        name=payload.name,
    )
    return FamilyResponse(**family)


@router.get("", response_model=list[FamilyResponse])
def list_families_route(current_user: CurrentUser) -> list[FamilyResponse]:
    families = list_user_families(user_id=UUID(str(current_user["id"])))
    return [FamilyResponse(**item) for item in families]


@router.post("/join", response_model=FamilyResponse)
def join_family_route(
    payload: FamilyJoinRequest,
    current_user: CurrentUser,
) -> FamilyResponse:
    try:
        family = join_family_by_code(
            user_id=UUID(str(current_user["id"])),
            invite_code=payload.invite_code,
        )
    except FamilyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Código de convite inválido.",
        ) from None
    except AlreadyFamilyMemberError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Você já participa desta família.",
        ) from None
    return FamilyResponse(**family)


@router.get("/{family_id}", response_model=FamilyDetailResponse)
def get_family_route(
    family_id: UUID,
    current_user: CurrentUser,
) -> FamilyDetailResponse:
    try:
        family = get_family_detail(
            family_id=family_id,
            user_id=UUID(str(current_user["id"])),
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except FamilyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Família não encontrada.",
        ) from None
    return FamilyDetailResponse(**family)


@router.post("/{family_id}/rotate-invite", response_model=FamilyResponse)
def rotate_invite_route(
    family_id: UUID,
    current_user: CurrentUser,
) -> FamilyResponse:
    try:
        family = rotate_invite_code(
            family_id=family_id,
            user_id=UUID(str(current_user["id"])),
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except FamilyOwnerRequiredError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o administrador da família pode gerar novo código.",
        ) from None
    except FamilyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Família não encontrada.",
        ) from None
    return FamilyResponse(**family)


@router.delete("/{family_id}/leave", response_model=MessageResponse)
def leave_family_route(
    family_id: UUID,
    current_user: CurrentUser,
) -> MessageResponse:
    try:
        leave_family(
            family_id=family_id,
            user_id=UUID(str(current_user["id"])),
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    except SoleOwnerCannotLeaveError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "O único administrador não pode sair enquanto houver "
                "outros membros."
            ),
        ) from None
    return MessageResponse(message="Você saiu da família com sucesso.")