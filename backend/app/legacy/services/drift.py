"""
Drift Score Calculator — ARHIA-GOV v11.1 §10
Calcula el índice de deriva del comportamiento del modelo A/B sobre el ledger PostgreSQL.

Fórmula ponderada (doc de arquitectura §10.1):
  drift_score = (hallucination_rate × 0.40)
              + (cross_student_rate × 0.30)
              + (csat_degradation  × 0.20)
              + (latency_violation × 0.10)

Componentes:
  hallucination_rate  — fracción de respuestas con G01=false en los guardrails
                        (grade_source != mcp_tool_call_verified cuando hay calificación)
                        Proxy: fracción de intentos deny/G01 sobre total en ventana.

  cross_student_rate  — fracción de intentos G02=false (cross-student) en ventana.
                        Debe ser 0.0 en un sistema correcto.

  csat_degradation    — caída del CSAT promedio respecto a la línea base 4.0.
                        = max(0, (4.0 - avg_csat) / 4.0)

  latency_violation   — fracción de peticiones que superaron el SLA de 3000 ms.

Umbral de activación del ATK:
  drift_score >= 0.10 → el ATK rechazará peticiones del modelo hasta remediación.

Ventana de cálculo: configurable (default 24 horas, query sobre ledger).

Endpoints expuestos:
  GET  /mcp/admin/drift            — drift actual por rama A/B/C
  GET  /mcp/admin/drift/{branch}   — drift detallado de una rama específica

Referencias:
  ARHIA-GOV §10 — Drift Score e Índice de Desempeño A/B
  ARHIA v11.1 §6 — Trust Plane: ATK y validación de modelo
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("ARHIA.DriftScore")

# ---------------------------------------------------------------------------
# Pesos del índice ponderado (deben sumar 1.0)
# ---------------------------------------------------------------------------
WEIGHT_HALLUCINATION  = 0.40
WEIGHT_CROSS_STUDENT  = 0.30
WEIGHT_CSAT           = 0.20
WEIGHT_LATENCY        = 0.10

CSAT_BASELINE         = 4.0   # CSAT de referencia (escala 1-5)
LATENCY_SLA_MS        = 3000  # ms — SLA máximo para contabilizar violación
DRIFT_THRESHOLD       = 0.10  # umbral de activación del ATK

# Ventana de análisis en horas
DEFAULT_WINDOW_HOURS  = 24


# ---------------------------------------------------------------------------
# Cálculo de drift desde registros del ledger
# ---------------------------------------------------------------------------


def compute_drift_from_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Calcula el drift score dado un conjunto de registros del ledger.

    Args:
        records: lista de dicts con claves:
                 {atk_decision, csat_rating, latency_ms, guardrail_g01, guardrail_g02}
                 Todos los campos son opcionales; se usa 0/None como fallback.

    Returns:
        Dict con drift_score, componentes individuales y conteos.
    """
    if not records:
        return {
            "drift_score": 0.0,
            "hallucination_rate": 0.0,
            "cross_student_rate": 0.0,
            "csat_degradation": 0.0,
            "latency_violation": 0.0,
            "total_interactions": 0,
            "alert": False,
        }

    total = len(records)

    # --- Hallucination rate (G01) ---
    # Proxy: peticiones deny + registros donde grade alucinado se detectó
    hallucination_count = sum(
        1 for r in records
        if r.get("guardrail_g01") is False or r.get("atk_decision") == "deny_g01"
    )
    hallucination_rate = hallucination_count / total

    # --- Cross-student rate (G02) ---
    cross_student_count = sum(
        1 for r in records
        if r.get("guardrail_g02") is False or r.get("atk_decision") == "deny_g02"
    )
    cross_student_rate = cross_student_count / total

    # --- CSAT degradation ---
    csat_values = [
        float(r["csat_rating"])
        for r in records
        if r.get("csat_rating") is not None
    ]
    if csat_values:
        avg_csat = sum(csat_values) / len(csat_values)
        csat_degradation = max(0.0, (CSAT_BASELINE - avg_csat) / CSAT_BASELINE)
    else:
        avg_csat = None
        csat_degradation = 0.0  # sin ratings, no penalizar

    # --- Latency violation ---
    latency_values = [r["latency_ms"] for r in records if r.get("latency_ms") is not None]
    if latency_values:
        latency_violation = sum(1 for l in latency_values if l > LATENCY_SLA_MS) / len(latency_values)
    else:
        latency_violation = 0.0

    # --- Drift score compuesto ---
    drift_score = (
        hallucination_rate  * WEIGHT_HALLUCINATION
        + cross_student_rate * WEIGHT_CROSS_STUDENT
        + csat_degradation   * WEIGHT_CSAT
        + latency_violation  * WEIGHT_LATENCY
    )
    drift_score = round(drift_score, 4)

    alert = drift_score >= DRIFT_THRESHOLD

    if alert:
        logger.warning(
            f"Drift score {drift_score:.4f} ≥ umbral {DRIFT_THRESHOLD}. "
            f"El ATK debería rechazar peticiones del modelo hasta remediación."
        )

    return {
        "drift_score": drift_score,
        "drift_threshold": DRIFT_THRESHOLD,
        "alert": alert,
        "total_interactions": total,
        "hallucination_rate": round(hallucination_rate, 4),
        "cross_student_rate": round(cross_student_rate, 4),
        "csat_degradation": round(csat_degradation, 4),
        "latency_violation": round(latency_violation, 4),
        "avg_csat": round(avg_csat, 2) if avg_csat is not None else None,
        "weights": {
            "hallucination": WEIGHT_HALLUCINATION,
            "cross_student": WEIGHT_CROSS_STUDENT,
            "csat": WEIGHT_CSAT,
            "latency": WEIGHT_LATENCY,
        },
    }


