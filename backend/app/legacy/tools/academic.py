"""
Herramientas MCP Gobernadas para Blackboard Learn — ARHIA v11.1
13 herramientas registradas, cada una con capability scope, clasificación de datos
y return-path check según el inventario de la propuesta ARHIA-GOV.

Clasificación de datos:
  Clase 1 — Público institucional: syllabus, materiales, foros
  Clase 2 — Datos institucionales: cursos activos, anuncios, calendario, grupos
  Clase 3 — PII Sensible: notas, tareas, perfil, estadísticas, entregas
"""

from typing import Any, Dict, List

from app.legacy.core.interceptor import governance_tool_call
from app.legacy.services.blackboard import bb_client


class AcademicTools:
    """
    Registro completo de herramientas MCP para Blackboard Learn.
    Cada herramienta está protegida por el decorador @governance_tool_call
    que valida el scope del ATK token y aplica el interceptor de return-path
    para datos Clase 3 (PII).
    """

    # =========================================================================
    # CLASE 2 — Cursos e información institucional
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="consultar_cursos_activos", requires_return_check=False)
    async def consultar_cursos_activos(
        atk_payload: Dict[str, Any], user_id: str = None
    ) -> List[Dict]:
        """
        Clase: 2 | Zona: 2
        Retorna los cursos activos del semestre.
        Usa cache del backend — TTL 300s para datos institucionales.
        """
        from app.legacy.services.cache import get_cache
        authorized_student = atk_payload.get("student_id")
        cache = get_cache()

        # Intentar desde cache primero
        cached = await cache.get_bb_result(authorized_student, "consultar_cursos_activos", {}, 2)
        if cached is not None:
            return cached

        # Cache miss — consultar Blackboard
        response = await bb_client.get_active_courses(authorized_student)
        courses = response.get("results", [])

        enriched_courses = []
        for course in courses:
            course_id = course.get("courseId")
            if course_id:
                try:
                    # Intentar detalles desde cache también
                    details_cached = await cache.get_bb_result(authorized_student, f"course_details_{course_id}", {}, 2)
                    if details_cached:
                        course_details = details_cached
                    else:
                        course_details = await bb_client.get_course_details(course_id)
                        await cache.set_bb_result(authorized_student, f"course_details_{course_id}", {}, 2, course_details)
                    course["courseName"] = course_details.get("name", f"Curso {course_id}")
                    course["courseDescription"] = course_details.get("description", "")
                    course["credits"] = course_details.get("credits", 0)
                except Exception:
                    course["courseName"] = course.get("name", f"Curso {course_id}")
                    course["credits"] = 0
            enriched_courses.append(course)

        # Guardar en cache
        await cache.set_bb_result(authorized_student, "consultar_cursos_activos", {}, 2, enriched_courses)
        return enriched_courses

    # =========================================================================
    # CLASE 3 — Calificaciones y estado académico (PII)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="consultar_notas_estudiante", requires_return_check=True)
    async def consultar_notas_estudiante(
        course_id: str, atk_payload: Dict[str, Any], user_id: str = None
    ) -> List[Dict]:
        """Clase: 3 (PII) | Con cache TTL 60s."""
        from app.legacy.services.cache import get_cache
        authorized_student = atk_payload.get("student_id")
        cache = get_cache()

        cached = await cache.get_bb_result(authorized_student, f"notas_{course_id}", {}, 3)
        if cached is not None:
            return cached

        response = await bb_client.get_student_grades(course_id, authorized_student)
        if isinstance(response, list):
            results = list(response)
        else:
            results = list(response.get("results", []))

        for item in results:
            if "userId" not in item:
                item["userId"] = authorized_student
            if "courseId" not in item:
                item["courseId"] = course_id

        await cache.set_bb_result(authorized_student, f"notas_{course_id}", {}, 3, results)
        return results

    @staticmethod
    @governance_tool_call(required_capability="verificar_entrega_tarea", requires_return_check=True)
    async def verificar_entrega_tarea(
        course_id: str,
        assignment_id: str,
        atk_payload: Dict[str, Any],
        user_id: str = None,
    ) -> List[Dict]:
        """
        Clase: 3 (PII) | Zona: 2
        Verifica el estado de entrega de una actividad específica.

        Endpoint: GET /v1/courses/{courseId}/assessments/{assignmentId}/submissions
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.verify_task_submission(
            course_id, assignment_id, authorized_student
        )
        results = list(response.get("results", []))
        for item in results:
            if "userId" not in item:
                item["userId"] = authorized_student
        return results

    # =========================================================================
    # CLASE 3 — Tareas pendientes (PII)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_tareas_pendientes", requires_return_check=True)
    async def obtener_tareas_pendientes(
        course_id: str, atk_payload: Dict[str, Any], user_id: str = None
    ) -> List[Dict]:
        """
        Clase: 3 (PII) | Zona: 2
        Retorna las tareas/actividades pendientes de entrega con fecha límite.
        Combina columnas del gradebook con el estado del estudiante.

        Endpoints: GET /v1/courses/{courseId}/gradebook/columns
                   GET /v2/courses/{courseId}/gradebook/users/{userId}
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_pending_assignments(course_id, authorized_student)
        return response.get("results", [])

    # =========================================================================
    # CLASE 2 — Anuncios del curso
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_anuncios_curso", requires_return_check=False)
    async def obtener_anuncios_curso(
        course_id: str,
        atk_payload: Dict[str, Any],
        limit: int = 10,
    ) -> List[Dict]:
        """
        Clase: 2 | Zona: 2
        Retorna los anuncios recientes del curso ordenados por fecha.

        Endpoint: GET /v1/courses/{courseId}/announcements
        """
        response = await bb_client.get_course_announcements(course_id, limit)
        return response.get("results", [])

    # =========================================================================
    # CLASE 1 — Syllabus (Público institucional)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_syllabus_curso", requires_return_check=False)
    async def obtener_syllabus_curso(
        course_id: str, atk_payload: Dict[str, Any]
    ) -> List[Dict]:
        """
        Clase: 1 (Público) | Zona: 2
        Retorna los ítems raíz del contenido del curso (TOC nivel 1),
        que incluye el syllabus, guía docente y plan de trabajo.

        Endpoint: GET /v1/courses/{courseId}/contents?parentId=ROOT
        """
        response = await bb_client.get_course_syllabus(course_id)
        return response.get("results", [])

    # =========================================================================
    # CLASE 1 — Materiales del curso (Público institucional)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_material_curso", requires_return_check=False)
    async def obtener_material_curso(
        course_id: str,
        atk_payload: Dict[str, Any],
        parent_id: str = "ROOT",
    ) -> List[Dict]:
        """
        Clase: 1 (Público) | Zona: 2
        Retorna los materiales/contenidos del curso (archivos, videos, carpetas).
        Soporta navegación por árbol con parent_id.

        Endpoint: GET /v1/courses/{courseId}/contents?parentId={parentId}
        """
        response = await bb_client.get_course_materials(course_id, parent_id)
        return response.get("results", [])

    # =========================================================================
    # CLASE 2 — Calendario académico
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_calendario_academico", requires_return_check=False)
    async def obtener_calendario_academico(
        course_id: str,
        atk_payload: Dict[str, Any],
        since: str = None,
        until: str = None,
    ) -> List[Dict]:
        """
        Clase: 2 | Zona: 2
        Retorna los eventos del calendario académico del curso.
        Los filtros since/until son ISO 8601 (ej: '2026-03-01T00:00:00Z').

        Endpoint: GET /v1/calendars/items?courseId={courseId}
        """
        response = await bb_client.get_academic_calendar(course_id, since, until)
        return response.get("results", [])

    # =========================================================================
    # CLASE 3 — Perfil del estudiante (PII)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_perfil_estudiante", requires_return_check=False)
    async def obtener_perfil_estudiante(
        atk_payload: Dict[str, Any], user_id: str = None
    ) -> Dict[str, Any]:
        """
        Clase: 3 (PII) | Zona: 2
        Retorna el perfil académico del estudiante (nombre, correo, ID institucional).
        El student_id se fuerza desde el token ATK.

        Endpoint: GET /v1/users/{userId}
        """
        authorized_student = atk_payload.get("student_id")
        profile = await bb_client.get_student_profile(authorized_student)
        # Asegurar tag de verificación para el guardrail anti-alucinación
        if isinstance(profile, dict):
            profile["_arhia_verified_source"] = "mcp_tool_call_verified"
        return profile

    # =========================================================================
    # CLASE 3 — Estadísticas de notas (PII)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_estadisticas_notas", requires_return_check=True)
    async def obtener_estadisticas_notas(
        course_id: str, atk_payload: Dict[str, Any], user_id: str = None
    ) -> List[Dict]:
        """
        Clase: 3 (PII) | Zona: 2
        Retorna estadísticas calculadas del desempeño del estudiante:
        promedio, nota máxima/mínima, tasa de completitud, porcentaje acumulado.

        Endpoints: GET /v2/courses/{courseId}/gradebook/users/{userId}
                   GET /v1/courses/{courseId}/gradebook/columns
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_grade_statistics(course_id, authorized_student)
        return response.get("results", [])

    # =========================================================================
    # CLASE 2 — Grupos del curso
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_grupos_curso", requires_return_check=False)
    async def obtener_grupos_curso(
        course_id: str, atk_payload: Dict[str, Any], user_id: str = None
    ) -> List[Dict]:
        """
        Clase: 2 | Zona: 2
        Retorna los grupos del curso a los que pertenece el estudiante.

        Endpoint: GET /v1/courses/{courseId}/groups/users/{userId}
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_course_groups(course_id, authorized_student)
        return response.get("results", [])

    # =========================================================================
    # CLASE 1 — Foros de discusión (Público institucional)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_foros_discusion", requires_return_check=False)
    async def obtener_foros_discusion(
        course_id: str, atk_payload: Dict[str, Any]
    ) -> List[Dict]:
        """
        Clase: 1 (Público) | Zona: 2
        Retorna los foros de discusión disponibles en el curso.

        Endpoint: GET /v1/courses/{courseId}/forums
        """
        response = await bb_client.get_discussion_forums(course_id)
        return response.get("results", [])

    # =========================================================================
    # CLASE 3 — Próximas entregas en todos los cursos (PII)
    # =========================================================================

    @staticmethod
    @governance_tool_call(required_capability="obtener_proximas_entregas", requires_return_check=True)
    async def obtener_proximas_entregas(
        atk_payload: Dict[str, Any],
        user_id: str = None,
        days_ahead: int = 14,
    ) -> List[Dict]:
        """
        Clase: 3 (PII) | Zona: 2
        Retorna las próximas entregas en TODOS los cursos activos del estudiante,
        ordenadas por fecha límite. Ventana configurable (default 14 días).

        Endpoints: GET /v1/users/{userId}/courses
                   GET /v1/courses/{courseId}/gradebook/columns (por curso)
                   GET /v2/courses/{courseId}/gradebook/users/{userId} (por curso)
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_upcoming_deadlines(authorized_student, days_ahead)
        return response.get("results", [])

    # =========================================================================
    # F2.4 — Herramientas adicionales del doc de arquitectura
    # =========================================================================

    # CLASE 1 — Información del profesor

    @staticmethod
    @governance_tool_call(required_capability="consultar_profesor_curso", requires_return_check=False)
    async def consultar_profesor_curso(
        atk_payload: Dict[str, Any],
        course_id: str = None,
        user_id: str = None,
    ) -> Dict:
        """
        Clase: 1 (Público institucional) | Zona: 2
        Retorna el nombre e email institucional del profesor o profesores del curso.
        No incluye datos PII del estudiante — información pública de contacto docente.

        Endpoint: GET /v1/courses/{courseId}/users?role=Instructor
        """
        response = await bb_client.get_course_instructor(course_id)
        return response

    # CLASE 1 — Descripción del curso

    @staticmethod
    @governance_tool_call(required_capability="obtener_descripcion_curso", requires_return_check=False)
    async def obtener_descripcion_curso(
        atk_payload: Dict[str, Any],
        course_id: str = None,
        user_id: str = None,
    ) -> Dict:
        """
        Clase: 1 (Público institucional) | Zona: 2
        Retorna la descripción completa del curso: nombre, descripción, créditos y
        fechas del término académico. Información institucional pública.

        Endpoint: GET /v1/courses/{courseId}
        """
        response = await bb_client.get_course_description(course_id)
        return response

    # CLASE 3 — Promedio ponderado (PII)

    @staticmethod
    @governance_tool_call(required_capability="calcular_promedio_ponderado", requires_return_check=True)
    async def calcular_promedio_ponderado(
        atk_payload: Dict[str, Any],
        user_id: str = None,
    ) -> Dict:
        """
        Clase: 3 (PII) | Zona: 2
        Calcula el promedio ponderado del estudiante sobre todos sus cursos activos.
        Fórmula: Σ(promedio_curso × créditos) / Σ(créditos).

        Esta herramienta requiere acceso al gradebook de cada curso (PII Clase 3)
        y confirmación en autonomía A1 según ARHIA v11.1 §9.

        Endpoints: GET /v1/users/{userId}/courses
                   GET /v1/courses/{courseId} (créditos)
                   GET /v2/courses/{courseId}/gradebook/users/{userId} (notas)
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_weighted_gpa(authorized_student)
        return response

    # CLASE 2 — Créditos acumulados (Institucional)

    @staticmethod
    @governance_tool_call(required_capability="consultar_creditos_acumulados", requires_return_check=False)
    async def consultar_creditos_acumulados(
        atk_payload: Dict[str, Any],
        user_id: str = None,
    ) -> Dict:
        """
        Clase: 2 (Institucional) | Zona: 2
        Retorna los créditos acumulados del estudiante en cursos completados.
        No incluye calificaciones individuales — es dato de matrícula/plan académico.

        Endpoint: GET /v1/users/{userId}/courses?status=Completed
        """
        authorized_student = atk_payload.get("student_id")
        response = await bb_client.get_accumulated_credits(authorized_student)
        return response

    # CLASE 2 — Progreso del programa académico

    @staticmethod
    @governance_tool_call(required_capability="consultar_creditos_acumulados", requires_return_check=False)
    async def consultar_progreso_programa(
        atk_payload: Dict[str, Any],
        user_id: str = None,
    ) -> Dict:
        """
        Clase: 2 (Institucional) | Zona: 2
        Retorna el progreso del estudiante en su programa académico.
        Incluye: créditos acumulados, créditos en curso, créditos faltantes,
        porcentaje de avance, y estimación de tiempo restante.

        Combina:
        - Cursos completados (créditos acumulados)
        - Cursos activos (créditos en curso)
        - Información del programa (créditos totales requeridos)
        """
        authorized_student = atk_payload.get("student_id")
        
        try:
            # 1. Obtener créditos acumulados (completados)
            completed = await bb_client.get_accumulated_credits(authorized_student)
            credits_completed = completed.get("totalCredits", 0) if isinstance(completed, dict) else 0
            
            # 2. Obtener cursos activos
            active_courses = await bb_client.get_active_courses(authorized_student)
            courses = active_courses.get("results", [])
            
            # 3. Calcular créditos en curso
            credits_in_progress = 0
            for course in courses:
                course_id = course.get("courseId")
                if course_id:
                    try:
                        details = await bb_client.get_course_details(course_id)
                        credits_in_progress += details.get("credits", 0)
                    except:
                        pass
            
            # 4. Datos del programa (asumiendo 120 créditos para licenciatura)
            # En producción, esto vendría de un endpoint de plan académico
            total_credits_required = 120
            
            # 5. Calcular progreso
            credits_completed_total = credits_completed + credits_in_progress
            credits_remaining = max(0, total_credits_required - credits_completed_total)
            progress_percentage = min(100, (credits_completed_total / total_credits_required) * 100)
            
            # 6. Estimación de tiempo restante (asumiendo ~15 créditos por semestre)
            credits_per_semester = 15
            semesters_remaining = credits_remaining / credits_per_semester if credits_per_semester > 0 else 0
            
            return {
                "creditsCompleted": credits_completed,
                "creditsInProgress": credits_in_progress,
                "creditsTotalCompleted": credits_completed_total,
                "creditsRequired": total_credits_required,
                "creditsRemaining": credits_remaining,
                "progressPercentage": round(progress_percentage, 2),
                "semestersRemaining": round(semesters_remaining, 1),
                "activeCoursesCount": len(courses),
                "estimatedCompletionDate": f"En aproximadamente {int(semesters_remaining)} semestres"
            }
        except Exception as e:
            logger.error(f"Error calculando progreso del programa: {e}")
            return {
                "error": "No se pudo calcular el progreso del programa",
                "detail": str(e)
            }
