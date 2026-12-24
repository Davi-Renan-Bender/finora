from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc"})

DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)

DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "font-src 'self' https://cdn.jsdelivr.net; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def _is_same_origin(
    raw_url: str,
    expected_scheme: str,
    expected_host: str,
) -> bool:
    parsed = urlsplit(raw_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return False
    return (
        parsed.scheme.lower() == expected_scheme
        and parsed.netloc.lower() == expected_host
    )


def _csrf_forbidden() -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": "Origem da requisição inválida ou ausente (CSRF)."},
    )


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in SAFE_METHODS:
            return await call_next(request)

        settings = get_settings()
        expected_host = request.headers.get("host", "").strip().lower()
        if not expected_host:
            return _csrf_forbidden()

        expected_scheme = (
            "https" if settings.is_production else request.url.scheme.lower()
        )

        origin = request.headers.get("origin")
        referer = request.headers.get("referer")

        if origin is not None:
            if not _is_same_origin(origin, expected_scheme, expected_host):
                return _csrf_forbidden()
        elif referer is not None:
            if not _is_same_origin(referer, expected_scheme, expected_host):
                return _csrf_forbidden()
        elif settings.session_cookie_name in request.cookies:
            return _csrf_forbidden()

        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        settings = get_settings()
        response = await call_next(request)

        if not settings.is_production and request.url.path in DOCS_PATHS:
            csp = DOCS_CSP
        else:
            csp = DEFAULT_CSP

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy",
            "strict-origin-when-cross-origin",
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        response.headers.setdefault("Content-Security-Policy", csp)

        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")

        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )

        return response