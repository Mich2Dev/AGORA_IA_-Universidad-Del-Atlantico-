"""
Endpoints LLM — ARHIA v11.1
  POST /mcp/llm/query   — Router A/B gobernado
  POST /mcp/llm/csat    — Registro CSAT
  GET  /mcp/ab/status   — Estado del A/B test
  GET  /mcp/context/summary
"""
import logging
import re
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from app.legacy.config import settings
from app.legacy.core.security import verify_atk_token_and_check_revocation
from app.legacy.services.ab_router import ab_router, assign_branch, AIBOM_REGISTRY, BRANCH_TO_MODEL
from app.legacy.services.ledger import audit_ledger
from app.legacy.services.rate_limiter import get_rate_limiter
from app.legacy.services.conversation_history import get_history_service, ConversationHistoryService
from app.legacy.services.collective_memory import get_collective_memory
from app.legacy.services.opa_client import opa_client
from app.legacy.services.cache import get_cache
from app.legacy.routers._models import LLMQueryRequest, CSATRequest, TOOL_REGISTRY

logger = logging.getLogger("ARHIA.llm")

# Limiter compartido — el app.state.limiter se configura en main.py
# Aqui solo se define para los decoradores de rate limiting
from slowapi import Limiter
from slowapi.util import get_remote_address
limiter = Limiter(key_func=get_remote_address)

router = APIRouter(tags=["Router A/B LLM"])


