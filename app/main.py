from fastapi import FastAPI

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


def create_app() -> FastAPI:
    settings = get_settings()
    is_production = settings.app_env == "production"

    application = FastAPI(
        title="Finora API",
        version="0.5.0",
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

    @application.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()