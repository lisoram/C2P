"""
FastAPI application entry point.

Responsibilities:
- Configure structured JSON logging (first, so every later import can log)
- Register routers
- Add request-logging middleware (logs method, path, status, duration, request_id)
- Fail loudly on startup if Postgres or MongoDB are unreachable
  (Qdrant and Gemini are checked on each /health call, not at startup,
   to keep startup fast and to let /health surface which one is actually down)
- Return RFC 7807-style error envelopes for 422 validation errors
"""

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import configure_logging, get_logger

# ── Logging must be configured before any other import that calls get_logger ──
configure_logging()
logger = get_logger(__name__)

from app.api.v1.router import router as v1_router  # noqa: E402  (import after logging)
from app.core.config import settings  # noqa: E402
from app.core.errors import (  # noqa: E402
    AppError,
    app_error_handler,
    error_body,
    http_exception_handler,
)
from app.openapi import install_openapi  # noqa: E402
from app.services.extraction.service import sweep_stale_uploads  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Module 1: background extractions don't survive a restart; fail the stuck ones.
    await sweep_stale_uploads()
    yield


# The API's own pages (/docs) are open routes, so they exist only on a developer's machine
_docs_pages = {} if settings.is_local else {"docs_url": None, "redoc_url": None, "openapi_url": None}

app = FastAPI(
    **_docs_pages,
    title="C2P API",
    version="0.1.0",
    description="Computer-Aided Process Planning – Module 0 scaffold",
    lifespan=lifespan,
)

# ── Standard error envelope for AppError (400/404/409/413) and framework errors ─
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)


# ── Anything else: 500 in the envelope. The details go to the log, never the response ─
async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Starlette runs this outermost, after the request middleware and CORS were skipped:
    # the request ID was already set on request.state; CORS headers are added here.
    request_id = getattr(request.state, "request_id", None)
    logger.error(
        "Unhandled error",
        exc_info=exc,
        extra={"request_id": request_id, "method": request.method, "path": request.url.path},
    )
    headers = {"X-Request-Id": request_id} if request_id else {}
    origin = request.headers.get("origin")
    if origin and origin in settings.CORS_ORIGINS:
        headers |= {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",  # else the browser hides the 500
            "Vary": "Origin",
        }
    return JSONResponse(
        status_code=500,
        content=error_body(
            "INTERNAL_ERROR",
            "Something went wrong on the server. It has been logged; "
            "quote the request ID if you report it.",
            {"request_id": request_id},
        ),
        headers=headers,
    )


app.add_exception_handler(Exception, internal_error_handler)

# ── CORS: the browser UI runs on another origin. Exact origins only (config) ───
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,  # the browser sends the session cookie
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],  # PUT/DELETE: Module 3 shop
    allow_headers=["Content-Type"],
    expose_headers=["X-Request-Id"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(v1_router)
install_openapi(app)


# ── Request logging middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    start = time.perf_counter()

    response = await call_next(request)

    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    logger.info(
        "request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    response.headers["X-Request-Id"] = request_id
    return response


# ── Standard error envelope for validation errors (422) ──────────────────────
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # "input" is what was sent, at times the whole body: it would send a password back
    errors = [{k: v for k, v in error.items() if k != "input"} for error in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request payload validation failed",
                # a validator's ValueError sits in ctx.error; send its message, not the object
                "details": {
                    "errors": jsonable_encoder(errors, custom_encoder={Exception: str})
                },
            }
        },
    )
