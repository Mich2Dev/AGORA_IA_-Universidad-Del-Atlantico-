"""
User profile and personalization service
Learns about each user without mixing data between students
"""
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models.user_profile import (
    UserProfile, UserInteraction, UserFeedback,
    UserProfileSchema, UserInteractionSchema, UserFeedbackSchema
)


class UserProfileService:
    """Service for managing user profiles and learning patterns"""
    
    @staticmethod
    async def get_or_create_profile(db: Session, student_id: str, name: str, email: Optional[str] = None) -> UserProfileSchema:
        """Get existing profile or create new one"""
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        
        if not profile:
            profile = UserProfile(
                student_id=student_id,
                name=name,
                email=email,
                preferences={},
                interaction_patterns={},
                model_interpretation={},
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
                last_active=datetime.utcnow()
            )
            db.add(profile)
            db.commit()
            db.refresh(profile)
        
        return UserProfileSchema.from_orm(profile)
    
    @staticmethod
    async def get_profile(db: Session, student_id: str) -> Optional[UserProfileSchema]:
        """Get user profile"""
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        return UserProfileSchema.from_orm(profile) if profile else None
    
    @staticmethod
    async def record_interaction(
        db: Session,
        student_id: str,
        message_type: str,
        topic: Optional[str] = None,
        message_length: int = 0,
        response_time_ms: Optional[int] = None,
        user_satisfaction: Optional[float] = None,
        was_helpful: Optional[str] = None,
        follow_up_question: Optional[str] = None
    ) -> UserInteractionSchema:
        """Record an interaction and update user patterns"""
        
        # Get current time info
        now = datetime.utcnow()
        hour = now.hour
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        day_of_week = now.strftime("%A").lower()
        
        # Create interaction record
        interaction = UserInteraction(
            student_id=student_id,
            message_type=message_type,
            topic=topic,
            message_length=message_length,
            response_time_ms=response_time_ms,
            time_of_day=time_of_day,
            day_of_week=day_of_week,
            user_satisfaction=user_satisfaction,
            was_helpful=was_helpful,
            follow_up_question=follow_up_question,
            created_at=now
        )
        db.add(interaction)
        
        # Update user profile
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        if profile:
            profile.total_interactions += 1
            profile.total_messages += 1
            profile.last_active = now
            
            # Update satisfaction average
            if user_satisfaction is not None:
                old_avg = profile.avg_satisfaction
                new_avg = (old_avg * (profile.total_interactions - 1) + user_satisfaction) / profile.total_interactions
                profile.avg_satisfaction = new_avg
            
            # Update interaction patterns
            patterns = profile.interaction_patterns or {}
            
            # Track topics
            if topic:
                if "topics" not in patterns:
                    patterns["topics"] = {}
                patterns["topics"][topic] = patterns["topics"].get(topic, 0) + 1
            
            # Track message types
            if "message_types" not in patterns:
                patterns["message_types"] = {}
            patterns["message_types"][message_type] = patterns["message_types"].get(message_type, 0) + 1
            
            # Track time preferences
            if "preferred_times" not in patterns:
                patterns["preferred_times"] = {}
            patterns["preferred_times"][time_of_day] = patterns["preferred_times"].get(time_of_day, 0) + 1
            
            # Average message length
            patterns["avg_message_length"] = (
                patterns.get("avg_message_length", 0) * (profile.total_messages - 1) + message_length
            ) / profile.total_messages
            
            # Helpful rate
            if was_helpful:
                if "helpful_rate" not in patterns:
                    patterns["helpful_rate"] = {"yes": 0, "no": 0, "partial": 0}
                patterns["helpful_rate"][was_helpful] = patterns["helpful_rate"].get(was_helpful, 0) + 1
            
            profile.interaction_patterns = patterns
            profile.updated_at = now
        
        db.commit()
        db.refresh(interaction)
        
        return UserInteractionSchema.from_orm(interaction)
    
    @staticmethod
    async def record_feedback(
        db: Session,
        student_id: str,
        feedback_type: str,
        rating: int,
        comment: Optional[str] = None,
        topic: Optional[str] = None
    ) -> UserFeedbackSchema:
        """Record user feedback and update model interpretation"""
        
        feedback = UserFeedback(
            student_id=student_id,
            feedback_type=feedback_type,
            rating=rating,
            comment=comment,
            topic=topic,
            created_at=datetime.utcnow()
        )
        db.add(feedback)
        
        # Update model interpretation based on feedback
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        if profile:
            interpretation = profile.model_interpretation or {}
            
            # Map feedback types to model parameters
            if feedback_type == "response_quality":
                interpretation["response_quality_preference"] = rating
            elif feedback_type == "tone":
                interpretation["preferred_tone"] = "formal" if rating >= 4 else "casual" if rating <= 2 else "neutral"
            elif feedback_type == "detail_level":
                interpretation["detail_level"] = "high" if rating >= 4 else "low" if rating <= 2 else "medium"
            elif feedback_type == "response_length":
                interpretation["preferred_length"] = "long" if rating >= 4 else "short" if rating <= 2 else "medium"
            elif feedback_type == "speed":
                interpretation["speed_preference"] = "fast" if rating >= 4 else "slow" if rating <= 2 else "normal"
            
            profile.model_interpretation = interpretation
            profile.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(feedback)
        
        return UserFeedbackSchema.from_orm(feedback)
    
    @staticmethod
    async def get_user_context_for_llm(db: Session, student_id: str) -> Dict[str, Any]:
        """Get user profile context to inject into LLM system prompt"""
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        
        if not profile:
            return {}
        
        context = {
            "student_name": profile.name,
            "interaction_count": profile.total_interactions,
            "avg_satisfaction": profile.avg_satisfaction,
            "preferences": profile.preferences or {},
            "patterns": profile.interaction_patterns or {},
            "model_interpretation": profile.model_interpretation or {},
        }
        
        # Add top topics
        patterns = profile.interaction_patterns or {}
        if "topics" in patterns:
            top_topics = sorted(patterns["topics"].items(), key=lambda x: x[1], reverse=True)[:3]
            context["top_topics"] = [t[0] for t in top_topics]
        
        # Add preferred time
        if "preferred_times" in patterns:
            times = patterns["preferred_times"]
            context["preferred_time"] = max(times.items(), key=lambda x: x[1])[0]
        
        return context
    
    @staticmethod
    async def get_recent_interactions(db: Session, student_id: str, limit: int = 10) -> List[UserInteractionSchema]:
        """Get recent interactions for a user"""
        interactions = db.query(UserInteraction).filter(
            UserInteraction.student_id == student_id
        ).order_by(desc(UserInteraction.created_at)).limit(limit).all()
        
        return [UserInteractionSchema.from_orm(i) for i in interactions]
    
    @staticmethod
    async def get_recent_feedback(db: Session, student_id: str, limit: int = 10) -> List[UserFeedbackSchema]:
        """Get recent feedback for a user"""
        feedback = db.query(UserFeedback).filter(
            UserFeedback.student_id == student_id
        ).order_by(desc(UserFeedback.created_at)).limit(limit).all()
        
        return [UserFeedbackSchema.from_orm(f) for f in feedback]
    
    @staticmethod
    async def update_preferences(
        db: Session,
        student_id: str,
        preferences: Dict[str, Any]
    ) -> Optional[UserProfileSchema]:
        """Update user preferences"""
        profile = db.query(UserProfile).filter(UserProfile.student_id == student_id).first()
        
        if not profile:
            return None
        
        profile.preferences = preferences
        profile.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(profile)
        
        return UserProfileSchema.from_orm(profile)


# Singleton instance
user_profile_service = UserProfileService()
