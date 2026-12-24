from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies.auth import CurrentUser
from app.schemas.auth import MessageResponse
from app.schemas.goal import (
    GoalContributionCreatedResponse,
    GoalContributionCreateRequest,
    GoalContributionResponse,
    GoalCreateRequest,
    GoalDeleteResponse,
    GoalDetailResponse,
    GoalListResponse,
    GoalResponse,
    GoalUpdateRequest,
)
from app.services.family_service import FamilyAccessDeniedError
from app.services.goal_service import (
    ContributionNotFoundError,
    GoalArchivedError,
    GoalNotFoundError,
    GoalPermissionError,
    InsufficientGoalBalanceError,
    add_contribution,
    create_goal,
    delete_contribution,
    delete_goal,
    get_goal_detail,
    list_goals,
    update_goal,
)

router = APIRouter(prefix="/api/goals", tags=["goals"])


@router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal_route(
    payload: GoalCreateRequest,
    current_user: CurrentUser,
) -> GoalResponse:
    try:
        goal = create_goal(
            user_id=UUID(str(current_user["id"])),
            name=payload.name,
            target_amount=payload.target_amount,
            target_date=payload.target_date,
            family_id=payload.family_id,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return GoalResponse(**goal)


@router.get("", response_model=GoalListResponse)
def list_goals_route(
    current_user: CurrentUser,
    family_id: Annotated[UUID | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> GoalListResponse:
    try:
        result = list_goals(
            user_id=UUID(str(current_user["id"])),
            family_id=family_id,
            include_archived=include_archived,
        )
    except FamilyAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem acesso a esta família.",
        ) from None
    return GoalListResponse(
        scope=result["scope"],
        family_id=result["family_id"],
        total_target=result["total_target"],
        total_saved=result["total_saved"],
        items=[GoalResponse(**item) for item in result["items"]],
    )


@router.get("/{goal_id}", response_model=GoalDetailResponse)
def get_goal_detail_route(
    goal_id: UUID,
    current_user: CurrentUser,
) -> GoalDetailResponse:
    try:
        detail = get_goal_detail(
            user_id=UUID(str(current_user["id"])),
            goal_id=goal_id,
        )
    except GoalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meta não encontrada.",
        ) from None
    return GoalDetailResponse(**detail)


@router.patch("/{goal_id}", response_model=GoalResponse)
def update_goal_route(
    goal_id: UUID,
    payload: GoalUpdateRequest,
    current_user: CurrentUser,
) -> GoalResponse:
    try:
        goal = update_goal(
            user_id=UUID(str(current_user["id"])),
            goal_id=goal_id,
            updates=payload.model_dump(),
            provided_fields=set(payload.model_fields_set),
        )
    except GoalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meta não encontrada.",
        ) from None
    except GoalPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o criador da meta ou administrador da família pode editar.",
        ) from None
    return GoalResponse(**goal)


@router.delete("/{goal_id}", response_model=GoalDeleteResponse)
def delete_goal_route(
    goal_id: UUID,
    current_user: CurrentUser,
) -> GoalDeleteResponse:
    try:
        outcome = delete_goal(
            user_id=UUID(str(current_user["id"])),
            goal_id=goal_id,
        )
    except GoalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meta não encontrada.",
        ) from None
    except GoalPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o criador da meta ou administrador da família pode remover.",
        ) from None
    if outcome == "archived":
        return GoalDeleteResponse(
            status="archived",
            message="Meta arquivada para preservar o histórico de aportes.",
        )
    return GoalDeleteResponse(
        status="deleted",
        message="Meta removida com sucesso.",
    )


@router.post(
    "/{goal_id}/contributions",
    response_model=GoalContributionCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_contribution_route(
    goal_id: UUID,
    payload: GoalContributionCreateRequest,
    current_user: CurrentUser,
) -> GoalContributionCreatedResponse:
    try:
        result = add_contribution(
            user_id=UUID(str(current_user["id"])),
            goal_id=goal_id,
            contrib_type=payload.type,
            amount=payload.amount,
            note=payload.note,
            contributed_at=payload.contributed_at,
            sync_transaction=payload.sync_transaction,
        )
    except GoalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meta não encontrada.",
        ) from None
    except GoalArchivedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Não é possível movimentar uma meta arquivada.",
        ) from None
    except InsufficientGoalBalanceError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Saldo insuficiente na meta para este resgate.",
        ) from None
    return GoalContributionCreatedResponse(
        contribution=GoalContributionResponse(**result["contribution"]),
        goal=GoalResponse(**result["goal"]),
    )


@router.delete(
    "/{goal_id}/contributions/{contribution_id}",
    response_model=MessageResponse,
)
def delete_contribution_route(
    goal_id: UUID,
    contribution_id: UUID,
    current_user: CurrentUser,
) -> MessageResponse:
    try:
        delete_contribution(
            user_id=UUID(str(current_user["id"])),
            goal_id=goal_id,
            contribution_id=contribution_id,
        )
    except GoalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meta não encontrada.",
        ) from None
    except ContributionNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Movimentação não encontrada.",
        ) from None
    except GoalPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sem permissão para remover esta movimentação.",
        ) from None
    except InsufficientGoalBalanceError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Não é possível remover este aporte pois o saldo ficaria negativo.",
        ) from None
    return MessageResponse(message="Movimentação removida com sucesso.")