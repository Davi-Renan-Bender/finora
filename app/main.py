from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

import psycopg2
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import get_db_cursor
from app.core.security import verify_csrf_match
from app.routes.auth import router as auth_router
from app.routes.categories import router as categories_router
from app.routes.credit_cards import router as credit_cards_router
from app.routes.dashboard import router as dashboard_router
from app.routes.families import router as families_router
from app.routes.fixed_expenses import router as fixed_expenses_router
from app.routes.salary import router as salary_router
from app.routes.transactions import router as transactions_router

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_EXEMPT_PATHS = frozenset({"/api/auth/login", "/api/auth/register"})
DOCS_PATHS = frozenset({"/docs", "/redoc", "/docs/oauth2-redirect"})

STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)
DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def _is_same_origin(origin: str, host: str) -> bool:
    if not host:
        return False
    parsed = urlparse(origin)
    return (
        parsed.scheme in {"http", "https"}
        and parsed.netloc.lower() == host.lower()
    )


def _apply_security_headers(
    response: Response,
    path: str,
    is_production: bool,
) -> None:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = (
        "geolocation=(), microphone=(), camera=()"
    )
    response.headers["Content-Security-Policy"] = (
        DOCS_CSP if (not is_production and path in DOCS_PATHS) else STRICT_CSP
    )
    if is_production:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.is_production

    application = FastAPI(
        title="Finora API",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    @application.middleware("http")
    async def security_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path

        if request.method in UNSAFE_METHODS and path.startswith("/api/"):
            sec_fetch_site = request.headers.get("sec-fetch-site", "").lower()
            origin = request.headers.get("origin")
            host = request.headers.get("host", "")

            if sec_fetch_site == "cross-site" or (
                origin is not None and not _is_same_origin(origin, host)
            ):
                blocked = JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Origem da requisição não permitida."},
                )
                _apply_security_headers(blocked, path, is_prod)
                return blocked

            if (
                path not in CSRF_EXEMPT_PATHS
                and settings.session_cookie_name in request.cookies
            ):
                csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
                csrf_header = request.headers.get("x-csrf-token")
                if not verify_csrf_match(csrf_cookie, csrf_header):
                    blocked = JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={
                            "detail": "Falha na verificação de segurança (CSRF)."
                        },
                    )
                    _apply_security_headers(blocked, path, is_prod)
                    return blocked

        response = await call_next(request)
        _apply_security_headers(response, path, is_prod)
        return response

    application.include_router(auth_router)
    application.include_router(families_router)
    application.include_router(categories_router)
    application.include_router(transactions_router)
    application.include_router(salary_router)
    application.include_router(fixed_expenses_router)
    application.include_router(credit_cards_router)
    application.include_router(dashboard_router)

    @application.get("/health")
    def healthcheck() -> Response:
        try:
            with get_db_cursor() as cursor:
                cursor.execute("SELECT 1")
        except psycopg2.Error:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "error", "database": "unavailable"},
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "database": "ok"},
        )

    return application


app = create_app()