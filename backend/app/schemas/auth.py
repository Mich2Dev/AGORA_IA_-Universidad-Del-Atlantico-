"""
Authentication schemas for request/response validation
"""
from typing import Optional, List
from pydantic import BaseModel, Field, EmailStr, validator


class LoginRequest(BaseModel):
    """Login request schema"""
    student_id: str = Field(..., min_length=1, max_length=100)
    
    @validator('student_id')
    def validate_student_id(cls, v):
        """Validate and sanitize student ID"""
        return v.strip()


class TokenResponse(BaseModel):
    """Token response schema"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
    student_id: str
    student_name: str
    email: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    """Refresh token request schema"""
    refresh_token: str


class TokenPayload(BaseModel):
    """JWT token payload schema"""
    sub: str  # student_id
    student_id: str
    student_name: str
    email: Optional[str] = None
    capabilities: List[str] = []
    exp: int
    iat: int
    type: str  # "access" or "refresh"


class UserProfile(BaseModel):
    """User profile schema"""
    id: str
    student_id: str
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    availability: bool = True
    
    class Config:
        from_attributes = True
