# =============================================================================
# Política de Soberanía de Datos — ARHIA-GOV v11.1 Annex K
# Paquete: uatlantico/sovereignty
#
# Propósito:
#   Controla si modelos LLM de jurisdicción China (Kimi K2.5, MiniMax M2.5)
#   pueden procesar datos PII de Clase 3 (calificaciones, entregas, perfil).
#
#   La política es CONFIGURABLE por el administrador institucional desde el
#   Workbench. Cuando require_western_jurisdiction = true, solo modelos con
#   origin_jurisdiction "USA" o "EU" pueden procesar Clase 3.
#
# Configuración:
#   data.config.require_western_jurisdiction  (bool, default: false)
#     → Se inyecta como bundle de datos en OPA o via API PUT /v1/data/config
#
# Test manual:
#   # Verificar con jurisdicción restringida
#   curl -X POST http://localhost:8181/v1/data/uatlantico/sovereignty \
#     -H "Content-Type: application/json" \
#     -d '{"input": {
#           "model_id": "kimi-k2.5-moonshot",
#           "origin_jurisdiction": "China",
#           "classification": 3
#         },
#         "data": {"config": {"require_western_jurisdiction": true}}
#        }'
#
# Referencias:
#   ARHIA-GOV §5.2 — Política de Soberanía de Datos (Configurable)
#   ARHIA-GOV §8   — Guardrail: soberanía de datos como regla OPA infraestructural
# =============================================================================

package uatlantico.sovereignty

import future.keywords.if
import future.keywords.in

# ---------------------------------------------------------------------------
# Jurisdicciones consideradas "occidentales" para datos Clase 3
# ---------------------------------------------------------------------------

western_jurisdictions := {"USA", "EU", "Canada", "UK"}

# ---------------------------------------------------------------------------
# Clasificaciones de datos que aplican restricción de soberanía
# ---------------------------------------------------------------------------

restricted_classifications := {3}

# ---------------------------------------------------------------------------
# Regla principal: sovereignty_check
# true  → el modelo puede procesar los datos (sin restricción o cumple política)
# false → el modelo NO puede procesar datos de esta clasificación
# ---------------------------------------------------------------------------

default sovereignty_check := true

# Denegar si: política activa + clasificación restringida + jurisdicción no occidental
sovereignty_check := false if {
    data.config.require_western_jurisdiction == true
    input.classification in restricted_classifications
    not _is_western_jurisdiction(input.origin_jurisdiction)
}

# ---------------------------------------------------------------------------
# Helper: detecta si la jurisdicción es occidental
# También acepta variantes como "China (infraestructura via USA: Fireworks/OpenRouter)"
# porque en ese caso el proveedor de infra es occidental.
# ---------------------------------------------------------------------------

_is_western_jurisdiction(jurisdiction) if {
    some wj in western_jurisdictions
    contains(lower(jurisdiction), lower(wj))
}

# ---------------------------------------------------------------------------
# Razón legible para el log del ledger
# ---------------------------------------------------------------------------

default sovereignty_reason := "sovereignty_check_not_evaluated"

sovereignty_reason := "allowed_policy_inactive" if {
    data.config.require_western_jurisdiction == false
}

sovereignty_reason := "allowed_western_jurisdiction" if {
    data.config.require_western_jurisdiction == true
    _is_western_jurisdiction(input.origin_jurisdiction)
}

sovereignty_reason := "allowed_non_pii_data" if {
    data.config.require_western_jurisdiction == true
    not input.classification in restricted_classifications
}

sovereignty_reason := "denied_non_western_jurisdiction_clase3" if {
    sovereignty_check == false
}

# ---------------------------------------------------------------------------
# Modelo de fallback recomendado cuando se deniega por soberanía
# El router A/B debe usar este fallback en vez del modelo primario.
# ---------------------------------------------------------------------------

fallback_model := "gpt-5.3-instant-openai" if {
    sovereignty_check == false
}

# ---------------------------------------------------------------------------
# Resultado completo
# ---------------------------------------------------------------------------

result := {
    "sovereignty_check":  sovereignty_check,
    "sovereignty_reason": sovereignty_reason,
    "model_id":           input.model_id,
    "classification":     input.classification,
    "jurisdiction":       input.origin_jurisdiction,
    "fallback_model":     fallback_model,
} if {
    sovereignty_check == false
}

result := {
    "sovereignty_check":  sovereignty_check,
    "sovereignty_reason": sovereignty_reason,
    "model_id":           input.model_id,
    "classification":     input.classification,
    "jurisdiction":       input.origin_jurisdiction,
} if {
    sovereignty_check == true
}
