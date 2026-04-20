"""
Chat persistence service
"""
from datetime import datetime
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models.chat import ChatSession, ChatMessage, ChatSessionSchema, ChatMessageSchema


class ChatService:
    """Service for managing chat sessions and messages"""
    
    @staticmethod
    async def create_chat(db: Session, student_id: str, chat_id: str, title: str) -> ChatSessionSchema:
        """Create a new chat session"""
        chat = ChatSession(
            id=chat_id,
            student_id=student_id,
            title=title,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.add(chat)
        db.commit()
        db.refresh(chat)
        return ChatSessionSchema.from_orm(chat)
    
    @staticmethod
    async def get_chats(db: Session, student_id: str) -> List[ChatSessionSchema]:
        """Get all chats for a student, ordered by most recent first"""
        chats = db.query(ChatSession).filter(
            ChatSession.student_id == student_id
        ).order_by(desc(ChatSession.updated_at)).all()
        
        return [ChatSessionSchema.from_orm(chat) for chat in chats]
    
    @staticmethod
    async def get_chat(db: Session, student_id: str, chat_id: str) -> Optional[ChatSessionSchema]:
        """Get a specific chat with all messages"""
        chat = db.query(ChatSession).filter(
            ChatSession.student_id == student_id,
            ChatSession.id == chat_id
        ).first()
        
        if not chat:
            return None
        
        return ChatSessionSchema.from_orm(chat)
    
    @staticmethod
    async def delete_chat(db: Session, student_id: str, chat_id: str) -> bool:
        """Delete a chat and all its messages"""
        chat = db.query(ChatSession).filter(
            ChatSession.student_id == student_id,
            ChatSession.id == chat_id
        ).first()
        
        if not chat:
            return False
        
        db.delete(chat)
        db.commit()
        return True
    
    @staticmethod
    async def add_message(db: Session, student_id: str, chat_id: str, role: str, content: str) -> ChatMessageSchema:
        """Add a message to a chat"""
        # Verify chat belongs to student
        chat = db.query(ChatSession).filter(
            ChatSession.student_id == student_id,
            ChatSession.id == chat_id
        ).first()
        
        if not chat:
            raise ValueError(f"Chat {chat_id} not found for student {student_id}")
        
        message = ChatMessage(
            session_id=chat_id,
            role=role,
            content=content,
            created_at=datetime.utcnow()
        )
        db.add(message)
        
        # Update chat's updated_at timestamp
        chat.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(message)
        
        return ChatMessageSchema.from_orm(message)
    
    @staticmethod
    async def update_chat_title(db: Session, student_id: str, chat_id: str, title: str) -> Optional[ChatSessionSchema]:
        """Update chat title"""
        chat = db.query(ChatSession).filter(
            ChatSession.student_id == student_id,
            ChatSession.id == chat_id
        ).first()
        
        if not chat:
            return None
        
        chat.title = title
        chat.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(chat)
        
        return ChatSessionSchema.from_orm(chat)


# Singleton instance
chat_service = ChatService()
