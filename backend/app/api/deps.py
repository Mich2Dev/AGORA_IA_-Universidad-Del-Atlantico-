"""
API dependencies for dependency injection
"""
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.core.config import settings
from app.services.auth_service import auth_service

# Database setup — compatible con SQLite (dev) y PostgreSQL (produccion)
_connect_args = {"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {}
_pool_kwargs = {} if "sqlite" in settings.DATABASE_URL else {
    "pool_size": settings.DB_POOL_SIZE,
    "max_overflow": settings.DB_MAX_OVERFLOW,
    "pool_pre_ping": True,  # reconecta automaticamente si la conexion cae
}

engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args, **_pool_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Session:
    """
    Dependency to get database session
    
    Yields:
        Database session
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Security scheme
security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> dict:
    """
    Dependency to get current authenticated user
    
    Args:
        credentials: HTTP Bearer token
    
    Returns:
        User data from token
    
    Raises:
        HTTPException: If token is invalid
    """
    token = credentials.credentials
    return await auth_service.get_current_user(token)


async def get_current_student_id(
    current_user: dict = Depends(get_current_user)
) -> str:
    """
    Dependency to get current student ID
    
    Args:
        current_user: Current user data
    
    Returns:
        Student ID
    """
    return current_user.get("student_id")


def require_capability(capability: str):
    """
    Dependency factory to require a specific capability
    
    Args:
        capability: Required capability name
    
    Returns:
        Dependency function
    """
    async def check_capability(
        current_user: dict = Depends(get_current_user)
    ) -> dict:
        capabilities = current_user.get("capabilities", [])
        
        if capability not in capabilities:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required capability: {capability}"
            )
        
        return current_user
    
    return check_capability
