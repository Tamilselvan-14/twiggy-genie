from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from backend.app.api.auth import router as auth_router
from backend.app.api.chat import router as chat_router
from backend.app.api.commerce import router as commerce_router
from backend.app.api.features import router as features_router
from backend.app.config import get_settings
from backend.app.database.session import Base, SessionLocal, engine
from mcp_server.authentication import MCPAuthError, authenticate_bearer_header
from mcp_server.server import create_mcp_asgi_app, mcp_server

settings = get_settings()


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing Bearer authentication on /mcp and holding the live MCP app."""

    def __init__(self):
        self.app = create_mcp_asgi_app()

    def refresh_app(self):
        if getattr(mcp_server, "_session_manager", None) is not None:
            mcp_server._session_manager = None
        self.app = create_mcp_asgi_app()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
            auth_header = headers.get("authorization")
            db = SessionLocal()
            try:
                authenticate_bearer_header(auth_header, db)
            except MCPAuthError as exc:
                response = JSONResponse(
                    status_code=401,
                    content={"error": "unauthorized", "message": str(exc)},
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
            finally:
                db.close()
        await self.app(scope, receive, send)


mcp_middleware = MCPBearerAuthMiddleware()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.app.database.session import initialize_schema
    initialize_schema()
    if getattr(mcp_server.session_manager, "_has_started", False):
        mcp_middleware.refresh_app()
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Twiggy Genie — AI-Powered Food Ordering & MCP Commerce Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(chat_router)
app.include_router(features_router)
# Accept the exact contract path without requiring redirect handling.
@app.middleware("http")
async def normalize_mcp(request, call_next):
    if request.scope["path"] == "/mcp":
        request.scope.update(path="/mcp/", raw_path=b"/mcp/")
    return await call_next(request)

app.mount("/mcp", mcp_middleware)


@app.get("/health", tags=["system"])
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
        "mcp_endpoint": "/mcp",
    }

from sqlalchemy.orm.exc import StaleDataError
from pathlib import Path
from fastapi.staticfiles import StaticFiles

@app.exception_handler(StaleDataError)
async def stale_cart(request, exc):
    return JSONResponse({"detail":"Cart changed in another request. Refresh and retry."}, status_code=409)

# One origin for React, REST, MCP and SSE when built.
dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (dist / "index.html").exists():
    app.mount("/", StaticFiles(directory=dist,html=True), name="web")
