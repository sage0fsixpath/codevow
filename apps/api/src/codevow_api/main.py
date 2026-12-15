"""App factory, middleware (request id, security headers, access log) and error format."""
from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .db import make_engine
from .deps import Settings
from .routes_auth import router as auth_router
from .routes_orgs import router as orgs_router
from .routes_runs import router as runs_router

log = logging.getLogger("codevow.api")


def _err(status: int, code: str, message: str, request: Request, extra: dict | None = None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "request_id": getattr(request.state, "request_id", None)}}
    if extra:
        body["error"].update(extra)
    return JSONResponse(body, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Codevow API", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.sessionmaker = sessionmaker(app.state.engine, expire_on_commit=False)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        log.info(json.dumps({"request_id": request.state.request_id, "method": request.method,
                             "path": request.url.path, "status": response.status_code,
                             "ms": round((time.perf_counter() - t0) * 1000, 1)}))
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        d = exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
        return _err(exc.status_code, d["code"], d["message"], request)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(map(str, e["loc"][1:])), "message": e["msg"]} for e in exc.errors()[:20]]
        return _err(422, "invalid_request", "Some fields are invalid.", request, {"fields": fields})

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", getattr(request.state, "request_id", None))
        return _err(500, "internal_error", "Something went wrong on our side. Quote the request id if you report it.",
                    request)

    @app.get("/api/v1/health", tags=["health"])
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/ready", tags=["health"])
    def ready():
        try:
            with app.state.engine.connect() as c:
                c.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001 - readiness reports, it does not crash
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ready"}

    app.include_router(auth_router)
    app.include_router(orgs_router)
    app.include_router(runs_router)
    return app


def migrate(database_url: str) -> None:
    from alembic import command
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def cli() -> None:
    """codevow-api migrate | serve [--host H] [--port P]"""
    import argparse
    import uvicorn
    p = argparse.ArgumentParser(prog="codevow-api")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    s = sub.add_parser("serve", help="run the API server")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    settings = Settings()
    if a.cmd == "migrate":
        migrate(settings.database_url)
        print("migrations applied")
    else:
        uvicorn.run(create_app(settings), host=a.host, port=a.port, proxy_headers=False)
