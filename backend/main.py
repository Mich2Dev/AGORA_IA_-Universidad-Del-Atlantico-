"""
ARHIA MCP Blackboard - Main Application
FastAPI backend with modern architecture
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from app.core.config import settings
from app.api.v1.auth import router as auth_router
from app.api.v1.chats import router as chats_router
from app.api.v1.profiles import router as profiles_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and cleanup services"""

    # Correr migraciones de DB antes de cualquier otra cosa
    try:
        database_url = settings.DATABASE_URL
        if "postgresql" in database_url:
            # PostgreSQL — usar Alembic
            import subprocess
            import sys
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                capture_output=True, text=True, cwd=os.path.dirname(__file__)
            )
            if result.returncode == 0:
                print("[LIFESPAN] Alembic migrations OK")
            else:
                print(f"[LIFESPAN] Warning: Alembic: {result.stderr[:200]}")
        else:
            # SQLite — usar el sistema custom (desarrollo local)
            from app.utils.migrations import run_migrations
            run_migrations(database_url)
    except Exception as e:
        print(f"[LIFESPAN] Warning: migraciones fallaron: {e}")

    # Initialize legacy services
    try:
        from app.legacy.services.ledger import audit_ledger
        from app.legacy.services.conversation_history import init_history_service, get_history_service
        from app.legacy.services.cache import init_cache, get_cache
        from app.legacy.services.rate_limiter import init_rate_limiter
        from app.legacy.services.token_store import init_token_store
        from app.legacy.services.collective_memory import init_collective_memory
        from app.legacy.config import settings as legacy_settings
        
        # Ledger PostgreSQL
        await audit_ledger.connect()
        
        # Conversation History
        history_svc = init_history_service(legacy_settings.PG_DSN)
        await history_svc.initialize()
        
        # Cache Redis
        cache_svc = init_cache(legacy_settings.REDIS_URL or None)
        await cache_svc.initialize()
        
        # Rate Limiter
        _redis_client = getattr(cache_svc, "_redis_client", None)
        init_rate_limiter(_redis_client)
        
        # Token Store
        init_token_store(_redis_client)
        
        # Collective Memory
        init_collective_memory(_redis_client)
        
        print("[LIFESPAN] Legacy services initialized successfully")
    except Exception as e:
        print(f"[LIFESPAN] Warning: Could not initialize legacy services: {e}")
    
    yield
    
    # Cleanup
    try:
        history_svc = get_history_service()
        await history_svc.close()
        cache_svc = get_cache()
        await cache_svc.close()
        print("[LIFESPAN] Services cleaned up")
    except Exception as e:
        print(f"[LIFESPAN] Warning during cleanup: {e}")


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Asistente Académico Inteligente para Blackboard Learn",
    docs_url="/docs" if settings.DEBUG_MODE else None,
    redoc_url="/redoc" if settings.DEBUG_MODE else None,
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routes
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(chats_router, prefix=settings.API_V1_PREFIX)
app.include_router(profiles_router, prefix=settings.API_V1_PREFIX)

# Import and register legacy endpoints
try:
    from app.legacy import main as legacy_main
    # Register legacy routes directly
    for route in legacy_main.app.routes:
        app.routes.append(route)
except Exception as e:
    print(f"Warning: Could not load legacy routes: {e}")

# Static files (frontend)
if os.path.exists("../frontend"):
    app.mount("/widget", StaticFiles(directory="../frontend/lti_widget", html=True), name="widget")
    app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")

# Health check
@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": settings.APP_VERSION}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG_MODE
    )