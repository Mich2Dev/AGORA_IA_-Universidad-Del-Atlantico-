"""
Autonomy Scale — ARHIA-GOV v11.1 §9
Controla el nivel de autonomía del agente para ejecución de herramientas MCP.

Niveles definidos:
  A0 — Sugerencia solamente.
       El agente NUNCA ejecuta herramientas de forma autónoma.
       Toda ejecución requiere confirmación explícita del estudiante.
       Uso: pilotos iniciales, contextos de alto riesgo institucional.

  A1 — Confirmar antes de Clase 3 (PII). [Nivel por defecto en producción]
       Herramientas Clase 1 y Clase 2 se ejecutan automáticamente.
       Herramientas Clase 3 (datos PII del estudiante) requieren
       confirmación explícita antes de ejecutarse.

  A2 — Ejecución automática de todas las herramientas.
       Solo autorizado para integraciones sistema-a-sistema sin
       interacción directa con el estudiante.
       NUNCA usar si hay un estudiante al otro lado del canal.

Referencias:
  ARHIA-GOV §9 — Escala de Autonomía Formal
  ARHIA v11.1 §3 — Clasificación de Datos Académicos
"""

from __future__ import annotations

import logging
from typing import Dict, Any

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.Autonomy")

# ---------------------------------------------------------------------------
# Constantes de nivel
# ---------------------------------------------------------------------------

AUTONOMY_A0 = "A0"  # Sugerencia solamente — confirmación siempre requerida
AUTONOMY_A1 = "A1"  # Clase 3 requiere confirmación — default producción
AUTONOMY_A2 = "A2"  # Ejecución automática — solo integraciones S2S

VALID_LEVELS = {AUTONOMY_A0, AUTONOMY_A1, AUTONOMY_A2}

# Mensaje estándar para el estudiante cuando se requiere confirmación
_CONFIRM_MSG_TEMPLATE = (
    "La herramienta '{tool_name}' accede a datos {data_label} (Clase {cls}). "
    "Confirma la ejecución enviando la misma solicitud con el campo "
    "\"confirmed\": true para continuar."
)

_CLASS_LABEL = {1: "públicos institucionales", 2: "institucionales", 3: "PII del estudiante"}


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def check_autonomy(
    tool_name: str,
    classification: int,
    confirmed: bool = False,
) -> Dict[str, Any]:
    """
    Evalúa si la herramienta puede ejecutarse según el nivel de autonomía
    configurado en el servidor.

    Args:
        tool_name:       Nombre de la herramienta MCP a ejecutar.
        classification:  Clasificación ARHIA de la herramienta (1, 2 o 3).
        confirmed:       True si el estudiante ha enviado confirmación explícita.

    Returns:
        {"execute": True}  — la herramienta puede ejecutarse.
        {"execute": False, "reason": "pending_confirmation", "message": "..."}
                           — se requiere confirmación antes de ejecutar.
        {"execute": False, "reason": "invalid_autonomy_level", "message": "..."}
                           — nivel de autonomía inválido en config.

    La función nunca levanta excepciones — el caller decide qué respuesta HTTP devolver.
    """
    level = (settings.AUTONOMY_LEVEL or AUTONOMY_A1).upper().strip()

    if level not in VALID_LEVELS:
        logger.error(
            f"Nivel de autonomía inválido en config: '{level}'. "
            f"Valores permitidos: {VALID_LEVELS}. Defaulting a A1."
        )
        level = AUTONOMY_A1

    # A2 — ejecución automática incondicionalmente
    if level == AUTONOMY_A2:
        logger.debug(
            f"[A2] Ejecutando '{tool_name}' (Clase {classification}) sin confirmación."
        )
        return {"execute": True, "autonomy_level": level, "confirmed_required": False}

    # A1 — solo Clase 3 requiere confirmación
    if level == AUTONOMY_A1:
        if classification < 3:
            logger.debug(
                f"[A1] Ejecutando '{tool_name}' (Clase {classification}) automáticamente."
            )
            return {"execute": True, "autonomy_level": level, "confirmed_required": False}

        # Clase 3 en A1: requiere confirmación
        if confirmed:
            logger.info(
                f"[A1] '{tool_name}' Clase 3 — confirmación recibida. Ejecutando."
            )
            return {"execute": True, "autonomy_level": level, "confirmed_required": True}

        return _pending_confirmation(tool_name, classification, level)

    # A0 — siempre requiere confirmación
    if level == AUTONOMY_A0:
        if confirmed:
            logger.info(
                f"[A0] '{tool_name}' — confirmación recibida. Ejecutando."
            )
            return {"execute": True, "autonomy_level": level, "confirmed_required": True}

        return _pending_confirmation(tool_name, classification, level)

    # Fallback (no debería llegar aquí)
    return _pending_confirmation(tool_name, classification, level)


# ---------------------------------------------------------------------------
# Interno
# ---------------------------------------------------------------------------


def _pending_confirmation(tool_name: str, classification: int, level: str) -> Dict[str, Any]:
    label = _CLASS_LABEL.get(classification, "desconocidos")
    msg = _CONFIRM_MSG_TEMPLATE.format(
        tool_name=tool_name,
        data_label=label,
        cls=classification,
    )
    logger.info(
        f"[{level}] '{tool_name}' Clase {classification} — pendiente confirmación del estudiante."
    )
    return {
        "execute": False,
        "reason": "pending_confirmation",
        "autonomy_level": level,
        "confirmed_required": True,
        "message": msg,
    }
