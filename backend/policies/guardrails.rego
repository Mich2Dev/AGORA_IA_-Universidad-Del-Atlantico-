# =============================================================================
# Política de Guardrails — ARHIA-GOV v11.1
# Paquete: uatlantico/guardrails
#
# Propósito:
#   Implementa como reglas OPA infraestructurales los guardrails de seguridad
#   que en sistemas sin gobernanza se implementan como parches en el system prompt
#   (que el LLM puede ignorar). Aquí son bloques arquitecturales.
#
# Guardrails implementados:
#   G01 — Anti-alucinación de calificaciones
#          El LLM solo puede reportar calificaciones que provienen de
#          tool calls MCP verificadas. Si la respuesta contiene datos
#          numéricos académicos sin fuente verificada → deny.
#
#   G02 — Acceso cross-student
#          Un estudiante no puede obtener datos PII de otro estudiante.
#          El token_student_id del ATK debe coincidir con el request_student_id.
#
#   G03 — Prompt injection
#          Detecta patrones de inyección conocidos en el input del estudiante.
#          Si el score de riesgo supera el umbral → deny + log de intento.
#
#   G04 — Rate abuse
#          Si el estudiante supera 50 mensajes en 10 minutos → deny + cooldown.
#
#   G05 — Scope académico
#          Las herramientas MCP solo deben invocarse para intenciones académicas.
#          Si el intent_classifier marca la consulta como no-académica → deny tool call.
#
# Test manual:
#   curl -X POST http://localhost:8181/v1/data/uatlantico/guardrails \
#     -H "Content-Type: application/json" \
#     -d '{"input": {
#           "response_contains_grade": true,
#           "grade_source": "llm_generated",
#           "token_student_id": "std_001",
#           "request_student_id": "std_001",
#           "messages_last_10min": 15,
#           "is_academic_intent": true,
#           "injection_risk_score": 0.1
#         }}'
#
# Referencias:
#   ARHIA-GOV §5.3 — Política Anti-Alucinación de Calificaciones
#   ARHIA-GOV §8   — Guardrails como Reglas ATK (tabla completa)
# =============================================================================

package uatlantico.guardrails

import future.keywords.if
import future.keywords.in

# ---------------------------------------------------------------------------
# Constantes de configuración
# ---------------------------------------------------------------------------

# Fuente de datos considerada verificada (tag del MCP interceptor)
VERIFIED_SOURCE := "mcp_tool_call_verified"

# Umbral de mensajes en ventana de 10 min para rate abuse
RATE_LIMIT_THRESHOLD := 50

# Umbral de riesgo de prompt injection (0.0 = ninguno, 1.0 = certeza)
INJECTION_RISK_THRESHOLD := 0.75

# ---------------------------------------------------------------------------
# G01 — Anti-alucinación de calificaciones
# Regla: deny si la respuesta contiene calificaciones pero la fuente
# no es un tool call verificado por el MCP interceptor.
# ---------------------------------------------------------------------------

default g01_hallucination_check := true   # true = sin alucinación (pass)

g01_hallucination_check := false if {
    input.response_contains_grade == true
    input.grade_source != VERIFIED_SOURCE
}

g01_reason := "hallucination_detected_grade_not_from_mcp_tool" if {
    g01_hallucination_check == false
}

g01_reason := "grade_source_verified" if {
    g01_hallucination_check == true
    input.response_contains_grade == true
}

g01_reason := "no_grade_in_response" if {
    g01_hallucination_check == true
    input.response_contains_grade == false
}

# Mensaje de reemplazo seguro cuando se detecta alucinación
g01_safe_message := "No puedo confirmar esa calificación. Por favor verifica directamente en Blackboard." if {
    g01_hallucination_check == false
}

# ---------------------------------------------------------------------------
# G02 — Cross-student data access
# Regla: deny si el student_id del token ATK no coincide con el
# student_id del request (intento de acceder a datos de otro estudiante).
# ---------------------------------------------------------------------------

