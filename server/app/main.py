"""Application factory: ``create_app(settings=None)`` and ``app = create_app()``."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import APP_NAME, APP_VERSION
from .auth import extract_bearer_token
from .cleanup import cleanup_loop
from .config import Settings
from .db import Database, utc_now
from .errors import ApiError, validation_error_from_pydantic
from .ratelimit import SlidingWindowLimiter
from .routes import api_keys as api_key_routes
from .routes import auth as auth_routes
from .routes import messages as message_routes
from .routes import notify as notify_routes
from .routes import settings as settings_routes
from .routes import sources as source_routes
from .scheduler import scheduler_loop
from .security import generate_admin_password, hash_password
from .ws import ConnectionManager, router as ws_router

logger = logging.getLogger("unotify.main")

API_PREFIX = "/api"
RESERVED_SPA_PREFIXES = ("api", "healthz", "docs", "redoc", "openapi.json", "assets")

_HTTP_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "bad_request",
    409: "validation_error",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
}


def _ensure_nosniff(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


async def ensure_admin(db: Database, settings: Settings) -> None:
    """Create the initial administrator when the ``users`` table is empty."""
    row = await db.fetchone("SELECT COUNT(*) AS c FROM users")
    if row is not None and int(row["c"]) > 0:
        return
    username = settings.admin_username or "admin"
    password = settings.admin_password
    generated = False
    if not password:
        password = generate_admin_password(16)
        generated = True
    await db.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, hash_password(password), utc_now()),
    )
    if generated:
        # Printed exactly once (only when the users table was empty and no password was configured).
        logger.warning("INITIAL ADMIN PASSWORD: %s", password)
    else:
        logger.info("initial admin user created: %s", username)


def resolve_static_dir(settings: Settings) -> Path:
    """Resolve ``UNOTIFY_STATIC_DIR``: absolute as-is, otherwise relative to the server root
    (``<server>/app/static`` for the default ``app/static``) with the package dir as fallback."""
    raw = Path(settings.static_dir)
    if raw.is_absolute():
        return raw
    package_dir = Path(__file__).resolve().parent  # <server>/app
    server_root = package_dir.parent  # <server>
    candidate = (server_root / raw).resolve()
    if candidate.exists():
        return candidate
    fallback = (package_dir / raw).resolve()
    return fallback if fallback.exists() else candidate


def _client_host(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a fully wired FastAPI application (tests pass their own ``Settings``)."""
    effective = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        db = Database(effective.db_path)
        await db.connect()
        application.state.db = db
        try:
            await ensure_admin(db, effective)
            application.state.ws_hub = ConnectionManager(ping_interval=effective.ws_ping_seconds)
            application.state.source_limiter = SlidingWindowLimiter(effective.rate_limit_per_min, 60.0)
            application.state.login_limiter = SlidingWindowLimiter(effective.login_max_failures_per_min, 60.0)
            application.state.session_limiter = SlidingWindowLimiter(effective.session_rate_limit_per_min, 60.0)
            cleanup_task = asyncio.create_task(
                cleanup_loop(db, effective.retention_days), name="unotify-cleanup"
            )
            application.state.cleanup_task = cleanup_task
            scheduler_task = asyncio.create_task(
                scheduler_loop(db, application.state.ws_hub, effective.scheduler_interval_seconds),
                name="unotify-scheduler",
            )
            application.state.scheduler_task = scheduler_task
            try:
                yield
            finally:
                scheduler_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await scheduler_task
                cleanup_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await cleanup_task
                hub: ConnectionManager = application.state.ws_hub
                await hub.close_all()
        finally:
            await db.close()

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="万能通知 Universal Notice API (see docs/02-架构与接口契约.md)",
        lifespan=lifespan,
    )
    app.state.settings = effective

    # ------------------------------------------------------------------ middleware

    @app.middleware("http")
    async def api_guard(request: Request, call_next: Callable[[Request], Any]) -> Response:
        path = request.url.path
        is_api = path.startswith(API_PREFIX + "/") or path == API_PREFIX
        if is_api:
            token = extract_bearer_token(request)
            limiter: SlidingWindowLimiter | None = getattr(request.app.state, "session_limiter", None)
            if token is not None and token.startswith("un_") and limiter is not None:
                allowed, retry_after = await limiter.allow(f"session:{_client_host(request)}")
                if not allowed:
                    response = ApiError(
                        429,
                        "rate_limited",
                        "session rate limit exceeded",
                        headers={"Retry-After": str(retry_after)},
                    ).to_response()
                    return _ensure_nosniff(response)
        response = await call_next(request)
        if is_api:
            _ensure_nosniff(response)
        return response

    # Added after the guard so CORS stays the outermost middleware (headers on every response).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=effective.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )

    # ------------------------------------------------------------------ exception handlers

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return exc.to_response()

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return validation_error_from_pydantic(exc).to_response()

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, "bad_request")
        return JSONResponse(
            {"error": {"code": code, "message": str(exc.detail)}},
            status_code=exc.status_code,
            headers=dict(getattr(exc, "headers", None) or {}),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            {"error": {"code": "internal_error", "message": "internal server error"}}, status_code=500
        )

    # ------------------------------------------------------------------ routes

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": APP_VERSION, "time": utc_now()}

    app.include_router(auth_routes.router)
    app.include_router(source_routes.router)
    app.include_router(api_key_routes.router)
    app.include_router(notify_routes.router)
    app.include_router(message_routes.router)
    app.include_router(settings_routes.router)
    app.include_router(ws_router)

    # ------------------------------------------------------------------ static console hosting

    static_dir = resolve_static_dir(effective)
    index_file = static_dir / "index.html"
    if index_file.is_file():
        app.mount(
            "/assets",
            StaticFiles(directory=str(static_dir / "assets"), check_dir=False),
            name="assets",
        )

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str) -> Response:
            head = full_path.split("/", 1)[0]
            if head in RESERVED_SPA_PREFIXES:
                raise ApiError(404, "not_found", "not found")
            return FileResponse(index_file)

        logger.info("serving console from %s", static_dir)
    else:

        @app.get("/", include_in_schema=False)
        async def root() -> dict[str, str]:
            return {"name": APP_NAME, "version": APP_VERSION, "message": "console not built"}

    return app


app = create_app()
