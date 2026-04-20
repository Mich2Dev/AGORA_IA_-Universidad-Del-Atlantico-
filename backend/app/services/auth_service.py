"""
Authentication service - Business logic for user authentication
"""
from datetime import timedelta
from typing import Dict, Any, Optional
from fastapi import HTTPException, status
import jwt
import logging

from app.core.config import settings
from app.core.security import create_access_token, create_refresh_token, decode_token, verify_token_type
from app.schemas.auth import TokenResponse, UserProfile
from app.services.blackboard_service import BlackboardService


logger = logging.getLogger(__name__)


class AuthService:
    """Authentication service"""
    
    def __init__(self):
        self.bb_service = BlackboardService()
    
    async def authenticate_student(self, student_id: str) -> TokenResponse:
        """
        Authenticate a student against Blackboard and generate tokens
        
        Args:
            student_id: Student ID or username
        
        Returns:
            TokenResponse with access and refresh tokens
        
        Raises:
            HTTPException: If authentication fails
        """
        try:
            # Try to validate student exists in Blackboard
            try:
                profile = await self.bb_service.get_student_profile(student_id)
                
                if not profile:
                    raise ValueError("Profile not found")
                
                # Extract student information from Blackboard
                actual_student_id = profile.get("id", student_id)
                given_name = profile.get("name", {}).get("given", "")
                family_name = profile.get("name", {}).get("family", "")
                student_name = f"{given_name} {family_name}".strip() or "Student"
                email = profile.get("contact", {}).get("email")
                
                # Get student's courses
                courses = await self.bb_service.get_active_courses(actual_student_id)
                course_ids = [c.get("courseId") for c in courses.get("results", [])]
                
                logger.info(f"Blackboard authentication successful: {student_name} ({actual_student_id})")
                
            except Exception as bb_error:
                # Fallback to mock mode if Blackboard connection fails
                logger.warning(f"Blackboard connection failed, using mock mode: {bb_error}")
                
                if not settings.DEBUG_MODE:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Blackboard service is currently unavailable"
                    )
                
                # Mock mode for development
                actual_student_id = student_id
                student_name = f"Estudiante {student_id}"
                email = f"{student_id}@uniatlantico.edu.co"
                course_ids = ["CURSO001", "CURSO002", "CURSO003"]
                
                logger.info(f"Mock authentication: {student_name} ({actual_student_id})")
            
            # Define capabilities (all tools available)
            capabilities = [
                "consultar_cursos_activos",
                "consultar_notas_estudiante",
                "obtener_perfil_estudiante",
                "obtener_material_curso",
                "obtener_tareas_pendientes",
                "obtener_anuncios_curso",
                "obtener_calendario_academico",
                "obtener_syllabus_curso",
            ]
            
            # Create token payload
            token_data = {
                "sub": actual_student_id,
                "student_id": actual_student_id,
                "student_name": student_name,
                "email": email,
                "capabilities": capabilities,
                "capability_allowed": capabilities,  # Add this explicitly for legacy compatibility
                "courses": course_ids,
            }
            
            # Generate tokens
            access_token = create_access_token(
                data=token_data,
                expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
            )
            
            refresh_token = create_refresh_token(
                data={"sub": actual_student_id, "student_id": actual_student_id},
                expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
            )
            
            return TokenResponse(
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
                student_id=actual_student_id,
                student_name=student_name,
                email=email
            )
        
        except HTTPException:
            raise
        
        except Exception as e:
            logger.error(f"Authentication error for {student_id}: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication failed. Please verify your student ID."
            )
    
    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        """
        Generate a new access token using a refresh token
        
        Args:
            refresh_token: Valid refresh token
        
        Returns:
            TokenResponse with new access token
        
        Raises:
            HTTPException: If refresh token is invalid
        """
        try:
            # Decode and validate refresh token
            payload = decode_token(refresh_token)
            verify_token_type(payload, "refresh")
            
            student_id = payload.get("student_id")
            
            if not student_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid token payload"
                )
            
            # Re-authenticate to get fresh data
            return await self.authenticate_student(student_id)
        
        except HTTPException:
            raise
        
        except Exception as e:
            logger.error(f"Token refresh error: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not refresh token"
            )
    
    async def get_current_user(self, token: str) -> Dict[str, Any]:
        """
        Get current user from access token.
        Acepta tanto tokens del nuevo sistema como tokens ATK del legacy.
        """
        # Intentar con la clave del nuevo sistema primero
        try:
            payload = decode_token(token)
            # Si tiene 'type' es del nuevo sistema
            if payload.get("type") == "access":
                verify_token_type(payload, "access")
            return payload
        except HTTPException:
            pass

        # Intentar con la clave ATK del legacy
        try:
            from app.legacy.config import settings as legacy_settings
            payload = jwt.decode(
                token,
                legacy_settings.ATK_SECRET_KEY,
                algorithms=["HS256"],
                audience="blackboard-mcp",
            )
            return payload
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )


# Singleton instance
auth_service = AuthService()
