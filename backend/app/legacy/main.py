"""
ARHIA-GOV MCP Blackboard Server — FastAPI Application
Servidor MCP de ejecucion en Zona 2, gobernado por Trust Kernel ARHIA v11.1.

Este archivo solo contiene: app, lifespan, middleware y registro de routers.
La logica de cada grupo de endpoints esta en app/legacy/routers/.
"""

import logging
import os as _os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.legacy.config import settings
from app.legacy.services.ledger import audit_ledger
from app.legacy.services.cache import init_cache, get_cache
from app.legacy.services.conversation_history import init_history_service, get_history_service
from app.legacy.services.rate_limiter import init_rate_limiter
from app.legacy.services.token_store import init_token_store
from app.legacy.services.collective_memory import init_collective_memory

# Routers
from app.legacy.routers.auth import router as auth_router
from app.legacy.routers.llm import router as llm_router
from app.legacy.routers.tools import router as tools_router
from app.legacy.routers.history import router as history_router
from app.legacy.routers.admin import router as admin_router

# LTI handler
from app.legacy.lti.handler import lti_login, lti_launch, lti_jwks, lti_config
from fastapi import Request

logger = logging.getLogger("ARHIA.main")


# =============================================================================
# LIFESPAN
# =============================================================================

async def lifespan(app: FastAPI):
    await audit_ledger.connect()
    history_svc = init_history_service(settings.PG_DSN)
    await history_svc.initialize()
    cache_svc = init_cache(settings.REDIS_URL or None)
    await cache_svc.initialize()
    _redis_client = getattr(cache_svc, "_redis_client", None)
    init_rate_limiter(_redis_client)
    init_token_store(_redis_client)
    init_collective_memory(_redis_client)
    yield
    await history_svc.close()
    await cache_svc.close()


# =============================================================================
# APP
# =============================================================================

app = FastAPI(
    title="ARHIA-GOV MCP Blackboard Server",
    description="Servidor MCP gobernado por Trust Kernel ARHIA v11.1. Universidad del Atlantico.",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files
_possible_paths = [
    _os.path.join("/app", "frontend"),
    _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))), "frontend"),
]
_frontend = next((p for p in _possible_paths if _os.path.isdir(p)), None)
if _frontend and _os.path.isdir(_os.path.join(_frontend, "lti_widget")):
    app.mount("/widget", StaticFiles(directory=_os.path.join(_frontend, "lti_widget"), html=True), name="widget")

# No-cache middleware en desarrollo
if settings.DEBUG_MODE:
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request as StarletteRequest

    class NoCacheMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: StarletteRequest, call_next):
            response = await call_next(request)
            if request.url.path.startswith("/widget"):
                response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

    app.add_middleware(NoCacheMiddleware)

# Rate limiter global
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# =============================================================================
# REGISTRO DE ROUTERS
# =============================================================================

app.include_router(auth_router)
app.include_router(llm_router)
app.include_router(tools_router)
app.include_router(history_router)
app.include_router(admin_router)


# =============================================================================
# ENDPOINTS LTI 1.3 — delegados al handler
# =============================================================================

@app.get("/lti/login", tags=["LTI 1.3"])
@app.post("/lti/login", tags=["LTI 1.3"])
async def lti_login_endpoint(request: Request):
    return await lti_login(request)


@app.post("/lti/launch", tags=["LTI 1.3"])
async def lti_launch_endpoint(request: Request):
    return await lti_launch(request)


@app.get("/lti/jwks", tags=["LTI 1.3"])
async def lti_jwks_endpoint():
    return await lti_jwks()


@app.get("/lti/config", tags=["LTI 1.3"])
async def lti_config_endpoint():
    return await lti_config()


# =============================================================================
# HEALTH CHECK
# =============================================================================

@app.get("/healthz", tags=["Operaciones"])
async def health_check():
    return {"status": "ok", "version": "1.1.0", "server": "ARHIA-GOV MCP Blackboard"}
