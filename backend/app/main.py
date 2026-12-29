import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.api import auth, chat, collections, documents, generated, insights, users
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging, request_id_var
from app.schemas import ErrorResponse

logger = logging.getLogger("app.request")


def _error(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    headers = {"Retry-After": str(details["retry_after"])} if details and "retry_after" in details else None
    return JSONResponse(
        {"error": {"code": code, "message": message, "details": details}}, status_code=status, headers=headers
    )


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(json_output=settings.is_production, secrets=settings.secrets)
    if settings.is_production:
        for gap in settings.production_gaps():
            logger.warning("Production check: %s", gap)
    app = FastAPI(
        title="DocuMind AI",
        version="1.0.0",
        description="Upload documents, ask questions and get answers with checkable sources.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        responses={"4XX": {"model": ErrorResponse}},
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid.uuid4().hex[:12]
        request_id_var.set(request_id)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path != "/api/health":
            # The path only: query strings can hold search text from private documents.
            elapsed = (time.perf_counter() - started) * 1000
            logger.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code, elapsed)
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field names and reasons only. The submitted values may include a password.
        fields = {".".join(str(p) for p in e["loc"][1:]) or "body": e["msg"] for e in exc.errors()}
        name, reason = next(iter(fields.items()))
        return _error(422, "invalid_input", f"{name}: {reason}", {"fields": fields})

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error")
        return _error(500, "internal_error", "Something went wrong on the server. Try again.")

    for module in (auth, users, documents, collections, chat, generated, insights):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
