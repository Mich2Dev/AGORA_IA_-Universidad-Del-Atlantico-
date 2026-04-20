# ============================================================================
# Política OPA — ARHIA-GOV Blackboard MCP
# Paquete: uatlantico/blackboard/decision
# Referencia: ARHIA v11.1 §5 — Policy Engine (OPA Sidecar)
#             Doc Arquitectura §5 — Políticas OPA/Rego
#
# Regla allow según doc de arquitectura §5:
#   decision = "allow" if {
#     input.aibom_trusted == true
#     input.aibom_hash_valid == true
#     input.zone_allowed == true
#     input.drift_score <= input.drift_threshold
#   }
#
# Despliegue:
#   docker run -p 8181:8181 \
#     -v $(pwd)/policies:/policies \
#     openpolicyagent/opa run --server /policies/blackboard.rego
#
# Test manual:
#   curl -X POST http://localhost:8181/v1/data/uatlantico/blackboard/decision \
#     -H "Content-Type: application/json" \
#     -d '{"input": {"student_id":"std_100","tool_name":"consultar_notas_estudiante",
#                    "classification":3,"zone":2,"capabilities":["consultar_notas_estudiante"],
#                    "aibom_trusted":true,"aibom_hash_valid":true,
#                    "drift_score":0.04,"drift_threshold":0.10,
#                    "token_student_id":"std_100","request_student_id":"std_100"}}'
# ============================================================================

package uatlantico.blackboard.decision

import future.keywords.in
import future.keywords.if

# ---------------------------------------------------------------------------
# Clasificación de herramientas por nivel de datos (ARHIA v11.1 §3)
# Sincronizado con TOOL_REGISTRY en main.py — actualizado F2.4
# ---------------------------------------------------------------------------

tools_clase1 := {
    "obtener_syllabus_curso",
    "obtener_material_curso",
    "obtener_foros_discusion",
    "consultar_profesor_curso",      # F2.4 — público institucional
    "obtener_descripcion_curso",     # F2.4 — público institucional
}

tools_clase2 := {
    "consultar_cursos_activos",
    "obtener_anuncios_curso",
    "obtener_calendario_academico",
    "obtener_grupos_curso",
    "consultar_creditos_acumulados", # F2.4 — dato de matrícula, no PII
}

tools_clase3 := {
    "consultar_notas_estudiante",
    "verificar_entrega_tarea",
    "obtener_tareas_pendientes",     # ADR-005: Clase 3 (override doc arquitectura §6)
    "obtener_perfil_estudiante",
    "obtener_estadisticas_notas",
    "obtener_proximas_entregas",
    "calcular_promedio_ponderado",   # F2.4 — accede gradebook completo, PII Clase 3
}

# Universo completo de herramientas autorizadas
all_tools := tools_clase1 | tools_clase2 | tools_clase3

# ---------------------------------------------------------------------------
# Umbral de drift por defecto (configurable vía data.config)
# Debe coincidir con DRIFT_THRESHOLD en drift.py
# ---------------------------------------------------------------------------

default_drift_threshold := 0.10

effective_drift_threshold := data.config.drift_threshold if {
    data.config.drift_threshold
} else := default_drift_threshold

# ---------------------------------------------------------------------------
# Regla principal: allow
# Implementa la lógica del doc de arquitectura §5:
#   aibom_trusted + aibom_hash_valid + zone + drift_score + capability + tool
# Una petición se permite SOLO si cumple TODAS las condiciones.
# ---------------------------------------------------------------------------

default allow := false

allow if {
    tool_is_registered
    student_has_capability
    zone_is_valid
    not restricted_by_data_classification
    # ── Validaciones AIBOM (doc arquitectura §5 — campos obligatorios) ──────
    aibom_is_trusted
    aibom_hash_is_valid
    drift_is_within_threshold
}

# ---------------------------------------------------------------------------
# Reglas auxiliares — acceso y capability
# ---------------------------------------------------------------------------