@router.post("/mcp/llm/query")
@limiter.limit("30/minute")
async def query_llm_ab(
    request: Request,
    llm_request: LLMQueryRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """Consulta al LLM asignado via router A/B gobernado."""
    student_id = atk_payload.get("student_id", "unknown")
    start_time = time.time()

    rate_result = await get_rate_limiter().record_and_check(student_id)
    if not rate_result["allowed"]:
        retry_after = rate_result.get("retry_after", 300)
        raise HTTPException(
            status_code=429,
            detail=f"Limite de mensajes excedido (G04). Intenta en {retry_after // 60} minutos.",
            headers={"Retry-After": str(retry_after)},
        )

    history_svc = get_history_service()
    session_id = llm_request.session_id or ConversationHistoryService.new_session_id(student_id)

    result = {}
    status = "success"
    prior_context = []

    try:
        prior_context = await history_svc.get_context(student_id, session_id)
        full_messages = prior_context + list(llm_request.messages)

        last_user_msg = llm_request.messages[-1].get("content", "") if llm_request.messages else ""
        memory_svc = get_collective_memory()
        if not llm_request.tool_results or "_context" in (llm_request.tool_results or {}):
            await memory_svc.record_unresolved(last_user_msg)

        memory_context = await memory_svc.get_context_for_llm()

        result = await ab_router.route_query(
            student_id=student_id,
            messages=full_messages,
            tool_results=llm_request.tool_results,
            classification=llm_request.classification,
            memory_context=memory_context,
            atk_payload=atk_payload,
        )

        # Guardrail G01 — anti-alucinacion de calificaciones
        _response_text = result.get("content", "")
        _tool_results = llm_request.tool_results or {}
        _grade_pattern = re.compile(
            r"(\b\d+[\.,]\d+\s*/\s*\d+|\b\d{1,3}[\.,]\d*\s*%"
            r"|nota[:\s]+\d|\bscore[:\s]+\d|calificaci[oó]n[:\s]+\d)",
            re.IGNORECASE,
        )
        _response_contains_grade = bool(_grade_pattern.search(_response_text))
        _has_real_data = bool(_tool_results) and "_error" not in _tool_results and "_context" not in _tool_results
        _history_has_verified_grades = any(
            "mcp_tool_call_verified" in str(msg.get("content", "")) or
            "calificaci" in str(msg.get("content", "")).lower() or
            "nota" in str(msg.get("content", "")).lower()
            for msg in (llm_request.messages or [])
            if msg.get("role") == "assistant"
        )
        _grade_source = (
            "mcp_tool_call_verified" if _has_real_data or _history_has_verified_grades
            else ("llm_generated" if _response_contains_grade else "no_grade")
        )

        guardrail_result = await opa_client.check_output_guardrails(
            student_id=student_id,
            request_student_id=student_id,
            response_contains_grade=_response_contains_grade,
            grade_source=_grade_source,
            classification=llm_request.classification,
        )
        if not guardrail_result["allow"] and guardrail_result.get("safe_message"):
            result["content"] = guardrail_result["safe_message"]

        for msg in llm_request.messages:
            await history_svc.append(
                student_id=student_id, session_id=session_id,
                role=msg.get("role", "user"), content=msg.get("content", ""),
                branch=result.get("branch", "A"),
            )
        await history_svc.append(
            student_id=student_id, session_id=session_id,
            role="assistant", content=result.get("content", ""),
            branch=result.get("branch", "A"),
        )
    except Exception as e:
        status = "deny"
        result = {"error": str(e)}

    latency_ms = int((time.time() - start_time) * 1000)
    branch = result.get("branch", assign_branch(student_id))
    model_id = result.get("model_id", BRANCH_TO_MODEL.get(branch, "kimi-k2.5-moonshot"))

    await audit_ledger.record_interaction(
        student_id=student_id, intent="llm_query",
        classification=llm_request.classification, atk_decision=status,
        mcp_tools=[], return_path="N/A", latency_ms=latency_ms,
        model_id=model_id, ab_branch=branch,
        tokens_input=result.get("tokens_input", 0),
        tokens_output=result.get("tokens_output", 0),
        cost_usd=result.get("cost_usd", 0.0),
    )

    if status == "deny":
        raise HTTPException(status_code=500, detail=f"Fallo en LLM: {result.get('error')}")

    return {
        "status": "success",
        "session_id": session_id,
        "content": result.get("content", ""),
        "meta": {
            "branch": result.get("branch", "A"),
            "model_id": result.get("model_id", "unknown"),
            "is_fallback": result.get("is_fallback", False),
            "latency_ms": latency_ms,
            "tokens_input": result.get("tokens_input", 0),
            "tokens_output": result.get("tokens_output", 0),
            "cost_usd": result.get("cost_usd", 0.0),
            "aibom_jurisdiction": result.get("aibom_jurisdiction", "desconocida"),
            "turns_in_context": len(prior_context),
        },
    }


@router.post("/mcp/llm/csat")
@limiter.limit("10/minute")
async def register_csat(
    request: Request,
    csat_request: CSATRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """Registra la calificacion CSAT del estudiante."""
    updated = await audit_ledger.update_csat(csat_request.trace_id, csat_request.rating)
    return {"status": "updated" if updated else "not_found", "trace_id": csat_request.trace_id, "rating": csat_request.rating}


@router.get("/mcp/ab/status")
async def get_ab_status(atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation)):
    """Estado del A/B test para el estudiante actual."""
    student_id = atk_payload.get("student_id", "unknown")
    from app.legacy.services.ab_router import get_aibom_for_student
    aibom = get_aibom_for_student(student_id)
    return {
        "student_id": student_id,
        "branch": aibom["branch"],
        "model_id": aibom["model_id"],
        "publisher": aibom["publisher"],
        "approval_status": aibom["approval_status"],
        "origin_jurisdiction": aibom["origin_jurisdiction"],
        "autonomy_level": settings.AUTONOMY_LEVEL,
    }


@router.get("/mcp/context/summary")
async def get_context_summary(atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation)):
    """Resumen NO SENSIBLE del contexto academico — solo nombre y cantidad de cursos."""
    student_id = atk_payload.get("student_id", "")
    cache = get_cache()

    cursos = await cache.get_bb_result(student_id, "consultar_cursos_activos", {}, 2)
    perfil = await cache.get_bb_result(student_id, "obtener_perfil_estudiante", {}, 3)

    if not perfil:
        try:
            from app.legacy.tools.academic import AcademicTools
            mock_payload = {"student_id": student_id, "capability_allowed": list(TOOL_REGISTRY.keys()), "zone": 2}
            perfil = await AcademicTools.obtener_perfil_estudiante(atk_payload=mock_payload)
            if perfil:
                await cache.set_bb_result(student_id, "obtener_perfil_estudiante", {}, 3, perfil)
        except Exception:
            pass

    if cursos is None:
        try:
            from app.legacy.tools.academic import AcademicTools
            mock_payload = {"student_id": student_id, "capability_allowed": list(TOOL_REGISTRY.keys()), "zone": 2}
            cursos = await AcademicTools.consultar_cursos_activos(atk_payload=mock_payload)
            if cursos:
                await cache.set_bb_result(student_id, "consultar_cursos_activos", {}, 2, cursos)
        except Exception:
            pass

    nombre = ""
    if perfil and isinstance(perfil, dict):
        name = perfil.get("name", {})
        nombre = f"{name.get('given','')} {name.get('family','')}".strip()

    return {
        "student_name": nombre,
        "courses_count": len(cursos) if isinstance(cursos, list) else 0,
        "cache_ready": cursos is not None,
    }
