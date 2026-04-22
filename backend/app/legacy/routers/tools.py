"""
Endpoint de ejecucion de herramientas MCP — ARHIA v11.1
  POST /mcp/tools/execute
"""
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from app.legacy.core.security import verify_atk_token_and_check_revocation
from app.legacy.services.ab_router import assign_branch, AIBOM_REGISTRY, BRANCH_TO_MODEL
from app.legacy.services.autonomy import check_autonomy
from app.legacy.services.ledger import audit_ledger
from app.legacy.services.opa_client import opa_client
from app.legacy.services.collective_memory import get_collective_memory
from app.legacy.tools.academic import AcademicTools
from app.legacy.routers._models import MCPRequest, TOOL_REGISTRY

logger = logging.getLogger("ARHIA.tools")

from slowapi import Limiter
from slowapi.util import get_remote_address
limiter = Limiter(key_func=get_remote_address)

router = APIRouter(tags=["Herramientas MCP"])


@router.post("/mcp/tools/execute")
@limiter.limit("60/minute")
async def execute_mcp_tool(
    request: Request,
    tool_name: str,
    mcp_request: MCPRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """Ejecucion gobernada de herramientas MCP — cadena JWT → OPA → Autonomy → Ledger."""
    if tool_name in TOOL_REGISTRY:
        student_id = atk_payload.get("student_id", "")
        _branch = assign_branch(student_id)
        _model_id = BRANCH_TO_MODEL.get(_branch, "kimi-k2.5-moonshot")
        _aibom = AIBOM_REGISTRY.get(_model_id, {})

        await opa_client.check_policy(
            student_id=student_id, tool_name=tool_name,
            classification=TOOL_REGISTRY[tool_name]["classification"],
            zone=atk_payload.get("zone", 2),
            capabilities=atk_payload.get("capability_allowed", []),
            model_id=_model_id,
            aibom_trusted=(_aibom.get("approval_status") == "approved"),
            aibom_hash_valid=(_aibom.get("hash_valid", True)),
            origin_jurisdiction=_aibom.get("origin_jurisdiction", "USA"),
            drift_score=_aibom.get("current_drift_score", 0.0),
        )

    if tool_name not in TOOL_REGISTRY:
        return {"status": "error", "reason": f"Herramienta '{tool_name}' no registrada."}

    meta = TOOL_REGISTRY[tool_name]

    autonomy_result = check_autonomy(
        tool_name=tool_name,
        classification=meta["classification"],
        confirmed=mcp_request.confirmed,
    )
    if not autonomy_result["execute"]:
        return {
            "status": "pending_confirmation",
            "tool_name": tool_name,
            "classification": meta["classification"],
            "autonomy_level": autonomy_result["autonomy_level"],
            "message": autonomy_result.get("message", "Confirmacion requerida."),
            "data": None,
        }

    start_time = time.time()
    result_data = None
    status = "success"
    p = mcp_request.parameters

    try:
        if tool_name == "consultar_cursos_activos":
            result_data = await AcademicTools.consultar_cursos_activos(atk_payload=atk_payload)
        elif tool_name == "consultar_notas_estudiante":
            result_data = await AcademicTools.consultar_notas_estudiante(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "verificar_entrega_tarea":
            result_data = await AcademicTools.verificar_entrega_tarea(course_id=p["course_id"], assignment_id=p["assignment_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_tareas_pendientes":
            result_data = await AcademicTools.obtener_tareas_pendientes(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_anuncios_curso":
            result_data = await AcademicTools.obtener_anuncios_curso(course_id=p["course_id"], atk_payload=atk_payload, limit=p.get("limit", 10))
        elif tool_name == "obtener_syllabus_curso":
            result_data = await AcademicTools.obtener_syllabus_curso(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_material_curso":
            result_data = await AcademicTools.obtener_material_curso(course_id=p["course_id"], atk_payload=atk_payload, parent_id=p.get("parent_id", "ROOT"))
        elif tool_name == "obtener_calendario_academico":
            result_data = await AcademicTools.obtener_calendario_academico(course_id=p["course_id"], atk_payload=atk_payload, since=p.get("since"), until=p.get("until"))
        elif tool_name == "obtener_perfil_estudiante":
            result_data = await AcademicTools.obtener_perfil_estudiante(atk_payload=atk_payload)
        elif tool_name == "obtener_estadisticas_notas":
            result_data = await AcademicTools.obtener_estadisticas_notas(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_grupos_curso":
            result_data = await AcademicTools.obtener_grupos_curso(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_foros_discusion":
            result_data = await AcademicTools.obtener_foros_discusion(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_proximas_entregas":
            result_data = await AcademicTools.obtener_proximas_entregas(atk_payload=atk_payload, days_ahead=p.get("days_ahead", 14))
        elif tool_name == "consultar_profesor_curso":
            result_data = await AcademicTools.consultar_profesor_curso(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "obtener_descripcion_curso":
            result_data = await AcademicTools.obtener_descripcion_curso(course_id=p["course_id"], atk_payload=atk_payload)
        elif tool_name == "calcular_promedio_ponderado":
            result_data = await AcademicTools.calcular_promedio_ponderado(atk_payload=atk_payload)
        elif tool_name == "consultar_creditos_acumulados":
            result_data = await AcademicTools.consultar_creditos_acumulados(atk_payload=atk_payload)
        elif tool_name == "consultar_progreso_programa":
            result_data = await AcademicTools.consultar_progreso_programa(atk_payload=atk_payload)

    except HTTPException as exc:
        status = "deny"
        result_data = {"error": exc.detail}
    except Exception as exc:
        status = "deny"
        result_data = {"error": str(exc)}

    latency_ms = int((time.time() - start_time) * 1000)
    branch = assign_branch(atk_payload.get("student_id", ""))
    model_id = BRANCH_TO_MODEL.get(branch, "kimi-k2.5-moonshot")

    await audit_ledger.record_interaction(
        student_id=atk_payload.get("student_id", "Unknown"),
        intent=tool_name, classification=meta["classification"],
        atk_decision=status, mcp_tools=[tool_name],
        return_path=meta["return_path"], latency_ms=latency_ms,
        model_id=model_id, ab_branch=branch,
    )

    if status == "success":
        try:
            await get_collective_memory().record_topic(tool_name)
        except Exception:
            pass

    return {"status": status, "data": result_data}
