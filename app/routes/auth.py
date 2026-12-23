from fastapi import APIRouter, HTTPException, Response, status

from app.core.security import clear_auth_cookies, set_auth_cookies
from app.dependencies.auth import CurrentUser
from app.schemas.auth import (
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    UserResponse,
)
from app.services.auth_service import (
    AccountLockedError,
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    authenticate_user,
    register_user,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest, response: Response) -> UserResponse:
    try:
        user = register_user(
            full_name=payload.full_name,
            email=str(payload.email),
            password=payload.password,
        )
    except EmailAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Não foi possível concluir o cadastro com os dados informados.",
        ) from None

    set_auth_cookies(response, user["id"])
    return UserResponse(**user)


@router.post("/login", response_model=UserResponse)
def login(payload: LoginRequest, response: Response) -> UserResponse:
    try:
        user = authenticate_user(
            email=str(payload.email),
            password=payload.password,
        )
    except AccountLockedError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Conta temporariamente bloqueada por excesso de tentativas. "
                "Aguarde alguns minutos e tente novamente."
            ),
        ) from None
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos.",
        ) from None

    set_auth_cookies(response, user["id"])
    return UserResponse(**user)


@router.post("/logout", response_model=MessageResponse)
def logout(response: Response) -> MessageResponse:
    clear_auth_cookies(response)
    return MessageResponse(message="Sessão encerrada com sucesso.")


@router.get("/me", response_model=UserResponse)
def read_me(current_user: CurrentUser) -> UserResponse:
    return UserResponse(**current_user)