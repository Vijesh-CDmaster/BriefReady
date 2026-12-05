"""FastAPI application entrypoint for BriefReady Studio."""

import secrets
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.db.session import reset_db_state


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle."""
    yield
    reset_db_state()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging("DEBUG" if resolved_settings.debug else "INFO")

    if resolved_settings.app_env == "production" and (
        resolved_settings.security_secret_key is None
        or not resolved_settings.security_secret_key.get_secret_value()
    ):
        raise RuntimeError(
            "SECURITY_SECRET_KEY must be configured in production for CSRF protection."
        )

    if resolved_settings.security_secret_key is None or not (
        resolved_settings.security_secret_key.get_secret_value()
    ):
        # Local development convenience: an ephemeral key keeps CSRF protection
        # working without requiring a secret in .env. Production is rejected
        # above, so this can never silently apply to a deployed environment.
        from pydantic import SecretStr

        resolved_settings.security_secret_key = SecretStr(secrets.token_urlsafe(48))

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        openapi_url=f"{resolved_settings.api_v1_prefix}/openapi.json",
        docs_url=f"{resolved_settings.api_v1_prefix}/docs",
        redoc_url=f"{resolved_settings.api_v1_prefix}/redoc",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    register_error_handlers(app)

    # Rejects unsafe cookie-authenticated requests that lack a valid CSRF
    # token. Requests without a session cookie are unaffected.
    app.add_middleware(CSRFMiddleware, settings=resolved_settings)

    if resolved_settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(api_router, prefix=resolved_settings.api_v1_prefix)
    return app


app = create_app()
