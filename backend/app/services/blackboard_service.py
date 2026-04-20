"""
Blackboard service - Interface with Blackboard Learn API
"""
import httpx
from typing import Dict, Any, Optional
from app.core.config import settings


class BlackboardService:
    """Service for Blackboard Learn API interactions"""
    
    def __init__(self):
        self.base_url = settings.BB_API_URL
        self.client_id = settings.BB_CLIENT_ID
        self.client_secret = settings.BB_CLIENT_SECRET
        self._token = None
    
    async def _get_token(self) -> str:
        """Get OAuth token from Blackboard"""
        if self._token:
            return self._token
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/learn/api/public/v1/oauth2/token",
                data={
                    "grant_type": "client_credentials"
                },
                auth=(self.client_id, self.client_secret),
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            response.raise_for_status()
            data = response.json()
            self._token = data["access_token"]
            return self._token
    
    def _normalize_user_id(self, user_id: str) -> str:
        """Normalize user ID for Blackboard API"""
        if not user_id.startswith(("userName:", "externalId:", "_")):
            if user_id.isdigit():
                return f"userName:{user_id}"
            return user_id
        return user_id
    
    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Make authenticated request to Blackboard API"""
        token = await self._get_token()
        headers = {"Authorization": f"Bearer {token}"}
        
        async with httpx.AsyncClient() as client:
            response = await client.request(
                method,
                f"{self.base_url}{endpoint}",
                headers=headers,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
    
    async def get_student_profile(self, user_id: str) -> Dict[str, Any]:
        """Get student profile from Blackboard"""
        normalized_id = self._normalize_user_id(user_id)
        return await self._request("GET", f"/learn/api/public/v1/users/{normalized_id}")
    
    async def get_active_courses(self, user_id: str) -> Dict[str, Any]:
        """Get active courses for a student"""
        normalized_id = self._normalize_user_id(user_id)
        return await self._request(
            "GET",
            f"/learn/api/public/v1/users/{normalized_id}/courses",
            params={"availability.available": "Yes"}
        )