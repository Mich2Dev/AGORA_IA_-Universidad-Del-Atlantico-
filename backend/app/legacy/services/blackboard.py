"""
Cliente OAuth 2.0 y REST para Blackboard Learn REST API.
Implementa todos los endpoints del inventario ARHIA-GOV v1.1.

Endpoints cubiertos (13 total):
  Existentes: cursos activos, notas, verificar entrega
  Nuevos:     tareas pendientes, anuncios, syllabus, materiales, calendario,
              perfil estudiante, estadísticas, grupos, foros, próximas entregas
"""

import base64
import logging
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.BlackboardClient")

# Clasificación ARHIA por tipo de endpoint (para TTL de caché)
_ENDPOINT_CLASSIFICATION: Dict[str, int] = {
    "gradebook": 3,    # PII — 60s
    "users":     3,    # PII — 60s
    "contents":  1,    # público — 3600s
    "syllabus":  1,    # público — 3600s
    "forums":    1,    # público — 3600s
    "announcements": 2, # institucional — 300s
    "courses":   2,    # institucional — 300s
    "calendar":  2,    # institucional — 300s
    "groups":    2,    # institucional — 300s
}


class BlackboardClient:
    """
    Cliente OAuth 2.0 y REST para Blackboard Learn.
    Maneja Client Credentials Grant, caché de token y fallback para DEBUG_MODE.
    """

    def __init__(self):
        self.base_url = settings.BB_API_URL.rstrip("/")
        self.client_id = settings.BB_CLIENT_ID
        self.client_secret = settings.BB_CLIENT_SECRET
        self._access_token: Optional[str] = None
        self._token_expires_at: float = 0.0

    @staticmethod
    def _normalize_user_id(user_id: str) -> str:
        """
        Normaliza el user_id para Blackboard API.
        Blackboard requiere prefijo userName: o externalId: para IDs externos.
        Si el ID ya tiene prefijo o empieza con _, lo deja como está.
        """
        if not user_id:
            return user_id
        if user_id.startswith(("userName:", "externalId:", "uuid:", "_")):
            return user_id
        # Por defecto, usar userName: para IDs numéricos
        return f"userName:{user_id}"

    # =========================================================================
    # AUTENTICACIÓN OAuth 2.0 — Client Credentials
    # =========================================================================

    async def _get_access_token(self) -> str:
        """
        Adquiere y cachea en memoria el Access Token de Blackboard.
        Refresca automáticamente con un margen de seguridad de 60 s.
        """
        if self._access_token and time.time() < self._token_expires_at:
            return self._access_token

        logger.info("Solicitando nuevo Access Token a Blackboard (Client Credentials).")

        auth_b64 = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()

        async with httpx.AsyncClient(verify=True) as client:
            try:
                response = await client.post(
                    f"{self.base_url}/learn/api/public/v1/oauth2/token",
                    headers={
                        "Authorization": f"Basic {auth_b64}",
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                    data={"grant_type": "client_credentials"},
                    timeout=10.0,
                )
            except Exception as e:
                logger.error(f"Fallo de conexión crítico hacia Blackboard OAuth: {e}")
                raise HTTPException(
                    status_code=503,
                    detail="Blackboard Authentication Service Unavailable",
                )

        if response.status_code != 200:
            logger.error(f"Error OAuth BB ({response.status_code}): {response.text}")
            if settings.DEBUG_MODE:
                logger.warning("[DEBUG_MODE] Usando mock token interno.")
                self._access_token = "mock_bb_token_xyz"
                self._token_expires_at = time.time() + 3600
                return self._access_token
            raise HTTPException(
                status_code=503,
                detail="Blackboard Authentication failed and DEBUG_MODE is False",
            )

        token_data = response.json()
        self._access_token = token_data.get("access_token")
        expires_in = token_data.get("expires_in", 3600)
        self._token_expires_at = time.time() + expires_in - 60
        return self._access_token

    # =========================================================================
    # CAPA DE TRANSPORTE — Request genérico con inyección Bearer
    # =========================================================================

    @staticmethod
    def _classify_endpoint(endpoint: str) -> int:
        ep = endpoint.lower()
        for keyword, cls in _ENDPOINT_CLASSIFICATION.items():
            if keyword in ep:
                return cls
        return 2  # default Clase 2

    async def _cached_get(
        self,
        endpoint: str,
        params: Optional[Dict] = None,
        student_id: str = "system",
    ) -> Any:
        """
        GET con caching gobernado por clasificación ARHIA.
        Llama a _request internamente si no hay cache hit.
        """
        from app.legacy.services.cache import get_cache
        cache = get_cache()
        classification = self._classify_endpoint(endpoint)
        params_dict = dict(params or {})

        cached = await cache.get_bb_result(
            student_id=student_id,
            endpoint=endpoint,
            params=params_dict,
            classification=classification,
        )
        if cached is not None:
            return cached

        result = await self._request("GET", endpoint, params=params)
        await cache.set_bb_result(
            student_id=student_id,
            endpoint=endpoint,
            params=params_dict,
            classification=classification,
            data=result,
        )
        return result

    async def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict] = None,
        json_data: Optional[Dict] = None,
    ) -> Any:
        """
        Ejecuta peticiones REST con auto-inyección de Bearer token.
        En DEBUG_MODE con credenciales inválidas activa el fallback mock.
        """
        token = await self._get_access_token()
        url = f"{self.base_url}{endpoint}"

        async with httpx.AsyncClient(verify=True) as client:
            try:
                response = await client.request(
                    method,
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    params=params,
                    json=json_data,
                    timeout=15.0,
                )
            except Exception as e:
                logger.error(f"Fallo en API Request [{method} {endpoint}]: {e}")
                raise HTTPException(
                    status_code=503, detail="Blackboard REST Service Unavailable"
                )

        if response.status_code >= 400:
            if settings.DEBUG_MODE and self._access_token == "mock_bb_token_xyz":
                logger.info(f"[DEBUG_MODE] Fallback mock para {endpoint}")
                return self._mock_for(endpoint, params)

            raise HTTPException(
                status_code=response.status_code,
                detail=f"Blackboard API Error ({response.status_code}): {response.text}",
            )

        if response.status_code == 204 or not response.content:
            return {}

        return response.json()

    # =========================================================================
    # FALLBACK MOCK — Respuestas coherentes para DEBUG_MODE
    # =========================================================================

    def _mock_for(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        """Genera datos mock coherentes para cada endpoint en DEBUG_MODE."""
        ep = endpoint.lower()
        student_id = (params or {}).get("userId", "std_100293")
        course_id = "CUR_101"

        if "users" in ep and "courses" in ep:
            # Mock para /users/{userId}/courses
            return {
                "results": [
                    {
                        "id": "_394_1",
                        "courseId": "_394_1",
                        "name": "Ingeniería Industrial - Semestre 2026-1",
                        "description": "Curso de Ingeniería Industrial",
                        "created": "2026-01-15T00:00:00Z",
                        "availability": {"available": "Yes"},
                        "enrollment": {
                            "type": "Instructor"
                        }
                    },
                    {
                        "id": "_395_1",
                        "courseId": "_395_1",
                        "name": "Matemáticas Aplicadas",
                        "description": "Curso de Matemáticas para Ingeniería",
                        "created": "2026-01-15T00:00:00Z",
                        "availability": {"available": "Yes"},
                        "enrollment": {
                            "type": "Student"
                        }
                    }
                ]
            }
        if "gradebook/users" in ep:
            return {
                "results": [
                    {
                        "userId": student_id,
                        "columnId": "COL_001",
                        "columnName": "Parcial 1",
                        "status": "Graded",
                        "score": 87.5,
                        "text": "87.5",
                        "displayGrade": {
                            "score": 87.5,
                            "text": "87.5"
                        }
                    },
                    {
                        "userId": student_id,
                        "columnId": "COL_002",
                        "columnName": "Tarea 1",
                        "status": "Graded",
                        "score": 92.0,
                        "text": "92.0",
                        "displayGrade": {
                            "score": 92.0,
                            "text": "92.0"
                        }
                    }
                ]
            }
        if "gradebook/columns" in ep:
            return {
                "results": [
                    {
                        "id": "COL_001",
                        "name": "Parcial 1",
                        "score": {"possible": 100},
                        "due": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
                        "availability": {"available": "Yes"},
                    },
                    {
                        "id": "COL_002",
                        "name": "Tarea Final",
                        "score": {"possible": 50},
                        "due": (datetime.now(timezone.utc) + timedelta(days=14)).isoformat(),
                        "availability": {"available": "Yes"},
                    },
                ]
            }
        if "announcements" in ep:
            return {
                "results": [
                    {
                        "id": "ANN_001",
                        "title": "Bienvenidos al semestre 2026-1",
                        "body": "Recuerden revisar el syllabus en la sección de materiales.",
                        "created": "2026-03-01T08:00:00Z",
                        "showOnDashboard": True,
                    }
                ]
            }
        if "contents" in ep and "syllabus" not in ep:
            return {
                "results": [
                    {
                        "id": "CONT_001",
                        "title": "Syllabus del Curso",
                        "contentHandler": {"id": "resource/x-bb-document"},
                        "availability": {"available": "Yes"},
                    },
                    {
                        "id": "CONT_002",
                        "title": "Módulo 1 — Introducción",
                        "contentHandler": {"id": "resource/x-bb-folder"},
                        "availability": {"available": "Yes"},
                    },
                ]
            }
        if "calendars" in ep:
            return {
                "results": [
                    {
                        "id": "CAL_001",
                        "title": "Entrega Proyecto Final",
                        "start": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
                        "end": (datetime.now(timezone.utc) + timedelta(days=10, hours=1)).isoformat(),
                        "calendarType": "Course",
                    }
                ]
            }
        if "/users/" in ep and "courses" not in ep and "groups" not in ep:
            return {
                "id": student_id,
                "userName": "j.perez2022",
                "name": {"given": "Juan", "family": "Pérez"},
                "contact": {"email": "j.perez2022@mail.uniatlantico.edu.co"},
                "studentId": student_id,
                "availability": {"available": "Yes"},
            }
        if "/users/" in ep and "courses" in ep:
            return {
                "results": [
                    {
                        "userId": student_id,
                        "courseId": course_id,
                        "course": {
                            "id": course_id,
                            "courseId": "ING-301-2026-1",
                            "name": "Programación Avanzada",
                        },
                        "availability": {"available": "Yes"},
                    }
                ]
            }
        if "submissions" in ep:
            return {
                "results": [
                    {
                        "userId": student_id,
                        "attempt": 1,
                        "status": "NeedsGrading",
                        "created": "2026-03-10T14:30:00Z",
                    }
                ]
            }
        if "groups" in ep:
            return {
                "results": [
                    {
                        "id": "GRP_001",
                        "name": "Grupo A",
                        "members": [{"userId": student_id, "role": "Student"}],
                        "availability": {"available": "Yes"},
                    }
                ]
            }
        if "forums" in ep:
            return {
                "results": [
                    {
                        "id": "FOR_001",
                        "name": "Foro de Dudas",
                        "description": "Espacio para resolver preguntas sobre el curso.",
                        "availability": {"available": "Yes"},
                    },
                    {
                        "id": "FOR_002",
                        "name": "Foro de Presentaciones",
                        "description": "Comparte tu presentación final aquí.",
                        "availability": {"available": "Yes"},
                    },
                ]
            }
        return {"results": []}

    # =========================================================================
    # ENDPOINTS ACADÉMICOS — 3 EXISTENTES
    # =========================================================================

    async def get_active_courses(self, user_id: str) -> Dict[str, Any]:
        """
        Clase: 2 | Cursos activos/enrolados del usuario.
        GET /v1/users/{userId}/courses?availability.available=Yes
        """
        user_id = self._normalize_user_id(user_id)
        return await self._request(
            "GET",
            f"/learn/api/public/v1/users/{user_id}/courses",
            params={"availability.available": "Yes"},
        )

    async def get_course_details(self, course_id: str) -> Dict[str, Any]:
        """
        Clase: 1 | Detalles de un curso (nombre, descripción, etc).
        GET /v1/courses/{courseId}
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}",
        )

    async def get_student_grades(self, course_id: str, user_id: str) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Libro de calificaciones completo del estudiante en un curso.
        Enriquece cada nota con el nombre de la columna del gradebook.
        GET /v2/courses/{courseId}/gradebook/users/{userId}
        """
        user_id = self._normalize_user_id(user_id)
        grades_response = await self._request(
            "GET",
            f"/learn/api/public/v2/courses/{course_id}/gradebook/users/{user_id}",
        )
        
        # La API puede devolver lista directa o dict con results
        if isinstance(grades_response, list):
            grades = grades_response
        else:
            grades = grades_response.get("results", [])
        
        if not grades:
            return grades_response
        
        # Obtener columnas del gradebook para enriquecer con nombres
        try:
            columns_response = await self._request(
                "GET",
                f"/learn/api/public/v2/courses/{course_id}/gradebook/columns",
            )
            columns = columns_response if isinstance(columns_response, list) else columns_response.get("results", [])
            col_map = {c["id"]: c.get("name", c.get("displayName", "Sin nombre")) for c in columns}
            
            for grade in grades:
                col_id = grade.get("columnId")
                if col_id and col_id in col_map:
                    grade["columnName"] = col_map[col_id]
        except Exception:
            pass  # Si falla, devolver notas sin nombres
        
        return grades

    async def verify_task_submission(
        self, course_id: str, assignment_id: str, user_id: str
    ) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Estado de entrega de una actividad específica.
        GET /v1/courses/{courseId}/assessments/{assignmentId}/submissions?userId={userId}
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/assessments/{assignment_id}/submissions",
            params={"userId": user_id},
        )

    # =========================================================================
    # ENDPOINTS ACADÉMICOS — 10 NUEVOS
    # =========================================================================

    async def get_pending_assignments(
        self, course_id: str, user_id: str
    ) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Tareas pendientes con fecha límite.
        Combina columnas del gradebook con el estado por usuario para aislar
        las actividades no entregadas o sin calificar.
        GET /v1/courses/{courseId}/gradebook/columns  +
        GET /v2/courses/{courseId}/gradebook/users/{userId}
        """
        user_id = self._normalize_user_id(user_id)
        # 1. Obtener todas las columnas (actividades) con fechas de entrega
        columns_resp = await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/gradebook/columns",
            params={"availability.available": "Yes"},
        )
        # 2. Obtener el estado actual del estudiante en todas las columnas
        grades_resp = await self._request(
            "GET",
            f"/learn/api/public/v2/courses/{course_id}/gradebook/users/{user_id}",
        )

        columns: List[Dict] = columns_resp.get("results", [])
        grades: List[Dict] = grades_resp.get("results", [])

        # Indexar notas existentes por columnId
        graded_ids = {g.get("columnId") for g in grades if g.get("status") in ("Graded", "Submitted")}

        # Filtrar columnas no entregadas y con fecha de entrega futura
        now = datetime.now(timezone.utc)
        pending = []
        for col in columns:
            due_raw = col.get("due")
            if col["id"] not in graded_ids and due_raw:
                try:
                    due_dt = datetime.fromisoformat(due_raw.replace("Z", "+00:00"))
                except ValueError:
                    due_dt = None

                pending.append(
                    {
                        "userId": user_id,
                        "columnId": col["id"],
                        "name": col.get("name", "Sin título"),
                        "due": due_raw,
                        "daysLeft": (due_dt - now).days if due_dt else None,
                        "maxScore": col.get("score", {}).get("possible"),
                        "status": "Pending",
                    }
                )

        return {"results": pending}

    async def get_course_announcements(
        self, course_id: str, limit: int = 10
    ) -> Dict[str, Any]:
        """
        Clase: 2 | Anuncios del curso ordenados por fecha de creación.
        GET /v1/courses/{courseId}/announcements
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/announcements",
            params={"limit": limit, "offset": 0},
        )

    async def get_course_syllabus(self, course_id: str) -> Dict[str, Any]:
        """
        Clase: 1 (Público institucional) | Syllabus e información del curso.
        Recupera los ítems raíz de contenido (nivel TOC) que suelen contener
        el syllabus, guía de curso y plan de trabajo.
        GET /v1/courses/{courseId}/contents  (parentId=ROOT + profundidad 1)
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/contents",
            params={"parentId": "ROOT", "limit": 20, "recursive": False},
        )

    async def get_course_materials(
        self, course_id: str, parent_id: str = "ROOT"
    ) -> Dict[str, Any]:
        """
        Clase: 1 (Público institucional) | Árbol de contenidos/materiales del curso.
        GET /v1/courses/{courseId}/contents?parentId={parentId}
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/contents",
            params={"parentId": parent_id, "limit": 50},
        )

    async def get_academic_calendar(
        self,
        course_id: str,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Clase: 2 | Eventos del calendario académico de un curso.
        GET /v1/calendars/items?courseId={courseId}&since=...&until=...
        """
        params: Dict[str, Any] = {"courseId": course_id, "limit": 50}
        if since:
            params["since"] = since
        if until:
            params["until"] = until
        return await self._request(
            "GET", "/learn/api/public/v1/calendars/items", params=params
        )

    async def get_student_profile(self, user_id: str) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Perfil académico del estudiante.
        GET /v1/users/{userId}
        """
        user_id = self._normalize_user_id(user_id)
        return await self._request(
            "GET",
            f"/learn/api/public/v1/users/{user_id}",
            params={"fields": "id,userName,name,contact,studentId,availability"},
        )

    async def get_grade_statistics(
        self, course_id: str, user_id: str
    ) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Estadísticas calculadas del desempeño del estudiante.
        Combina el gradebook con las columnas para obtener promedio, máximo y
        porcentaje de completitud.
        """
        user_id = self._normalize_user_id(user_id)
        grades_resp = await self._request(
            "GET",
            f"/learn/api/public/v2/courses/{course_id}/gradebook/users/{user_id}",
        )
        columns_resp = await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/gradebook/columns",
            params={"availability.available": "Yes"},
        )

        grades: List[Dict] = grades_resp.get("results", [])
        columns: List[Dict] = columns_resp.get("results", [])
        max_scores = {c["id"]: c.get("score", {}).get("possible", 0) for c in columns}

        graded = [g for g in grades if g.get("status") == "Graded" and g.get("score") is not None]
        scores = [g["score"] for g in graded]

        total_possible = sum(max_scores.get(g.get("columnId", ""), 0) for g in graded)
        total_earned = sum(scores)
        pct = round(total_earned / total_possible * 100, 2) if total_possible > 0 else None

        stats = {
            "userId": user_id,
            "courseId": course_id,
            "gradedCount": len(graded),
            "totalActivities": len(columns),
            "completionRate": round(len(graded) / len(columns) * 100, 1) if columns else 0,
            "averageScore": round(sum(scores) / len(scores), 2) if scores else None,
            "maxScore": max(scores) if scores else None,
            "minScore": min(scores) if scores else None,
            "totalEarned": total_earned,
            "totalPossible": total_possible,
            "overallPercentage": pct,
        }
        return {"results": [stats]}

    async def get_course_groups(
        self, course_id: str, user_id: str
    ) -> Dict[str, Any]:
        """
        Clase: 2 | Grupos del curso a los que pertenece el estudiante.
        GET /v1/courses/{courseId}/groups/users/{userId}
        """
        user_id = self._normalize_user_id(user_id)
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/groups/users/{user_id}",
        )

    async def get_discussion_forums(self, course_id: str) -> Dict[str, Any]:
        """
        Clase: 1 (Público institucional) | Foros de discusión del curso.
        GET /v1/courses/{courseId}/forums
        """
        return await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/forums",
            params={"limit": 20},
        )

    async def get_upcoming_deadlines(
        self, user_id: str, days_ahead: int = 14
    ) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Próximas entregas en TODOS los cursos activos del estudiante.
        Itera sobre los cursos activos y agrega las columnas con fecha de entrega
        dentro del ventana de `days_ahead` días que aún no han sido entregadas.
        """
        user_id = self._normalize_user_id(user_id)
        courses_resp = await self._request(
            "GET",
            f"/learn/api/public/v1/users/{user_id}/courses",
            params={"availability.available": "Yes"},
        )
        courses: List[Dict] = courses_resp.get("results", [])

        now = datetime.now(timezone.utc)
        cutoff = now + timedelta(days=days_ahead)
        upcoming: List[Dict] = []

        for enrollment in courses:
            cid = enrollment.get("courseId") or enrollment.get("course", {}).get("id")
            course_name = enrollment.get("course", {}).get("name", cid)
            if not cid:
                continue

            try:
                cols_resp = await self._request(
                    "GET",
                    f"/learn/api/public/v1/courses/{cid}/gradebook/columns",
                    params={"availability.available": "Yes"},
                )
                grades_resp = await self._request(
                    "GET",
                    f"/learn/api/public/v2/courses/{cid}/gradebook/users/{user_id}",
                )
            except HTTPException:
                # Saltar cursos sin acceso al gradebook (entregable condicionado)
                logger.warning(f"Sin acceso al gradebook de {cid}, omitiendo.")
                continue

            graded_ids = {
                g.get("columnId")
                for g in grades_resp.get("results", [])
                if g.get("status") in ("Graded", "Submitted")
            }

            for col in cols_resp.get("results", []):
                due_raw = col.get("due")
                if not due_raw:
                    continue
                try:
                    due_dt = datetime.fromisoformat(due_raw.replace("Z", "+00:00"))
                except ValueError:
                    continue

                if col["id"] not in graded_ids and now <= due_dt <= cutoff:
                    upcoming.append(
                        {
                            "userId": user_id,
                            "courseId": cid,
                            "courseName": course_name,
                            "columnId": col["id"],
                            "name": col.get("name", "Sin título"),
                            "due": due_raw,
                            "daysLeft": (due_dt - now).days,
                            "maxScore": col.get("score", {}).get("possible"),
                        }
                    )

        # Ordenar por fecha de entrega ascendente
        upcoming.sort(key=lambda x: x["due"])
        return {"results": upcoming}

    # =========================================================================
    # F2.4 — Herramientas adicionales del doc de arquitectura
    # =========================================================================

    async def get_course_instructor(self, course_id: str) -> Dict[str, Any]:
        """
        Clase: 1 (Público institucional) | Información del profesor/instructor del curso.
        Obtiene la lista de instructores y resuelve sus nombres reales.
        """
        response = await self._request(
            "GET",
            f"/learn/api/public/v1/courses/{course_id}/users",
            params={"role": "Instructor"},
        )
        instructors_raw = response.get("results", [])
        instructors = []
        for inst in instructors_raw:
            uid = inst.get("userId")
            if not uid:
                continue
            try:
                user = await self._request("GET", f"/learn/api/public/v1/users/{uid}")
                instructors.append({
                    "nombre": f"{user.get('name',{}).get('given','')} {user.get('name',{}).get('family','')}".strip(),
                    "email": user.get("contact", {}).get("email", ""),
                    "userName": user.get("userName", ""),
                })
            except Exception:
                pass
        return {"results": instructors}

    async def get_course_description(self, course_id: str) -> Dict[str, Any]:
        """
        Clase: 1 (Público institucional) | Descripción completa del curso.
        Endpoint: GET /learn/api/public/v1/courses/{courseId}
        Retorna nombre, descripción, créditos, fechas de inicio/fin del curso.
        """
        response = await self._cached_get(
            endpoint=f"/learn/api/public/v1/courses/{course_id}",
            params={"fields": "id,courseId,name,description,credits,term,availability"},
            student_id="institutional",
        )
        return {
            "courseId": response.get("courseId", course_id),
            "name": response.get("name", ""),
            "description": response.get("description", ""),
            "credits": response.get("credits"),
            "termId": response.get("term", {}).get("id"),
            "availability": response.get("availability", {}).get("available", "Unknown"),
        }

    async def get_weighted_gpa(self, user_id: str) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Promedio ponderado calculado sobre todos los cursos activos.
        Cálculo: Σ(nota_porcentual × créditos) / Σ(créditos)
        Requiere acceso al gradebook de cada curso (PII Clase 3).

        Endpoints: GET /v1/users/{userId}/courses
                   GET /v1/courses/{courseId} (créditos)
                   GET /v2/courses/{courseId}/gradebook/users/{userId} (notas)
        """
        user_id = self._normalize_user_id(user_id)
        courses_resp = await self._request(
            "GET",
            f"/learn/api/public/v1/users/{user_id}/courses",
            params={"availability.available": "Yes", "fields": "courseId,course"},
        )
        courses = courses_resp.get("results", [])

        weighted_sum = 0.0
        total_credits = 0.0
        course_details = []

        for enrollment in courses:
            cid = enrollment.get("courseId") or enrollment.get("course", {}).get("id")
            course_name = enrollment.get("course", {}).get("name", cid)
            if not cid:
                continue

            try:
                # Obtener créditos del curso
                course_info = await self._request(
                    "GET",
                    f"/learn/api/public/v1/courses/{cid}",
                    params={"fields": "credits"},
                )
                credits = float(course_info.get("credits", 0) or 0)

                # Obtener notas del estudiante en el curso
                grades_resp = await self._request(
                    "GET",
                    f"/learn/api/public/v2/courses/{cid}/gradebook/users/{user_id}",
                )
            except HTTPException:
                logger.warning(f"Sin acceso a gradebook de {cid} para promedio ponderado.")
                continue

            grades = grades_resp.get("results", [])
            if not grades or credits == 0:
                continue

            # Calcular promedio del curso: suma de (score/possible) / número de columnas
            scored = [
                g for g in grades
                if g.get("score") is not None and g.get("possible") and float(g.get("possible", 0)) > 0
            ]
            if not scored:
                continue

            course_avg_pct = sum(
                float(g["score"]) / float(g["possible"]) * 100
                for g in scored
            ) / len(scored)

            weighted_sum += course_avg_pct * credits
            total_credits += credits
            course_details.append({
                "courseId": cid,
                "courseName": course_name,
                "credits": credits,
                "courseAvgPct": round(course_avg_pct, 2),
            })

        gpa_pct = round(weighted_sum / total_credits, 2) if total_credits > 0 else None
        return {
            "userId": user_id,
            "weightedGpaPct": gpa_pct,
            "totalCreditsEvaluated": total_credits,
            "courses": course_details,
        }

    async def get_accumulated_credits(self, user_id: str) -> Dict[str, Any]:
        """
        Clase: 2 (Institucional) | Créditos acumulados del estudiante.
        Suma los créditos de todos los cursos completados (status=Completed).
        Endpoint: GET /v1/users/{userId}/courses?status=Completed
        No incluye calificaciones individuales — es dato de matrícula, Clase 2.
        """
        user_id = self._normalize_user_id(user_id)
        response = await self._request(
            "GET",
            f"/learn/api/public/v1/users/{user_id}/courses",
            params={
                "availability.available": "No",  # cursos ya cerrados/completados
                "fields": "courseId,course,completed",
            },
        )
        completed_courses = [
            e for e in response.get("results", [])
            if e.get("completed") is True
        ]

        total_credits = 0.0
        course_list = []
        for enrollment in completed_courses:
            cid = enrollment.get("courseId") or enrollment.get("course", {}).get("id")
            course_name = enrollment.get("course", {}).get("name", cid)
            credits = float(enrollment.get("course", {}).get("credits", 0) or 0)
            total_credits += credits
            course_list.append({
                "courseId": cid,
                "courseName": course_name,
                "credits": credits,
            })

        return {
            "userId": user_id,
            "accumulatedCredits": round(total_credits, 1),
            "completedCoursesCount": len(course_list),
            "completedCourses": course_list,
        }


# Instancia global reutilizable (singleton)
bb_client = BlackboardClient()