# La herramienta debe estar en el registro oficial
tool_is_registered if {
    input.tool_name in all_tools
}

# El estudiante debe tener el capability declarado en su token ATK
student_has_capability if {
    input.tool_name in input.capabilities
}

# Solo se permite ejecución desde Zona 2 (MCP server zone — ARHIA v11.1 §4)
zone_is_valid if {
    input.zone == 2
}

# Herramientas Clase 3 (PII) requieren student_id presente y no vacío
restricted_by_data_classification if {
    input.classification == 3
    not student_id_present
}

student_id_present if {
    input.student_id != ""
    input.student_id != null
}

# ---------------------------------------------------------------------------
# Reglas AIBOM — doc arquitectura §4 y §5
# El ATK evalúa contra el AIBOM del modelo específico:
#   aibom_trusted:    modelo LLM registrado y aprobado en el Trust Plane
#   aibom_hash_valid: hash SHA-256 del modelo verificado (integridad)
#   drift_score:      comportamiento observable dentro del umbral aceptable
# ---------------------------------------------------------------------------

# El modelo LLM debe estar registrado y aprobado en el AIBOM
# (approval_status == "approved" en AIBOM_REGISTRY de ab_router.py)
aibom_is_trusted if {
    input.aibom_trusted == true
}

# El hash SHA-256 del modelo debe ser válido
# Previene que un modelo modificado o no verificado procese datos de estudiantes
aibom_hash_is_valid if {
    input.aibom_hash_valid == true
}

# El drift score del modelo debe estar por debajo del umbral configurable
# Drift >= umbral indica degradación de comportamiento (alucinaciones, cross-student, etc.)
# Doc arquitectura §5: "input.drift_score <= input.drift_threshold"
drift_is_within_threshold if {
    input.drift_threshold
    input.drift_score <= input.drift_threshold
}

drift_is_within_threshold if {
    not input.drift_threshold
    input.drift_score <= effective_drift_threshold
}

# ---------------------------------------------------------------------------
# Regla: deny con razón legible para el ledger de auditoría
# ---------------------------------------------------------------------------

default reason := "policy_denied_no_specific_rule"

reason := "tool_not_registered" if {
    not tool_is_registered
}

reason := "missing_capability_in_atk_token" if {
    tool_is_registered
    not student_has_capability
}

reason := "invalid_execution_zone" if {
    tool_is_registered
    student_has_capability
    not zone_is_valid
}

reason := "pii_access_denied_no_student_id" if {
    tool_is_registered
    student_has_capability
    zone_is_valid
    restricted_by_data_classification
}

# Razones AIBOM — aparecen en el ledger para diagnóstico rápido en auditoría
reason := "aibom_not_trusted" if {
    tool_is_registered
    student_has_capability
    zone_is_valid
    not restricted_by_data_classification
    not aibom_is_trusted
}

reason := "aibom_hash_invalid" if {
    tool_is_registered
    student_has_capability
    zone_is_valid
    not restricted_by_data_classification
    aibom_is_trusted
    not aibom_hash_is_valid
}

reason := "drift_score_exceeded" if {
    tool_is_registered
    student_has_capability
    zone_is_valid
    not restricted_by_data_classification
    aibom_is_trusted
    aibom_hash_is_valid
    not drift_is_within_threshold
}

reason := "policy_allowed" if {
    allow
}

# ---------------------------------------------------------------------------
# Objeto de respuesta completo para el ledger y el opa_client.py
# ---------------------------------------------------------------------------

result := {
    "allow":            allow,
    "reason":           reason,
    "tool":             input.tool_name,
    "zone":             input.zone,
    "aibom_trusted":    input.aibom_trusted,
    "aibom_hash_valid": input.aibom_hash_valid,
    "drift_score":      input.drift_score,
    "drift_threshold":  effective_drift_threshold,
    "drift_alert":      input.drift_score > effective_drift_threshold,
}