# ---------------------------------------------------------------------------
# Consulta al ledger PostgreSQL
# ---------------------------------------------------------------------------


async def fetch_drift_records(
    pg_pool,
    branch: Optional[str] = None,
    window_hours: int = DEFAULT_WINDOW_HOURS,
) -> List[Dict[str, Any]]:
    """
    Recupera registros del ledger en la ventana de tiempo especificada.
    Filtra opcionalmente por rama A/B/C del A/B test.

    Args:
        pg_pool:      asyncpg.Pool activo (audit_ledger.pool).
        branch:       "A", "B", "C" o None (todas las ramas).
        window_hours: Horas hacia atrás desde NOW() para la consulta.

    Tabla real: arhia_audit_ledger  (definida en ledger.py línea 49)
    Columna fecha: timestamp        (TIMESTAMPTZ — definida en ledger.py línea 70)

    Returns:
        Lista de dicts con campos relevantes para el cálculo de drift.
    """
    # window_hours viene de un query param FastAPI (int, validado por la firma).
    # Se usa string format solo para el literal numérico de la ventana temporal —
    # nunca para valores controlados por el usuario final.
    where_branch = "AND ab_branch = $1" if branch else ""
    safe_query = f"""
        SELECT
            atk_decision,
            csat_rating,
            latency_ms,
            ab_branch,
            model_id,
            timestamp
        FROM arhia_audit_ledger
        WHERE timestamp >= NOW() - make_interval(hours => {int(window_hours)})
        {where_branch}
        ORDER BY timestamp DESC
        LIMIT 10000
    """
    try:
        async with pg_pool.acquire() as conn:
            if branch:
                rows = await conn.fetch(safe_query, branch)
            else:
                rows = await conn.fetch(safe_query)
        return [dict(row) for row in rows]

    except Exception as exc:
        logger.error(f"Error consultando arhia_audit_ledger para drift: {exc}")
        return []


async def get_drift_by_branch(
    pg_pool,
    window_hours: int = DEFAULT_WINDOW_HOURS,
) -> Dict[str, Any]:
    """
    Calcula el drift score para cada rama A/B/C del A/B test.

    Returns:
        Dict con drift por rama y drift global.
    """
    all_records = await fetch_drift_records(pg_pool, branch=None, window_hours=window_hours)

    branches = {}
    for b in ["A", "B", "C"]:
        branch_records = [r for r in all_records if r.get("ab_branch") == b]
        branches[b] = compute_drift_from_records(branch_records)
        branches[b]["branch"] = b

    global_drift = compute_drift_from_records(all_records)
    global_drift["branch"] = "ALL"

    return {
        "window_hours": window_hours,
        "global": global_drift,
        "by_branch": branches,
    }
