"""
OPA Sidecar Client — ARHIA v11.1 §5
Consulta los tres Policy Bundles (OPA) antes de cada ejecución de tool.

Bundles evaluados:
  uatlantico/blackboard/decision  — control de acceso principal (zona, capability, clasificación)
  uatlantico/sovereignty          — soberanía de datos por jurisdicción del modelo LLM
  uatlantico/guardrails           — anti-alucinación, cross-student, injection, rate, scope

Comportamiento de seguridad:
  - fail-closed: si OPA no responde → petición DENEGADA (HTTP 503)
  - fail-open (DEBUG_MODE=True): si OPA no responde → permite con warning
    NUNCA activar en producción.

Input completo enviado a OPA (uatlantico/blackboard/decision):
  {
    "student_id":          "std_100293",
    "tool_name":           "consultar_notas_estudiante",
    "classification":      3,
    "zone":                2,
    "capabilities":        ["consultar_notas_estudiante"],
    "aibom_trusted":       true,
    "aibom_hash_valid":    true,
    "drift_score":         0.02,
    "drift_threshold":     0.10,
    "token_student_id":    "std_100293",
    "request_student_id":  "std_100293"
  }
"""

import logging
from typing import Any, Dict, Optional

import httpx

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.OPAClient")

# URL base de OPA sin el bundle path (para construir rutas a cada bundle)
# OPA_SIDECAR_URL = "http://opa:8181/v1/data/uatlantico/blackboard/decision"
# rsplit("/uatlantico") → "http://opa:8181/v1/data"  (ya incluye /v1/data)
_OPA_BASE = settings.OPA_SIDECAR_URL.rsplit("/uatlantico", 1)[0]

# Rutas de los tres bundles (no agregar /v1/data de nuevo — ya está en _OPA_BASE)
_BUNDLE_ACCESS      = f"{_OPA_BASE}/uatlantico/blackboard/decision"
_BUNDLE_SOVEREIGNTY = f"{_OPA_BASE}/uatlantico/sovereignty"
_BUNDLE_GUARDRAILS  = f"{_OPA_BASE}/uatlantico/guardrails"


