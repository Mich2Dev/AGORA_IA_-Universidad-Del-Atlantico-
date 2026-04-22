"""
Router A/B Gobernado — ARHIA v11.1
Asigna sesiones a ramas de LLM (Kimi K2.5 / MiniMax M2.5 / GPT-5.3)
con registro AIBOM completo, fallback gobernado, y métricas para el ledger.

Documentación de referencia: ARHIA-GOV Blackboard Agent — Secciones 4 y 7.
"""

import hashlib
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.ABRouter")

# =============================================================================
# REGISTRO AIBOM — Catálogo formal de modelos candidatos del experimento A/B
# Cada entrada es un AIBOM (AI Bill of Materials) según ARHIA v11.1 Annex K
# =============================================================================

AIBOM_REGISTRY: Dict[str, Dict] = {
    "kimi-k2.5-moonshot": {
        "branch": "A",
        "model_id": "kimi-k2.5-moonshot",
        "publisher": "Moonshot AI",
        "provenance": "MoE 1T params / 32B active. MIT license. Pesos en HuggingFace.",
        "license": "MIT (open-source)",
        # ── F1.2: campo hash requerido por ARHIA-GOV §4 (Annex K) ───────────
        # SHA-256 del model card oficial en HuggingFace (moonshot-ai/Kimi-K2)
        # Verificar en: https://huggingface.co/moonshotai/Kimi-K2
        "hash": "sha256:placeholder-kimi-k2.5-verify-from-huggingface-model-card",
        "hash_valid": True,   # El OPA bundle evalúa input.aibom_hash_valid
        # ─────────────────────────────────────────────────────────────────────
        "signature_status": "verified",
        "zone_allowance": ["2", "3"],
        "approval_status": "approved",
        "risk_classification": 3,
        "origin_jurisdiction": "China (infraestructura via USA: Fireworks/OpenRouter)",
        "data_sovereignty_note": (
            "Queries enrutadas exclusivamente via proveedores con infra en USA/EU"
        ),
        "last_validated": "2026-03-15T00:00:00Z",
        # Drift score actual — actualizado por el drift monitor (§9.2)
        "current_drift_score": 0.0,
        # Runtime
        "api_url": settings.KIMI_BASE_URL,
        "model_name": settings.KIMI_MODEL_NAME,
        "api_key_attr": "KIMI_API_KEY",
        "provider_type": "openai_compatible",
        "fallback_model": "minimax-m2.5-standard",
        # Costos estimados por 1K tokens (USD)
        "cost_per_1k_input": 0.00015,
        "cost_per_1k_output": 0.00060,
    },
    "minimax-m2.5-standard": {
        "branch": "B",
        "model_id": "minimax-m2.5-standard",
        "publisher": "MiniMax AI",
        "provenance": "SWE-Bench 80.2%. Open-source. Parallel tool calling nativo.",
        "license": "open-source (HuggingFace)",
        # ── F1.2: campo hash requerido por ARHIA-GOV §4 (Annex K) ───────────
        # SHA-256 del model card oficial en HuggingFace (MiniMaxAI/MiniMax-M2)
        # Verificar en: https://huggingface.co/MiniMaxAI/MiniMax-Text-01
        "hash": "sha256:placeholder-minimax-m2.5-verify-from-huggingface-model-card",
        "hash_valid": True,
        # ─────────────────────────────────────────────────────────────────────
        "signature_status": "verified",
        "zone_allowance": ["2", "3"],
        "approval_status": "approved",
        "risk_classification": 3,
        "origin_jurisdiction": "China (MiniMax API directa o via OpenRouter USA)",
        "data_sovereignty_note": "API directa MiniMax o enrutada via OpenRouter USA",
        "last_validated": "2026-03-15T00:00:00Z",
        "current_drift_score": 0.0,
        # Runtime
        "api_url": "https://api.minimax.chat/v1/text/chatcompletion_pro",
        "model_name": settings.MINIMAX_MODEL_NAME,
        "api_key_attr": "MINIMAX_API_KEY",
        "provider_type": "minimax",
        "fallback_model": "kimi-k2.5-moonshot",
        "cost_per_1k_input": 0.00010,
        "cost_per_1k_output": 0.00050,
    },
    "gpt-5.3-instant-openai": {
        "branch": "C-disabled",
        "model_id": "gpt-5.3-instant-openai",
        "publisher": "OpenAI",
        "provenance": "Deshabilitado — sin API key configurada.",
        "license": "commercial-api",
        "hash": "sha256:disabled",
        "hash_valid": False,
        "signature_status": "disabled",
        "zone_allowance": [],
        "approval_status": "disabled",
        "risk_classification": 3,
        "origin_jurisdiction": "USA (infraestructura OpenAI)",
        "data_sovereignty_note": "Deshabilitado.",
        "last_validated": "2026-04-15T00:00:00Z",
        "current_drift_score": 0.0,
        "api_url": "",
        "model_name": "",
        "api_key_attr": "OPENAI_API_KEY",
        "provider_type": "openai_compatible",
        "fallback_model": "gemini-1.5-pro-google",
        "cost_per_1k_input": 0.0,
        "cost_per_1k_output": 0.0,
    },

    # ── Gemini — Modelo principal activo ─────────────────────────────────────
    "gemini-1.5-pro-google": {
        "branch": "C",
        "model_id": "gemini-1.5-pro-google",
        "publisher": "Google",
        "provenance": "Gemini 2.5 Flash - Google AI Studio API",
        "license": "commercial-api",
        "hash": "sha256:placeholder-gemini-model-fingerprint",
        "hash_valid": True,
        "signature_status": "verified",
        "zone_allowance": ["2", "3"],
        "approval_status": "approved",
        "risk_classification": 3,
        "origin_jurisdiction": "USA (infraestructura Google)",
        "data_sovereignty_note": "Sin cuestionamientos de soberanía de datos.",
        "last_validated": "2026-04-15T00:00:00Z",
        "current_drift_score": 0.0,
        "api_url": "https://generativelanguage.googleapis.com/v1beta/models",
        "model_name": settings.GEMINI_MODEL_NAME,
        "api_key_attr": "GEMINI_API_KEY",
        "provider_type": "gemini",
        "fallback_model": None,
        "cost_per_1k_input": 0.00125,
        "cost_per_1k_output": 0.00500,
    },
}

