"""
User profile and learning models for personalization
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
from sqlalchemy import Column, String, DateTime, Text, Float, Integer, ForeignKey, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from pydantic import BaseModel

Base = declarative_base()


class UserProfile(Base):
    """Student profile with learning preferences and patterns"""
    __tablename__ = "user_profiles"
    
    student_id = Column(String(64), primary_key=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    
    # Learning preferences (JSON)
    # Ejemplo: {"preferred_language": "es", "response_style": "concise", "topics_of_interest": [...]}
    preferences = Column(JSON, default={})
    
    # Interaction patterns (JSON)
    # Ejemplo: {"avg_message_length": 45, "preferred_time": "afternoon", "common_topics": [...]}
    interaction_patterns = Column(JSON, default={})
    
    # Model interpretation (JSON)
    # Cómo el sistema interpreta al usuario: {"learning_style": "visual", "pace": "fast", "detail_level": "high"}
    model_interpretation = Column(JSON, default={})
    
    # Engagement metrics
    total_interactions = Column(Integer, default=0)
    total_messages = Column(Integer, default=0)
    avg_satisfaction = Column(Float, default=0.0)  # 0-5 scale
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    last_active = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Consentimiento de tratamiento de datos (Ley 1581/2012)
    # Fecha en que el estudiante acepto la politica de privacidad
    # NULL = no ha aceptado aun
    data_consent_at = Column(DateTime, nullable=True, default=None)
    data_consent_version = Column(String(16), nullable=True, default=None)  # version del doc aceptado
    
    # Relationships
    interactions = relationship("UserInteraction", back_populates="user", cascade="all, delete-orphan")
    feedback = relationship("UserFeedback", back_populates="user", cascade="all, delete-orphan")


class UserInteraction(Base):
    """Track individual interactions to learn patterns"""
    __tablename__ = "user_interactions"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(64), ForeignKey("user_profiles.student_id"), nullable=False, index=True)
    
    # Interaction metadata
    message_type = Column(String(64), nullable=False)  # "question", "clarification", "feedback", etc.
    topic = Column(String(255), nullable=True)  # "grades", "materials", "calendar", etc.
    message_length = Column(Integer, nullable=False)
    response_time_ms = Column(Integer, nullable=True)
    
    # Context
    time_of_day = Column(String(16), nullable=True)  # "morning", "afternoon", "evening"
    day_of_week = Column(String(16), nullable=True)
    
    # Quality metrics
    user_satisfaction = Column(Float, nullable=True)  # 0-5 scale
    was_helpful = Column(String(16), nullable=True)  # "yes", "no", "partial"
    follow_up_question = Column(String(16), nullable=True)  # "yes", "no"
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationship
    user = relationship("UserProfile", back_populates="interactions")


class UserFeedback(Base):
    """Explicit feedback from users to improve personalization"""
    __tablename__ = "user_feedback"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(64), ForeignKey("user_profiles.student_id"), nullable=False, index=True)
    
    # Feedback type
    feedback_type = Column(String(64), nullable=False)  # "response_quality", "tone", "detail_level", etc.
    rating = Column(Integer, nullable=False)  # 1-5 scale
    comment = Column(Text, nullable=True)
    
    # What was being discussed
    topic = Column(String(255), nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationship
    user = relationship("UserProfile", back_populates="feedback")


# Pydantic schemas
class UserInteractionSchema(BaseModel):
    message_type: str
    topic: Optional[str] = None
    message_length: int
    response_time_ms: Optional[int] = None
    time_of_day: Optional[str] = None
    day_of_week: Optional[str] = None
    user_satisfaction: Optional[float] = None
    was_helpful: Optional[str] = None
    follow_up_question: Optional[str] = None
    
    class Config:
        from_attributes = True


class UserFeedbackSchema(BaseModel):
    feedback_type: str
    rating: int
    comment: Optional[str] = None
    topic: Optional[str] = None
    
    class Config:
        from_attributes = True


class UserProfileSchema(BaseModel):
    student_id: str
    name: str
    email: Optional[str] = None
    preferences: Dict[str, Any] = {}
    interaction_patterns: Dict[str, Any] = {}
    model_interpretation: Dict[str, Any] = {}
    total_interactions: int = 0
    total_messages: int = 0
    avg_satisfaction: float = 0.0
    created_at: datetime
    updated_at: datetime
    last_active: datetime
    
    class Config:
        from_attributes = True


class RecordInteractionRequest(BaseModel):
    message_type: str
    topic: Optional[str] = None
    message_length: int
    response_time_ms: Optional[int] = None
    user_satisfaction: Optional[float] = None
    was_helpful: Optional[str] = None
    follow_up_question: Optional[str] = None


class RecordFeedbackRequest(BaseModel):
    feedback_type: str
    rating: int
    comment: Optional[str] = None
    topic: Optional[str] = None