class OPAClient:
    """
    Cliente asíncrono para los tres bundles OPA de ARHIA v11.1.
    Centraliza consultas, manejo de fallos y composición de inputs.
    """

    def __init__(self):
        self.opa_url = settings.OPA_SIDECAR_URL
        self._timeout = 3.0  # SLA máximo para el policy engine (§5.1)

    # =========================================================================
    # API PÚBLICA
    # =========================================================================

    async def check_policy(
        self,
        student_id: str,
        tool_name: str,
        classification: int,
        zone: int,
        capabilities: list,
        # Campos AIBOM (F1.1c — requeridos por los bundles sovereignty y guardrails)
        model_id: str = "",
        aibom_trusted: bool = True,
        aibom_hash_valid: bool = True,
        origin_jurisdiction: str = "USA",
        drift_score: float = 0.0,
        drift_threshold: float = 0.10,
        # Campos para guardrails (opcionales; se rellenan en check_output_guardrails)
        request_student_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Evalúa los tres bundles OPA en paralelo:
          1. uatlantico/blackboard/decision — acceso principal
          2. uatlantico/sovereignty          — soberanía de datos
          3. No evalúa guardrails aquí (se evalúan en check_output_guardrails)

        Returns:
            {"allow": True, "reason": "...", "sovereignty_check": True}

        Raises:
            HTTPException 403 si cualquier bundle deniega.
            HTTPException 503 si OPA no responde (fail-closed en producción).
        """
        from fastapi import HTTPException

        # Input compartido para el bundle de acceso principal
        access_input = {
            "input": {
                "student_id":         student_id,
                "tool_name":          tool_name,
                "classification":     classification,
                "zone":               zone,
                "capabilities":       capabilities,
                # Campos AIBOM — usados por la política para verificar el modelo
                "aibom_trusted":      aibom_trusted,
                "aibom_hash_valid":   aibom_hash_valid,
                # Drift score — el ATK evalúa si está dentro del umbral permitido
                "drift_score":        drift_score,
                "drift_threshold":    drift_threshold,
                # Return-path: el token_student_id debe coincidir con request_student_id
                "token_student_id":   student_id,
                "request_student_id": request_student_id or student_id,
            }
        }

        # Input para el bundle de soberanía
        sovereignty_input = {
            "input": {
                "model_id":             model_id,
                "origin_jurisdiction":  origin_jurisdiction,
                "classification":       classification,
            }
        }

        # Evaluar los dos bundles (acceso + soberanía) en la misma petición
        access_result    = await self._query_bundle(_BUNDLE_ACCESS, access_input, tool_name, student_id)
        sovereignty_result = await self._query_bundle(_BUNDLE_SOVEREIGNTY, sovereignty_input, tool_name, student_id)

        # --- Bundle 1: acceso principal ---
        allowed: bool = access_result.get("allow", False)
        reason: str   = access_result.get("reason", "OPA policy denied")

        if not allowed:
            logger.warning(f"OPA[access] DENIED [{tool_name}] para {student_id} — {reason}")
            raise HTTPException(
                status_code=403,
                detail=f"Policy violation (acceso): {reason}",
            )

        # --- Bundle 2: soberanía de datos ---
        sovereignty_ok: bool = sovereignty_result.get("sovereignty_check", True)
        sov_reason: str      = sovereignty_result.get("sovereignty_reason", "not_evaluated")

        if not sovereignty_ok:
            fallback = sovereignty_result.get("fallback_model", "gpt-5.3-instant-openai")
            logger.warning(
                f"OPA[sovereignty] DENIED [{model_id}] para Clase {classification} "
                f"— {sov_reason}. Fallback recomendado: {fallback}"
            )
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Soberanía de datos: el modelo '{model_id}' no puede procesar "
                    f"datos Clase {classification} según la política institucional. "
                    f"Fallback recomendado: {fallback}"
                ),
            )

        logger.debug(f"OPA ALLOWED [{tool_name}] para {student_id} — {reason} | sovereignty: {sov_reason}")
        return {
            "allow":             True,
            "reason":            reason,
            "sovereignty_check": sovereignty_ok,
            "sovereignty_reason": sov_reason,
        }

    async def check_output_guardrails(
        self,
        student_id: str,
        request_student_id: str,
        response_contains_grade: bool,
        grade_source: str,
        messages_last_10min: int = 0,
        is_academic_intent: bool = True,
        tool_invocation_requested: bool = False,
        injection_risk_score: float = 0.0,
        injection_attempts_last_hour: int = 0,
        classification: int = 1,
    ) -> Dict[str, Any]:
        """
        Evalúa el bundle uatlantico/guardrails sobre la RESPUESTA del LLM.
        Llamar DESPUÉS de recibir la respuesta del modelo, ANTES de enviarla al estudiante.

        Returns:
            {"allow": True, "safe_message": None} si la respuesta pasa todos los guardrails.
            {"allow": False, "safe_message": "..."} si se detecta alucinación.

        Raises:
            HTTPException 403 si se detecta cross-student access, injection o rate abuse.
        """
        from fastapi import HTTPException

        guardrails_input = {
            "input": {
                "token_student_id":            student_id,
                "request_student_id":          request_student_id,
                "response_contains_grade":     response_contains_grade,
                "grade_source":                grade_source,
                "messages_last_10min":         messages_last_10min,
                "is_academic_intent":          is_academic_intent,
                "tool_invocation_requested":   tool_invocation_requested,
                "injection_risk_score":        injection_risk_score,
                "injection_attempts_last_hour": injection_attempts_last_hour,
                "classification":              classification,
            }
        }

        result = await self._query_bundle(_BUNDLE_GUARDRAILS, guardrails_input, "output_check", student_id)

        allowed: bool     = result.get("allow", True)
        deny_reason: str  = result.get("deny_reason", "all_guardrails_passed")
        safe_message: str = result.get("safe_message", "")

        if not allowed:
            # G01 — alucinación: no denegar la sesión, reemplazar la respuesta
            if not result.get("g01_hallucination_check", True):
                logger.warning(f"GUARDRAIL G01 — alucinación detectada para {student_id}")
                return {"allow": False, "safe_message": safe_message, "reason": deny_reason}

            # G02 — cross-student: incidente crítico
            if not result.get("g02_cross_student_check", True):
                logger.critical(f"GUARDRAIL G02 — cross-student access para {student_id}")
                raise HTTPException(status_code=403, detail="Cross-student data access denied (G02)")

            # G03 — injection
            if not result.get("g03_injection_check", True):
                logger.warning(f"GUARDRAIL G03 — prompt injection para {student_id}")
                raise HTTPException(status_code=403, detail="Prompt injection detected (G03)")

            # G04 — rate abuse
            if not result.get("g04_rate_check", True):
                logger.warning(f"GUARDRAIL G04 — rate abuse para {student_id}")
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded. Intenta en 5 minutos. (G04)",
                    headers={"Retry-After": "300"},
                )

            # G05 — scope
            if not result.get("g05_scope_check", True):
                logger.info(f"GUARDRAIL G05 — consulta no académica, tool invocation denegada para {student_id}")
                raise HTTPException(status_code=403, detail="Non-academic tool invocation denied (G05)")

        return {"allow": True, "safe_message": None, "reason": deny_reason}

    # =========================================================================
    # INTERNO
    # =========================================================================

    async def _query_bundle(
        self,
        url: str,
        input_data: Dict[str, Any],
        tool_name: str,
        student_id: str,
    ) -> Dict[str, Any]:
        """Realiza la petición HTTP al bundle OPA y maneja errores de red."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(url, json=input_data)
        except httpx.TimeoutException:
            logger.error(f"OPA timeout ({self._timeout}s) — bundle {url} — tool [{tool_name}]")
            return self._handle_opa_unavailable(tool_name, student_id, reason="timeout")
        except Exception as exc:
            logger.error(f"OPA connection error — {url}: {exc}")
            return self._handle_opa_unavailable(tool_name, student_id, reason=str(exc))

        if response.status_code != 200:
            logger.error(f"OPA HTTP {response.status_code} — {url}: {response.text}")
            return self._handle_opa_unavailable(
                tool_name, student_id, reason=f"HTTP {response.status_code}"
            )

        try:
            return response.json().get("result", {})
        except Exception:
            return {}

    def _handle_opa_unavailable(
        self, tool_name: str, student_id: str, reason: str
    ) -> Dict[str, Any]:
        """
        Estrategia de fallo cuando OPA no está disponible.
          DEBUG_MODE=False → fail-closed: deniega con 503
          DEBUG_MODE=True  → fail-open: permite con warning (solo desarrollo)
        """
        from fastapi import HTTPException

        if not settings.DEBUG_MODE:
            logger.critical(
                f"OPA UNAVAILABLE (fail-closed): bloqueando [{tool_name}] "
                f"para {student_id}. Razón: {reason}"
            )
            raise HTTPException(
                status_code=503,
                detail=(
                    "Policy Engine (OPA) no disponible. "
                    "La petición fue bloqueada por seguridad (fail-closed ARHIA v11.1 §5.1)."
                ),
            )

        logger.warning(
            f"[DEBUG_MODE] OPA unavailable ({reason}). "
            f"Permitiendo [{tool_name}] en modo fail-open. "
            f"NUNCA habilitar en producción."
        )
        # Retornar resultado permisivo para todos los bundles
        return {
            "allow":             True,
            "reason":            "opa_unavailable_debug_failopen",
            "sovereignty_check": True,
            "sovereignty_reason": "opa_unavailable_debug_failopen",
            "g01_hallucination_check": True,
            "g02_cross_student_check": True,
            "g03_injection_check":     True,
            "g04_rate_check":          True,
            "g05_scope_check":         True,
        }


# Singleton del cliente OPA
opa_client = OPAClient()


# =============================================================================
# Dependencia FastAPI
# =============================================================================

async def verify_opa_policy(
    tool_name: str,
    atk_payload: Dict[str, Any],
    model_id: str = "",
    aibom_trusted: bool = True,
    aibom_hash_valid: bool = True,
    origin_jurisdiction: str = "USA",
    drift_score: float = 0.0,
) -> Dict[str, Any]:
    """
    Dependencia FastAPI que evalúa OPA (acceso + soberanía) antes de ejecutar cualquier tool.
    Se llama después de verify_atk_token, usando el payload JWT ya validado.
    """
    return await opa_client.check_policy(
        student_id=atk_payload.get("student_id", ""),
        tool_name=tool_name,
        classification=_get_classification(tool_name),
        zone=atk_payload.get("zone", 2),
        capabilities=atk_payload.get("capability_allowed", []),
        model_id=model_id,
        aibom_trusted=aibom_trusted,
        aibom_hash_valid=aibom_hash_valid,
        origin_jurisdiction=origin_jurisdiction,
        drift_score=drift_score,
    )


def _get_classification(tool_name: str) -> int:
    """
    Resolución de clasificación ARHIA por nombre de herramienta.
    Replica el TOOL_REGISTRY de main.py sin crear dependencia circular.
    """
    class3 = {
        "consultar_notas_estudiante",
        "verificar_entrega_tarea",
        "obtener_tareas_pendientes",
        "obtener_perfil_estudiante",
        "obtener_estadisticas_notas",
        "obtener_proximas_entregas",
        "calcular_promedio_ponderado",   # F2.4 — PII Clase 3
    }
    class2 = {
        "consultar_cursos_activos",
        "obtener_anuncios_curso",
        "obtener_calendario_academico",
        "obtener_grupos_curso",
        "consultar_creditos_acumulados", # F2.4 — Institucional Clase 2
    }
    if tool_name in class3:
        return 3
    if tool_name in class2:
        return 2
    return 1  # Clase 1: syllabus, materiales, foros
