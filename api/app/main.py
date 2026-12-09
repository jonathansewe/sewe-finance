"""FastAPI application factory.

`create_app()` builds the app: error handlers, the Origin check, CORS, then
every router under /api/v1. A factory (instead of a module-level app only)
lets tests build a fresh app (with fresh rate-limit counters) per test.
Run locally with:
    uv run uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import install_error_handlers
from app.routers import (
    accounts,
    auth,
    categories,
    chat,
    health,
    imports,
    me,
    passkeys,
    receipts,
    reports,
    sessions,
    transactions,
    two_factor,
)
from app.routers import settings as settings_router
from app.security.origin import OriginCheckMiddleware
from app.security.rate_limit import RateLimiter

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="SEWE Finance API", version="0.6.0")
    install_error_handlers(app)
    app.state.limiter = RateLimiter()
    # Middleware added last runs first. Order on the way in: CORS (answers
    # preflights), then the Origin check, then the routes.
    # The Origin check decides what the API ACCEPTS (D-16).
    app.add_middleware(OriginCheckMiddleware, allowed_origins=settings.allowed_origin_list)
    # CORS decides which web pages may READ our responses. Different job,
    # so both stay.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origin_list,  # exact origins, never "*"
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    routers = (
        health,
        auth,
        two_factor,
        passkeys,
        me,
        sessions,
        settings_router,
        accounts,
        imports,
        transactions,
        categories,
        reports,
        receipts,
        chat,
    )
    for module in routers:
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
