from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import decode_access_jwt
from app.services.auth_service import get_active_user_by_id


def get_current_user(request: Request) -> dict[str, Any]:
    settings = get_settings()
    encoded = request.cookies.get(settings.session_cookie_name)
    if not encoded:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Não autenticado.",
        )

    user_id: UUID | None = decode_access_jwt(encoded)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão inválida ou expirada.",
        )

    user = get_active_user_by_id(user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão inválida ou expirada.",
        )
    return user


CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]