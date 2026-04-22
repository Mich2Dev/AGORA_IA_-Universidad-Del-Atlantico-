"""
Chat endpoints for managing chat sessions and messages
"""
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.models.chat import ChatSessionSchema, CreateChatRequest, SaveMessageRequest
from app.services.chat_service import chat_service

router = APIRouter(prefix="/chats", tags=["Chats"])


@router.get("", response_model=List[ChatSessionSchema])
async def list_chats(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all chats for the current student"""
    student_id = current_user.get("student_id")
    chats = await chat_service.get_chats(db, student_id)
    return chats


@router.post("", response_model=ChatSessionSchema)
async def create_chat(
    request: Request,
    request_data: CreateChatRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new chat session"""
    import uuid
    student_id = current_user.get("student_id")
    chat_id = f"chat_{int(__import__('time').time() * 1000)}_{uuid.uuid4().hex[:8]}"
    
    chat = await chat_service.create_chat(db, student_id, chat_id, request_data.title)
    return chat


@router.get("/{chat_id}", response_model=ChatSessionSchema)
async def get_chat(
    chat_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific chat with all messages"""
    student_id = current_user.get("student_id")
    chat = await chat_service.get_chat(db, student_id, chat_id)
    
    if not chat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    return chat


@router.delete("/{chat_id}")
async def delete_chat(
    chat_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a chat and all its messages"""
    student_id = current_user.get("student_id")
    success = await chat_service.delete_chat(db, student_id, chat_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    return {"message": "Chat deleted successfully"}


@router.post("/{chat_id}/messages")
async def add_message(
    http_request: Request,
    chat_id: str,
    request: SaveMessageRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add a message to a chat"""
    student_id = current_user.get("student_id")
    
    try:
        message = await chat_service.add_message(
            db, student_id, chat_id, request.role, request.content
        )
        return message
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )


@router.put("/{chat_id}/title")
async def update_chat_title(
    chat_id: str,
    request: Dict[str, str],
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update chat title"""
    student_id = current_user.get("student_id")
    title = request.get("title", "").strip()
    
    if not title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Title cannot be empty"
        )
    
    chat = await chat_service.update_chat_title(db, student_id, chat_id, title)
    
    if not chat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    return chat
