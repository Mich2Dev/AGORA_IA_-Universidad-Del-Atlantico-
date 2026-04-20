"""
Chat and Message models for persistent storage
"""
from datetime import datetime
from typing import Optional, List
from sqlalchemy import Column, String, DateTime, Text, ForeignKey, Integer
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from pydantic import BaseModel

Base = declarative_base()


class ChatSession(Base):
    """Persistent chat session"""
    __tablename__ = "chat_sessions"
    
    id = Column(String(64), primary_key=True)
    student_id = Column(String(64), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # Relationship
    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base):
    """Persistent chat message"""
    __tablename__ = "chat_messages"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(64), ForeignKey("chat_sessions.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)  # "user" or "bot"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationship
    session = relationship("ChatSession", back_populates="messages")


# Pydantic schemas for API
class ChatMessageSchema(BaseModel):
    role: str
    content: str
    created_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


class ChatSessionSchema(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: List[ChatMessageSchema] = []
    
    class Config:
        from_attributes = True


class CreateChatRequest(BaseModel):
    title: str


class SaveMessageRequest(BaseModel):
    role: str
    content: str