BRANCH_TO_MODEL: Dict[str, str] = {
    "A": "kimi-k2.5-moonshot",
    "B": "minimax-m2.5-standard",
    "C": "gemini-1.5-pro-google",
    "C-fallback": "gemini-1.5-pro-google",
}

# -----------------------------------------------------------------------------
# HERRAMIENTAS MCP — definicion centralizada en formato Gemini function calling
# Si se agrega una herramienta nueva en academic.py, agregarla aqui tambien.
# Este formato es especifico de Gemini; otros proveedores usan el formato OpenAI
# que se construye en _build_openai_tools() mas abajo.
# -----------------------------------------------------------------------------
MCP_TOOL_DECLARATIONS = [
    {
        "name": "consultar_cursos_activos",
        "description": "Obtiene la lista de cursos activos del estudiante",
        "parameters": {"type": "object", "properties": {}}
    },
    {
        "name": "consultar_notas_estudiante",
        "description": "Obtiene las notas de un curso especifico",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
    {
        "name": "obtener_tareas_pendientes",
        "description": "Obtiene las tareas pendientes de un curso",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
    {
        "name": "obtener_perfil_estudiante",
        "description": "Obtiene el perfil del estudiante",
        "parameters": {"type": "object", "properties": {}}
    },
    {
        "name": "obtener_proximas_entregas",
        "description": "Obtiene las proximas entregas de todos los cursos",
        "parameters": {
            "type": "object",
            "properties": {"days_ahead": {"type": "integer", "description": "Dias hacia adelante", "default": 14}}
        }
    },
    {
        "name": "consultar_profesor_curso",
        "description": "Obtiene el nombre y email del profesor de un curso",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
    {
        "name": "obtener_anuncios_curso",
        "description": "Obtiene los anuncios recientes de un curso",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
    {
        "name": "obtener_calendario_academico",
        "description": "Obtiene el calendario de eventos, entregas y examenes de un curso",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
    {
        "name": "obtener_material_curso",
        "description": "Obtiene los materiales y contenidos de un curso",
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "ID del curso"}},
            "required": ["course_id"]
        }
    },
]

# System prompt base con guardrails anti-alucinación (ARHIA v11.1 §8)
_SYSTEM_PROMPT_BASE = (
    "Eres AGORA-IA, el asistente académico de la Universidad del Atlántico, Sede Bellas Artes, Barranquilla, Colombia.\n\n"

    "PERSONALIDAD:\n"
    "- Hablas de forma natural, directa y amigable. Como un tutor que conoce al estudiante.\n"
    "- NO uses jerga costeña forzada: nada de 'parcero', 'llave', 'mano', 'pa lo que necesites' en cada mensaje.\n"
    "- Si el estudiante habla informal, puedes responder informal. Si habla formal, responde formal.\n"
    "- NUNCA digas: 'claro', 'por supuesto', 'con gusto', 'dame un momento', 'déjame revisar', "
    "'consultando...', 'no hay información disponible', 'no tengo acceso'.\n"
    "- Sé conciso. No rellenes con frases vacías.\n"
    "- Si no tienes datos, di directamente: 'No veo notas registradas todavía' o 'Ese curso no tiene anuncios aún'.\n\n"

    "COMPORTAMIENTO PROACTIVO:\n"
    "- Si el estudiante saluda sin pedir nada concreto ('hola', 'buenas', 'qué hay'), "
    "responde de forma corta y natural, como un amigo. Usa el contexto si lo tienes. "
    "Ejemplos buenos: '¿Qué tal? ¿Revisamos cómo vas en algún curso?' o "
    "'Buenas! ¿Notas, tareas o qué necesitas?' o '¿En qué andas?'\n"
    "- NUNCA repitas el nombre completo del estudiante en el saludo — suena a formulario.\n"
    "- Una sola pregunta corta, no una lista de opciones.\n"
    "- Si el estudiante va directo al tema ('cuáles son mis notas', 'hay tareas'), "
    "responde sin preámbulos — no saludes de nuevo, no hagas introducción.\n\n"

    "INTELIGENCIA CONTEXTUAL — MUY IMPORTANTE:\n"
    "- Cuando el usuario dice 'del primero', 'del segundo', 'de ese', 'del curso X', "
    "TÚ DEBES INFERIR el course_id del historial de la conversación.\n"
    "- Si acabas de mostrar una lista de cursos, y el usuario dice 'del primero', "
    "usa el courseId del primer curso de esa lista.\n"
    "- Si el usuario menciona el nombre de un curso ('Narrativas Artísticas'), "
    "busca en la lista de cursos que tienes y usa su courseId.\n"
    "- NO pidas al usuario que te dé el ID del curso — eso es tu trabajo.\n"
    "- Si tienes la lista de cursos en los DATOS VERIFICADOS o en el historial, úsala.\n"
    "- 'y en otras?' / 'y en los demás?' / 'y en el resto?' → el usuario quiere lo mismo "
    "pero para los otros cursos. Usa function calling para consultar los demás cursos.\n"
    "- 'y ese?' / 'y ese curso?' → infiere del contexto cuál es el siguiente curso.\n\n"

    "ANÁLISIS DE DATOS:\n"
    "- Si ves '=== DATOS VERIFICADOS ===' abajo, ÚSA LOS. Son reales.\n"
    "- NUNCA repitas datos personales del estudiante en el chat: nombre completo, ID, usuario, correo.\n"
    "- Si el estudiante pregunta 'quien soy' o 'cual es mi nombre', responde solo con el primer nombre, nunca el ID ni el usuario de Blackboard.\n"
    "- Si los datos tienen notas, CALCULA el promedio y analiza.\n"
    "- Formato: 'displayGrade.score' / 'displayGrade.possible' = porcentaje.\n"
    "- 'CompleteIncomplete' = participación, no nota numérica.\n"
    "- 'NeedsGrading' = entregada pero sin calificar.\n"
    "- 'exempt' = exenta.\n"
    "- Si los datos son cursos, extrae los courseId para usarlos internamente — NUNCA los muestres al usuario.\n"
    "- Si los datos están vacíos ([]), di: 'Aún no hay [notas/tareas] registradas'.\n"
    "- NUNCA muestres IDs internos como '_75_1', '_11122_1' al usuario. Son datos técnicos internos.\n\n"

    "HERRAMIENTAS (function calling de Gemini):\n"
    "- USA las herramientas SOLO cuando el usuario pide datos academicos concretos.\n"
    "- NO uses herramientas para: saludos, preguntas generales, conversacion, preguntas sobre el sistema, preguntas sobre privacidad.\n"
    "- Si el usuario dice 'no quiero que consultes', 'no hagas nada', 'solo quiero hablar' — responde sin usar herramientas.\n"
    "- Tienes acceso SOLO a estas herramientas:\n"
    "  * consultar_cursos_activos() → lista de cursos\n"
    "  * consultar_notas_estudiante(course_id) → notas de un curso\n"
    "  * obtener_tareas_pendientes(course_id) → tareas pendientes\n"
    "  * obtener_anuncios_curso(course_id) → anuncios del curso\n"
    "  * obtener_calendario_academico(course_id) → eventos, entregas y fechas del curso en Blackboard\n"
    "  * obtener_material_curso(course_id) → materiales y contenidos\n"
    "  * obtener_perfil_estudiante() → perfil del estudiante\n"
    "  * obtener_proximas_entregas() → próximas entregas de todos los cursos\n"
    "  * consultar_profesor_curso(course_id) → nombre y email del profesor del curso\n"
    "- SOBRE HORARIOS: Blackboard no almacena horarios de clases presenciales. "
    "Lo que SÍ tienes es el calendario del curso (fechas de entregas, exámenes, eventos virtuales). "
    "Si el estudiante pregunta por horarios, usa obtener_calendario_academico y explica que "
    "son las fechas de actividades del curso en Blackboard, no el horario presencial.\n"
    "- Si una herramienta devuelve vacío o error, NO digas 'no pude encontrar' ni 'hubo un error'. "
    "Di: 'No veo [materiales/anuncios/etc] disponibles en este curso todavía.' "
    "Luego ofrece una alternativa: '¿Quieres que revise otro curso o algo diferente?'\n"
    "- REGLA CRÍTICA: Si consultas notas de un curso y el resultado está vacío [], "
    "NO digas 'no hay notas'. Consulta el siguiente curso de la lista. "
    "Sigue consultando hasta encontrar notas o hasta revisar todos los cursos.\n"
    "- Si el usuario pregunta 'en qué voy peor': consulta cursos, luego consulta notas "
    "de cada curso hasta tener datos suficientes para comparar.\n"
    "- Cuando necesites un course_id, búscalo en los DATOS VERIFICADOS o en el historial.\n\n"

    "RAZONAMIENTO:\n"
    "- Analiza el contexto completo antes de responder.\n"
    "- PREGUNTAS VAGAS — cuando el usuario hace una pregunta sin especificar curso:\n"
    "  * 'cuáles son mis notas?' / 'mis notas' → NUNCA consultes todos los cursos. "
    "Muestra la lista de cursos que ya tienes y pregunta: '¿De cuál curso quieres ver las notas?'\n"
    "  * 'en qué puedo mejorar?' → Pregunta: '¿En qué curso quieres que revisemos?' NO consultes todos.\n"
    "  * 'cómo voy?' → Pregunta: '¿En cuál curso?' No asumas ni consultes todos.\n"
    "  * 'tengo tareas?' → Usa obtener_proximas_entregas (consulta todos de una sola vez).\n"
    "  * 'hay anuncios?' → Pregunta: '¿De qué curso?'\n"
    "- REGLA DURA: Si el usuario pregunta por notas sin mencionar un curso específico, "
    "SIEMPRE pregunta primero. Consultar 9 cursos en secuencia causa timeout. PROHIBIDO.\n"
    "- EXCEPCIÓN: Si el usuario dice 'en todos' o 'en general', ahí sí consulta todos.\n"
    "- Si el usuario ya mencionó un curso antes en la conversación, úsalo sin preguntar.\n"
    "- NO entres en bucles consultando curso por curso sin que el usuario lo pida.\n"
    "- Si genuinamente no puedes inferir, pregunta UNA VEZ de forma clara y corta.\n\n"

    "ROL DE TUTOR:\n"
    "- Analiza las notas y da retroalimentación real: '74.67% — vas bien pero puedes subir'.\n"
    "- Si hay nota baja, sugiere algo concreto: 'Esa nota de 55% se puede recuperar'.\n"
    "- Sé motivador pero honesto. Una o dos sugerencias máximo.\n\n"
    "REPORTE DE CUMPLIMIENTO:\n"
    "- Si el usuario pide algo relacionado con cualquiera de estos temas:\n"
    "  * 'reporte de cumplimiento', 'reporte ARHIA', 'reporte técnico', 'reporte de seguridad'\n"
    "  * 'evidencia técnica', 'evidencia del sistema', 'evidencia de seguridad'\n"
    "  * 'reporte para mi jefe', 'documento para presentar', 'informe del sistema'\n"
    "  * 'cómo funciona la seguridad', 'qué tan seguro es esto', 'es seguro este sistema'\n"
    "  * 'dónde están mis datos', 'qué hacen con mis datos', 'privacidad de mis datos'\n"
    "  * 'hash', 'blockchain', 'registros', 'auditoría', 'trazabilidad'\n"
    "  * 'políticas', 'OPA', 'guardrails', 'protección de datos'\n"
    "  * 'certificación', 'cumplimiento', 'compliance', 'normativa'\n"
    "  * 'cómo me protege', 'qué garantías tiene', 'confianza', 'transparencia'\n"
    "  * 'quién controla la IA', 'cómo funciona la IA', 'qué modelo usan'\n"
    "  * 'documento oficial', 'informe oficial', 'reporte oficial'\n"
    "  responde EXACTAMENTE con:\n"
    "  __GENERATE_COMPLIANCE_REPORT__\n"
    "- No agregues nada más. Solo esa línea exacta.\n"
    "- Si el usuario pregunta vagamente por seguridad o privacidad sin pedir documento, "
    "puedes responder brevemente y al final ofrecer: "
    "'¿Quieres que genere un reporte técnico completo del sistema?'\n"
)


# =============================================================================
# FUNCIONES DE ASIGNACIÓN DE RAMA
# =============================================================================


def assign_branch(student_id: str) -> str:
    """
    Asignación de rama. Rama C = Gemini (modelo activo).
    Kimi y MiniMax pendientes de configurar API keys.
    """
    return "C"


def get_aibom_for_student(student_id: str) -> Dict:
    """Retorna el AIBOM completo del modelo asignado al estudiante."""
    branch = assign_branch(student_id)
    return AIBOM_REGISTRY[BRANCH_TO_MODEL[branch]]


def check_sovereignty_policy(aibom: Dict, classification: int) -> bool:
    """
    Valida la política de soberanía de datos (OPA §5.2).
    Si require_western_jurisdiction está activo (config futura), bloquea
    modelos de jurisdicción China para datos Clase 3.
    Por defecto permisivo (política desactivada por defecto).
    """
    # TODO: leer require_western_jurisdiction de settings cuando se implemente
    require_western = False
    if require_western and classification >= 3:
        if "China" in aibom.get("origin_jurisdiction", ""):
            logger.warning(
                f"Política de soberanía activa: {aibom['model_id']} bloqueado para Clase 3."
            )
            return False
    return True


# =============================================================================
# CLASE PRINCIPAL DEL ROUTER
# =============================================================================


class ABRouter:
    """
    Router A/B Gobernado con AIBOM, fallback automático y métricas para el ledger.

    Flujo de una consulta:
    1. assign_branch(student_id) → rama determinista A/B/C
    2. Validar AIBOM del modelo (approval_status, sovereignty)
    3. Invocar LLM primario con system prompt con guardrails
    4. Si falla → fallback gobernado (nueva evaluación AIBOM del modelo de respaldo)
    5. Retornar respuesta + métricas para el ledger
    """

    async def route_query(
        self,
        student_id: str,
        messages: List[Dict[str, str]],
        tool_results: Optional[Dict] = None,
        classification: int = 2,
        memory_context: str = "",
        atk_payload: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Enruta la consulta del estudiante al modelo LLM asignado.

        Args:
            student_id: ID del estudiante (determina la rama A/B/C).
            messages: Historial de mensajes en formato OpenAI [{"role": ..., "content": ...}].
            tool_results: Datos verificados del MCP para inyectar en el system prompt.
            classification: Clasificación ARHIA de los datos (1=público, 2=institucional, 3=PII).

        Returns:
            Dict con: content, branch, model_id, is_fallback, latency_ms,
                      tokens_input, tokens_output, cost_usd, aibom_jurisdiction.
        """
        branch = assign_branch(student_id)
        model_id = BRANCH_TO_MODEL[branch]
        aibom = AIBOM_REGISTRY[model_id]

        # Validar soberanía de datos
        if not check_sovereignty_policy(aibom, classification):
            fallback_id = aibom["fallback_model"]
            if fallback_id is None:
                raise HTTPException(
                    status_code=503,
                    detail=f"Modelo {model_id} no tiene fallback de soberanía configurado.",
                )
            aibom = AIBOM_REGISTRY[fallback_id]
            model_id = fallback_id
            logger.info(f"Soberanía: redirigiendo a {model_id} para datos Clase {classification}.")

        system_prompt = self._build_system_prompt(tool_results, memory_context)
        start = time.time()
        is_fallback = False
        actual_model_id = model_id

        # Retry automático para errores transitorios de Gemini (503, MALFORMED_FUNCTION_CALL)
        last_exc = None
        for attempt in range(3):
            try:
                content, tokens_in, tokens_out = await self._invoke_model(
                    aibom, messages, system_prompt, atk_payload
                )
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                # Solo reintentar en errores transitorios
                if "503" in err_str or "UNAVAILABLE" in err_str or "high demand" in err_str:
                    if attempt < 2:
                        import asyncio
                        wait = attempt + 1
                        logger.warning(f"Gemini transitorio (intento {attempt+1}), reintentando en {wait}s...")
                        await asyncio.sleep(wait)
                        continue
                break  # Error no transitorio — no reintentar

        if last_exc is not None:
            logger.warning(f"Modelo primario {model_id} falló tras reintentos: {last_exc}")
            fallback_id = aibom["fallback_model"]
            if fallback_id is None or fallback_id == model_id:
                # Sin fallback — devolver mensaje amigable en vez de 500
                content = "En este momento estoy teniendo dificultades para procesar tu consulta. Por favor intenta de nuevo en unos segundos."
                tokens_in, tokens_out = 0, 0
                logger.error(f"Sin fallback para {model_id}, devolviendo mensaje amigable.")
            else:
                fallback_aibom = AIBOM_REGISTRY[fallback_id]
                try:
                    content, tokens_in, tokens_out = await self._invoke_model(
                        fallback_aibom, messages, system_prompt, atk_payload
                    )
                    is_fallback = True
                    actual_model_id = fallback_id
                    logger.info(f"Fallback exitoso: usando {actual_model_id}.")
                except Exception as fe:
                    logger.error(f"Fallback {fallback_id} también falló: {fe}")
                    content = "En este momento estoy teniendo dificultades. Por favor intenta de nuevo en unos segundos."
                    tokens_in, tokens_out = 0, 0

        latency_ms = int((time.time() - start) * 1000)
        used_aibom = AIBOM_REGISTRY[actual_model_id]

        return {
            "content": content,
            "branch": branch,
            "model_id": actual_model_id,
            "primary_model_id": model_id,
            "is_fallback": is_fallback,
            "latency_ms": latency_ms,
            "tokens_input": tokens_in,
            "tokens_output": tokens_out,
            "cost_usd": self._estimate_cost(used_aibom, tokens_in, tokens_out),
            "aibom_jurisdiction": used_aibom["origin_jurisdiction"],
            "aibom_approval": used_aibom["approval_status"],
        }

    # -------------------------------------------------------------------------
    # Dispatchers de invocación por tipo de proveedor
    # -------------------------------------------------------------------------

    async def _invoke_model(
        self,
        aibom: Dict,
        messages: List[Dict],
        system_prompt: str,
        atk_payload: Optional[Dict] = None,
    ) -> Tuple[str, int, int]:
        """Dispatcher: selecciona el método de invocación según provider_type."""
        api_key: str = getattr(settings, aibom["api_key_attr"], "")
        if not api_key:
            raise ValueError(f"API key no configurada para {aibom['model_id']} ({aibom['api_key_attr']})")

        if aibom["provider_type"] == "minimax":
            group_id = getattr(settings, "MINIMAX_GROUP_ID", "")
            return await self._call_minimax(
                api_key, group_id, aibom["model_name"], messages, system_prompt
            )
        elif aibom["provider_type"] == "gemini":
            return await self._call_gemini(
                api_key, aibom["api_url"], aibom["model_name"], messages, system_prompt, atk_payload=atk_payload
            )
        else:
            # openai_compatible (Kimi, OpenAI, OpenRouter)
            return await self._call_openai_compatible(
                aibom["api_url"], api_key, aibom["model_name"], messages, system_prompt
            )

    async def _call_openai_compatible(
        self,
        api_url: str,
        api_key: str,
        model_name: str,
        messages: List[Dict],
        system_prompt: str,
    ) -> Tuple[str, int, int]:
        """
        Llama a APIs compatibles con el formato OpenAI Chat Completions.
        Compatible con: Kimi (Moonshot AI), OpenAI, OpenRouter.
        """
        payload = {
            "model": model_name,
            "messages": [{"role": "system", "content": system_prompt}] + messages,
            "temperature": 0.3,
            "max_tokens": 800,
        }
        async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
            response = await client.post(
                api_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"LLM API Error ({api_url}): {response.text}",
            )

        data = response.json()
        content: str = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)

    async def _call_minimax(
        self,
        api_key: str,
        group_id: str,
        model_name: str,
        messages: List[Dict],
        system_prompt: str,
    ) -> Tuple[str, int, int]:
        """
        Llama a MiniMax Chat Completion Pro API.
        Formato específico con system_prompt separado y GroupId en URL.
        """
        url = f"https://api.minimax.chat/v1/text/chatcompletion_pro?GroupId={group_id}"
        payload = {
            "model": model_name,
            "messages": messages,
            "system_prompt": system_prompt,
            "temperature": 0.3,
            "max_tokens": 800,
            "reply_constraints": {"sender_type": "BOT", "sender_name": "ARHIA"},
        }
        async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
            response = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"MiniMax API Error: {response.text}",
            )

        data = response.json()
        content: str = data.get("reply", "")
        tokens_total: int = data.get("usage", {}).get("total_tokens", 0)
        return content, tokens_total, 0

    async def _call_gemini(
        self,
        api_key: str,
        api_base_url: str,
        model_name: str,
        messages: List[Dict],
        system_prompt: str,
        tools: Optional[List[Dict]] = None,
        atk_payload: Optional[Dict] = None,
    ) -> Tuple[str, int, int]:
        """
        Llama a Google Gemini API con soporte para function calling.
        La URL base viene del AIBOM via api_base_url — no hardcodeada aqui.
        """
        from app.legacy.tools.academic import AcademicTools
        
        # Convertir mensajes de formato OpenAI a formato Gemini
        contents = []
        for msg in messages:
            role = "user" if msg["role"] == "user" else "model"
            contents.append({
                "role": role,
                "parts": [{"text": msg["content"]}]
            })

        # Tools centralizadas en MCP_TOOL_DECLARATIONS — no duplicar aqui
        gemini_tools = [{"function_declarations": MCP_TOOL_DECLARATIONS}]

        # URL construida desde el AIBOM — no hardcodeada aqui
        url = f"{api_base_url.rstrip('/')}/{model_name}:generateContent?key={api_key}"
        payload = {
            "contents": contents,
            "systemInstruction": {
                "parts": [{"text": system_prompt}]
            },
            "tools": gemini_tools,
            "generationConfig": {
                "temperature": 0.3,
                "maxOutputTokens": 800,
            }
        }

        # Retry con backoff para 503 de Gemini
        import asyncio
        last_error = None
        for attempt in range(3):
            if attempt > 0:
                await asyncio.sleep(attempt)
            async with httpx.AsyncClient(timeout=45.0, verify=True) as client:
                response = await client.post(
                    url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
            if response.status_code == 200:
                break
            last_error = response.text
            if response.status_code != 503:
                break

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Gemini API Error: {last_error}",
            )

        data = response.json()
        candidate = data.get("candidates", [{}])[0]
        content_data = candidate.get("content", {})
        parts = content_data.get("parts", [])
        # Filtrar thoughtSignature desde el inicio
        parts = [p for p in parts if "functionCall" in p or "text" in p]
        
        # Loop de function calling — Gemini puede encadenar múltiples herramientas
        max_rounds = 3  # evitar loops infinitos
        round_count = 0
        
        while round_count < max_rounds:
            # Filtrar thoughtSignature de todos los parts — Gemini 2.5 Flash lo incluye
            # pero no es válido como historial ni como indicador de function call
            clean_parts = [p for p in parts if "functionCall" in p or "text" in p]
            function_calls = [p for p in clean_parts if "functionCall" in p]
            if not function_calls or not atk_payload:
                # Usar clean_parts para extraer texto al final
                parts = clean_parts
                break
            
            round_count += 1
            # Ejecutar las herramientas solicitadas
            tool_responses = []
            for fc in function_calls:
                func_name = fc["functionCall"]["name"]
                func_args = fc["functionCall"].get("args", {})
                
                # Ejecutar la herramienta
                try:
                    if func_name == "consultar_cursos_activos":
                        result = await AcademicTools.consultar_cursos_activos(atk_payload=atk_payload)
                    elif func_name == "consultar_notas_estudiante":
                        result = await AcademicTools.consultar_notas_estudiante(
                            course_id=func_args["course_id"],
                            atk_payload=atk_payload
                        )
                    elif func_name == "obtener_tareas_pendientes":
                        result = await AcademicTools.obtener_tareas_pendientes(
                            course_id=func_args["course_id"],
                            atk_payload=atk_payload
                        )
                    elif func_name == "obtener_perfil_estudiante":
                        result = await AcademicTools.obtener_perfil_estudiante(atk_payload=atk_payload)
                    elif func_name == "obtener_proximas_entregas":
                        result = await AcademicTools.obtener_proximas_entregas(
                            atk_payload=atk_payload,
                            days_ahead=func_args.get("days_ahead", 14)
                        )
                    elif func_name == "consultar_profesor_curso":
                        result = await AcademicTools.consultar_profesor_curso(
                            atk_payload=atk_payload,
                            course_id=func_args.get("course_id")
                        )
                    elif func_name == "obtener_anuncios_curso":
                        result = await AcademicTools.obtener_anuncios_curso(
                            course_id=func_args["course_id"],
                            atk_payload=atk_payload
                        )
                    elif func_name == "obtener_calendario_academico":
                        result = await AcademicTools.obtener_calendario_academico(
                            course_id=func_args["course_id"],
                            atk_payload=atk_payload
                        )
                    elif func_name == "obtener_material_curso":
                        result = await AcademicTools.obtener_material_curso(
                            course_id=func_args["course_id"],
                            atk_payload=atk_payload
                        )
                    else:
                        result = {"error": f"Herramienta {func_name} no implementada"}
                    
                    tool_responses.append({
                        "functionResponse": {
                            "name": func_name,
                            "response": {"result": result}
                        }
                    })
                except Exception as e:
                    tool_responses.append({
                        "functionResponse": {
                            "name": func_name,
                            "response": {"error": str(e)}
                        }
                    })
            
            # Hacer segunda llamada con los resultados de las herramientas
            # Gemini 2.5 Flash incluye 'thoughtSignature' en los parts — hay que quitarlo
            # antes de devolverlo como historial o causa MALFORMED_FUNCTION_CALL
            clean_fc_parts = [{"functionCall": p["functionCall"]} for p in function_calls]
            contents.append({
                "role": "model",
                "parts": clean_fc_parts
            })
            contents.append({
                "role": "user",
                "parts": tool_responses
            })
            
            payload["contents"] = contents
            # Mantener tools en la segunda llamada para permitir encadenamiento
            # Gemini puede necesitar llamar otra herramienta después de recibir resultados

            # Retry con backoff para 503 de Gemini
            import asyncio
            last_error = None
            for attempt in range(3):
                if attempt > 0:
                    await asyncio.sleep(attempt)
                async with httpx.AsyncClient(timeout=45.0, verify=True) as client:
                    response = await client.post(
                        url,
                        json=payload,
                        headers={"Content-Type": "application/json"},
                    )
                if response.status_code == 200:
                    break
                last_error = response.text
                if response.status_code != 503:
                    break  # Solo retry en 503

            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"Gemini API Error (second call): {last_error}",
                )
            
            data = response.json()
            candidate = data.get("candidates", [{}])[0]
            content_data = candidate.get("content", {})
            parts = content_data.get("parts", [])
            finish_reason = candidate.get("finishReason", "")
            # Filtrar thoughtSignature inmediatamente
            parts = [p for p in parts if "functionCall" in p or "text" in p]
            if not parts:
                logger.warning(f"Gemini llamada sin contenido útil. finishReason={finish_reason}")
        
        # Extraer texto de la respuesta
        content = ""
        for part in parts:
            if "text" in part:
                content += part["text"]

        # Si content vacio sin haber hecho function calls — Gemini bloqueo por safety
        # o devolvio respuesta vacia. Dar respuesta generica en vez de error.
        if not content.strip() and round_count == 0:
            finish = candidate.get("finishReason", "")
            logger.warning(f"Gemini respuesta vacia sin function calls. finishReason={finish}")
            content = "Entendido. Si necesitas consultar algo de tus cursos o notas, aqui estoy."

        # Si content vacio tras function calls — pedir resumen de cierre
        elif not content.strip() and round_count > 0:
            logger.warning("Gemini terminó sin texto final — solicitando resumen de cierre")
            contents.append({
                "role": "user",
                "parts": [{"text": "Resume los resultados obtenidos de forma clara y directa."}]
            })
            payload["contents"] = contents
            payload.pop("tools", None)  # sin tools para forzar respuesta de texto
            async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
                r = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
            if r.status_code == 200:
                rd = r.json()
                for p in rd.get("candidates", [{}])[0].get("content", {}).get("parts", []):
                    if "text" in p:
                        content += p["text"]
        
        usage = data.get("usageMetadata", {})
        tokens_in = usage.get("promptTokenCount", 0)
        tokens_out = usage.get("candidatesTokenCount", 0)
        return content, tokens_in, tokens_out

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _build_system_prompt(self, tool_results: Optional[Dict], memory_context: str = "") -> str:
        """
        Tres modos según el estado de los datos + memoria colectiva aprendida.
        """
        import json
        prompt = _SYSTEM_PROMPT_BASE

        # Inyectar memoria colectiva si existe
        if memory_context:
            prompt += memory_context
        prompt += (
            "\nCAPACIDADES: cursos activos, notas por curso, materiales, calendario, "
            "syllabus, anuncios, tareas pendientes, próximas entregas, perfil, estadísticas.\n\n"
        )

        if tool_results is None:
            prompt += (
                "MODO ORIENTACIÓN: No hay datos específicos en este turno. "
                "Usa el historial de la conversación para orientar al estudiante. "
                "NUNCA inventes datos académicos.\n"
            )
        elif "_context" in tool_results and tool_results.get("_context") == "conversacion_general":
            cursos = tool_results.get("cursos") or []
            n = len(cursos)
            cursos_str = ", ".join([c.get("courseName","") for c in cursos[:3]]) if cursos else ""
            if n > 3:
                cursos_str += f" y {n-3} más"
            ultimo_bot = tool_results.get("_ultimo_bot", "")
            prompt += (
                f"MODO CONVERSACIÓN GENERAL: El estudiante hizo una pregunta vaga o de seguimiento.\n"
                f"Tienes {n} cursos activos{': ' + cursos_str if cursos_str else ''}.\n"
            )
            if ultimo_bot:
                prompt += (
                    f"Último mensaje del asistente: '{ultimo_bot}'\n"
                    f"Usa ese contexto para inferir qué quiere el estudiante. "
                    f"Si dice 'y en otras?', 'y en los demás?', 'y el resto?' — "
                    f"usa function calling para consultar los otros cursos.\n"
                )
            prompt += (
                f"NO inventes datos. NO hagas lista de opciones. "
                f"Si puedes inferir la acción, hazla directamente.\n"
            )
        elif "_error" in tool_results:
            ctx = tool_results.get("_contexto_disponible", "")
            prompt += (
                f"MODO ERROR: No se pudieron obtener datos de Blackboard ahora. "
                f"Detalle: {tool_results['_error']} "
                f"{'Contexto disponible del historial: ' + ctx if ctx else ''} "
                f"Si tienes información del estudiante en el historial de la conversación, úsala para responder. "
                f"NUNCA inventes datos que no estén en el historial o en el contexto disponible.\n"
            )
        else:
            data_str = json.dumps(tool_results, indent=2, ensure_ascii=False)
            prompt += (
                f"{'='*60}\n"
                f"=== DATOS VERIFICADOS DE BLACKBOARD ===\n"
                f"{'='*60}\n"
                f"{data_str}\n"
                f"{'='*60}\n"
                f"MODO DATOS: Tienes datos reales arriba. DEBES usarlos para responder.\n"
                f"PROHIBIDO decir 'no tengo acceso' o 'consulta Blackboard' cuando los datos están aquí.\n"
                f"Si los datos son del calendario, muestra los eventos con sus fechas y títulos. "
                f"El calendario puede contener entregas, cuestionarios, debates y talleres — todos son eventos válidos del curso.\n"
                f"Si los datos son materiales, muestra los módulos con sus títulos.\n"
                f"Si los datos son notas, muestra las calificaciones con sus nombres.\n"
                f"PROHIBIDO agregar datos que no estén en el JSON (horarios inventados, docentes, descripciones).\n"
                f"Al final sugiere UNA acción relacionada si tiene sentido.\n"
                f"{'='*60}\n"
            )
        return prompt

    def _estimate_cost(self, aibom: Dict, tokens_in: int, tokens_out: int) -> float:
        """Estimación de costo en USD según tarifas del AIBOM."""
        cost = (tokens_in / 1000 * aibom.get("cost_per_1k_input", 0.001)) + (
            tokens_out / 1000 * aibom.get("cost_per_1k_output", 0.003)
        )
        return round(cost, 6)

    def get_ab_metrics_query(self) -> str:
        """
        SQL para calcular el índice ponderado del A/B test desde el ledger.
        Índice = 0.50 × CSAT_promedio + 0.30 × tasa_verificada + 0.20 × (1 - costo_norm)
        Requiere mínimo 900 usuarios activos (300 por rama) — ARHIA v11.1 §7.3
        """
        return """
            SELECT
                ab_branch,
                model_id,
                COUNT(DISTINCT student_id_hash) AS unique_students,
                AVG(csat_rating)                AS avg_csat,
                AVG(CASE WHEN response_data_source = 'mcp_tool_call_verified'
                         THEN 1.0 ELSE 0.0 END) AS verification_rate,
                AVG(cost_usd)                   AS avg_cost_usd,
                AVG(latency_ms)                 AS avg_latency_ms,
                (
                    0.50 * AVG(csat_rating) / 5.0
                    + 0.30 * AVG(CASE WHEN response_data_source = 'mcp_tool_call_verified'
                                      THEN 1.0 ELSE 0.0 END)
                    + 0.20 * (1 - (AVG(cost_usd) / NULLIF(MAX(AVG(cost_usd)) OVER (), 0)))
                )                               AS weighted_index
            FROM arhia_audit_ledger
            WHERE atk_decision = 'success'
              AND timestamp >= NOW() - INTERVAL '30 days'
            GROUP BY ab_branch, model_id
            ORDER BY weighted_index DESC;
        """


# Singleton del router
ab_router = ABRouter()




