"""
Authentication API endpoints — Sistema nuevo (chats/perfiles)
NOTA: Este router sirve a /api/v1/chats/ y /api/v1/profiles/.
      El frontend usa /mcp/auth/login — NO este endpoint.
      Ambos coexisten intencionalmente con tokens distintos.
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer

from app.schemas.auth import LoginRequest, TokenResponse, RefreshTokenRequest
from app.services.auth_service import auth_service
from app.api.deps import get_current_user


router = APIRouter(prefix="/auth", tags=["Authentication"])
security = HTTPBearer()


@router.post("/login", response_model=TokenResponse)
async def login(request: Request, login_request: LoginRequest):
    """
    Authenticate a student and return access/refresh tokens
    
    - **student_id**: Student ID or username from Blackboard
    
    Returns JWT tokens for API access
    """
    return await auth_service.authenticate_student(login_request.student_id)


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(request: Request, refresh_request: RefreshTokenRequest):
    """
    Refresh an access token using a refresh token
    
    - **refresh_token**: Valid refresh token
    
    Returns new access and refresh tokens
    """
    return await auth_service.refresh_access_token(refresh_request.refresh_token)


@router.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """
    Get current authenticated user information
    
    Requires valid access token in Authorization header
    """
    return {
        "student_id": current_user.get("student_id"),
        "student_name": current_user.get("student_name"),
        "email": current_user.get("email"),
        "capabilities": current_user.get("capabilities", []),
        "courses": current_user.get("courses", []),
    }


@router.post("/logout")
async def logout(request: Request, current_user: dict = Depends(get_current_user)):
    """
    Logout current user (invalidate token)
    
    Note: In a production system, you would add the token to a blacklist
    """
    # TODO: Implement token blacklist in Redis
    return {"message": "Logged out successfully"}
