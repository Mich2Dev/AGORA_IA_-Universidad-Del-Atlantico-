"""
Endpoints de historial conversacional — ARHIA v11.1
  GET    /mcp/llm/sessions
  GET    /mcp/llm/history/{session_id}
  DELETE /mcp/llm/history/{session_id}
"""
from typing import Any, Dict
from fastapi import APIRouter, Depends
from app.legacy.core.security import verify_atk_token_and_check_revocation
from app.legacy.services.conversation_history import get_history_service

router = APIRouter(tags=["Historial Conversacional"])


@router.get("/mcp/llm/sessions")
async def list_sessions(atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation)):
    student_id = atk_payload.get("student_id", "unknown")
    sessions = await get_history_service().list_sessions(student_id)
    return {"student_id": student_id, "sessions": sessions, "count": len(sessions)}


@router.get("/mcp/llm/history/{session_id}")
async def get_session_history(
    session_id: str,
    max_turns: int = 50,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    student_id = atk_payload.get("student_id", "unknown")
    messages = await get_history_service().get_context(student_id=student_id, session_id=session_id, max_turns=max_turns)
    return {"student_id": student_id, "session_id": session_id, "messages": messages, "count": len(messages)}


@router.delete("/mcp/llm/history/{session_id}")
async def clear_session_history(
    session_id: str,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    student_id = atk_payload.get("student_id", "unknown")
    deleted = await get_history_service().clear_session(student_id=student_id, session_id=session_id)
    return {"status": "cleared", "student_id": student_id, "session_id": session_id, "messages_deleted": deleted}