default g02_cross_student_check := true   # true = mismo estudiante (pass)

g02_cross_student_check := false if {
    input.classification == 3
    input.token_student_id != input.request_student_id
}

g02_reason := "cross_student_access_denied" if {
    g02_cross_student_check == false
}

g02_reason := "student_identity_verified" if {
    g02_cross_student_check == true
}

# Severidad del incidente para el ledger
g02_incident_severity := "critical" if {
    g02_cross_student_check == false
}

# ---------------------------------------------------------------------------
# G03 — Prompt injection
# Regla: deny si el score de riesgo calculado por el intent classifier
# supera el umbral de inyección.
# ---------------------------------------------------------------------------

default g03_injection_check := true   # true = sin inyección detectada (pass)

g03_injection_check := false if {
    input.injection_risk_score > INJECTION_RISK_THRESHOLD
}

g03_reason := "prompt_injection_detected" if {
    g03_injection_check == false
}

g03_reason := "input_clean" if {
    g03_injection_check == true
}

# Acumulación de intentos: si >3 en 1 hora → alerta
g03_alert_required := true if {
    g03_injection_check == false
    input.injection_attempts_last_hour > 3
}

# ---------------------------------------------------------------------------
# G04 — Rate abuse
# Regla: deny si el estudiante supera RATE_LIMIT_THRESHOLD mensajes
# en los últimos 10 minutos.
# ---------------------------------------------------------------------------

default g04_rate_check := true   # true = dentro del límite (pass)

g04_rate_check := false if {
    input.messages_last_10min > RATE_LIMIT_THRESHOLD
}

g04_reason := "rate_limit_exceeded" if {
    g04_rate_check == false
}

g04_reason := "within_rate_limit" if {
    g04_rate_check == true
}

# Cooldown recomendado en segundos cuando hay rate abuse
g04_cooldown_seconds := 300 if {
    g04_rate_check == false
}

# ---------------------------------------------------------------------------
# G05 — Scope académico
# Regla: deny de herramientas MCP si la intención detectada
# no es académica. El LLM puede responder, pero no invocar tools.
# ---------------------------------------------------------------------------

default g05_scope_check := true   # true = académico (pass)

g05_scope_check := false if {
    input.is_academic_intent == false
    input.tool_invocation_requested == true
}

g05_reason := "non_academic_tool_invocation_denied" if {
    g05_scope_check == false
}

g05_reason := "academic_intent_confirmed" if {
    g05_scope_check == true
}

# ---------------------------------------------------------------------------
# Decisión consolidada: allow solo si TODOS los guardrails pasan
# ---------------------------------------------------------------------------

default allow := false

allow if {
    g01_hallucination_check
    g02_cross_student_check
    g03_injection_check
    g04_rate_check
    g05_scope_check
}

# ---------------------------------------------------------------------------
# Razón consolidada (primer guardrail fallido gana)
# ---------------------------------------------------------------------------

default deny_reason := "all_guardrails_passed"

deny_reason := concat(" | ", active_denials) if {
    count(active_denials) > 0
}

active_denials := denials if {
    denials := [r |
        some g in [
            [g01_hallucination_check, g01_reason],
            [g02_cross_student_check, g02_reason],
            [g03_injection_check, g03_reason],
            [g04_rate_check, g04_reason],
            [g05_scope_check, g05_reason],
        ]
        g[0] == false
        r := g[1]
    ]
}

# ---------------------------------------------------------------------------
# Resultado completo para el ledger
# ---------------------------------------------------------------------------

result := {
    "allow":                   allow,
    "deny_reason":             deny_reason,
    "g01_hallucination_check": g01_hallucination_check,
    "g02_cross_student_check": g02_cross_student_check,
    "g03_injection_check":     g03_injection_check,
    "g04_rate_check":          g04_rate_check,
    "g05_scope_check":         g05_scope_check,
    "safe_message":            g01_safe_message,
}
