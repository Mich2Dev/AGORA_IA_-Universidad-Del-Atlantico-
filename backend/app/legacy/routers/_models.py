"""
Modelos Pydantic y registros compartidos — ARHIA v11.1
Importados por todos los routers para evitar dependencias circulares.
"""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# =============================================================================
# REGISTRO DE HERRAMIENTAS — Clasificación ARHIA v11.1
# Clase 1: público institucional | Clase 2: datos institucionales | Clase 3: PII
# =============================================================================
TOOL_REGISTRY: Dict[str, Dict] = {
    "consultar_cursos_activos":      {"classification": 2, "return_path": "N/A"},
    "consultar_notas_estudiante":    {"classification": 3, "return_path": "Verified"},
    "verificar_entrega_tarea":       {"classification": 3, "return_path": "Verified"},
    "obtener_tareas_pendientes":     {"classification": 3, "return_path": "Verified"},
    "obtener_perfil_estudiante":     {"classification": 3, "return_path": "N/A"},
    "obtener_estadisticas_notas":    {"classification": 3, "return_path": "Verified"},
    "obtener_proximas_entregas":     {"classification": 3, "return_path": "Verified"},
    "obtener_anuncios_curso":        {"classification": 2, "return_path": "N/A"},
    "obtener_calendario_academico":  {"classification": 2, "return_path": "N/A"},
    "obtener_grupos_curso":          {"classification": 2, "return_path": "N/A"},
    "consultar_creditos_acumulados": {"classification": 2, "return_path": "N/A"},
    "consultar_progreso_programa":   {"classification": 2, "return_path": "N/A"},
    "obtener_syllabus_curso":        {"classification": 1, "return_path": "N/A"},
    "obtener_material_curso":        {"classification": 1, "return_path": "N/A"},
    "obtener_foros_discusion":       {"classification": 1, "return_path": "N/A"},
    "consultar_profesor_curso":      {"classification": 1, "return_path": "N/A"},
    "obtener_descripcion_curso":     {"classification": 1, "return_path": "N/A"},
    "calcular_promedio_ponderado":   {"classification": 3, "return_path": "Verified"},
}

ALL_CAPABILITIES: List[str] = list(TOOL_REGISTRY.keys())
LOCAL_DEV_HOSTS = {"127.0.0.1", "::1", "localhost"}


# =============================================================================
# MODELOS PYDANTIC
# =============================================================================

class MCPRequest(BaseModel):
    parameters: Dict[str, Any]
    confirmed: bool = Field(
        False,
        description=(
            "Confirmacion explicita del estudiante para ejecutar la herramienta. "
            "Requerido en autonomia A0 (siempre) y A1 (Clase 3)."
        ),
    )


class LLMQueryRequest(BaseModel):
    messages: List[Dict[str, str]] = Field(..., description="Mensajes en formato OpenAI.")
    tool_results: Optional[Dict[str, Any]] = Field(None)
    classification: int = Field(2, ge=1, le=3)
    session_id: Optional[str] = Field(None)


class CSATRequest(BaseModel):
    trace_id: str = Field(..., description="trace_id del registro de ledger a calificar.")
    rating: int = Field(..., ge=1, le=5, description="Calificacion CSAT (1-5 estrellas).")


class RevokeTokenRequest(BaseModel):
    jti: str = Field(..., description="JWT ID del token a revocar.")
    expires_at: float = Field(..., description="Timestamp UNIX de expiracion del token.")
    reason: str = Field("admin_revocation", description="Motivo de la revocacion.")
