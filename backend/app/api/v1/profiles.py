"""
User profile endpoints for personalization and learning
"""
from typing import Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.models.user_profile import (
    UserProfileSchema, UserInteractionSchema, UserFeedbackSchema,
    RecordInteractionRequest, RecordFeedbackRequest
)
from app.services.user_profile_service import user_profile_service

router = APIRouter(prefix="/profiles", tags=["User Profiles"])


@router.get("/me", response_model=UserProfileSchema)
async def get_my_profile(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get current user's profile"""
    student_id = current_user.get("student_id")
    profile = await user_profile_service.get_profile(db, student_id)
    
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found"
        )
    
    return profile


@router.get("/me/context")
async def get_my_context(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user context for LLM personalization"""
    student_id = current_user.get("student_id")
    context = await user_profile_service.get_user_context_for_llm(db, student_id)
    return context


@router.post("/me/interactions")
async def record_interaction(
    request: RecordInteractionRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Record an interaction to learn user patterns"""
    student_id = current_user.get("student_id")
    
    interaction = await user_profile_service.record_interaction(
        db,
        student_id,
        message_type=request.message_type,
        topic=request.topic,
        message_length=request.message_length,
        response_time_ms=request.response_time_ms,
        user_satisfaction=request.user_satisfaction,
        was_helpful=request.was_helpful,
        follow_up_question=request.follow_up_question
    )
    
    return interaction


@router.post("/me/feedback")
async def record_feedback(
    request: RecordFeedbackRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Record feedback to improve personalization"""
    student_id = current_user.get("student_id")
    
    if not (1 <= request.rating <= 5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rating must be between 1 and 5"
        )
    
    feedback = await user_profile_service.record_feedback(
        db,
        student_id,
        feedback_type=request.feedback_type,
        rating=request.rating,
        comment=request.comment,
        topic=request.topic
    )
    
    return feedback


@router.get("/me/interactions", response_model=List[UserInteractionSchema])
async def get_my_interactions(
    limit: int = 10,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get recent interactions"""
    student_id = current_user.get("student_id")
    interactions = await user_profile_service.get_recent_interactions(db, student_id, limit)
    return interactions


@router.get("/me/feedback", response_model=List[UserFeedbackSchema])
async def get_my_feedback(
    limit: int = 10,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get recent feedback"""
    student_id = current_user.get("student_id")
    feedback = await user_profile_service.get_recent_feedback(db, student_id, limit)
    return feedback


@router.put("/me/preferences")
async def update_my_preferences(
    preferences: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update user preferences"""
    student_id = current_user.get("student_id")
    
    profile = await user_profile_service.update_preferences(db, student_id, preferences)
    
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found"
        )
    
    return profile
