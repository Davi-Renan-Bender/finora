from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.middleware.security import CSRFProtectionMiddleware, SecurityHeadersMiddleware
from app.routes.analytics import router as analytics_router
from app.routes.auth import router as auth_router
from app.routes.budgets import router as budgets_router
from app.routes.categories import router as categories_router
from app.routes.credit_cards import router as credit_cards_router
from app.routes.dashboard import router as dashboard_router
from app.routes.families import router as families_router
from app.routes.fixed_expenses import router as fixed_expenses_router
from app.routes.goals import router as goals_router
from app.routes.salary import router as salary_router
from app.routes.transactions import router as transactions_router

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    settings = get_settings()
    is_production = settings.app_env == "production"

    application = FastAPI(
        title="Finora API",
        version="0.6.0",
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )

    application.add_middleware(CSRFProtectionMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)

    application.include_router(auth_router)
    application.include_router(families_router)
    application.include_router(categories_router)
    application.include_router(transactions_router)
    application.include_router(salary_router)
    application.include_router(fixed_expenses_router)
    application.include_router(credit_cards_router)
    application.include_router(dashboard_router)
    application.include_router(budgets_router)
    application.include_router(goals_router)
    application.include_router(analytics_router)

    application.mount(
        "/static",
        StaticFiles(directory=str(STATIC_DIR), check_dir=False),
        name="static",
    )

    @application.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @application.get("/manifest.json", include_in_schema=False)
    def serve_manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.json",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @application.get("/sw.js", include_in_schema=False)
    def serve_service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "Service-Worker-Allowed": "/",
            },
        )

    @application.get("/favicon.ico", include_in_schema=False)
    def serve_favicon() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "favicon.ico",
            media_type="image/x-icon",
        )

    @application.get("/apple-touch-icon.png", include_in_schema=False)
    def serve_apple_touch_icon() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "apple-touch-icon.png",
            media_type="image/png",
        )

    @application.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
