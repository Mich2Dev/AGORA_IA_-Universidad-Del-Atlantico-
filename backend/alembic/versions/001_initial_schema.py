"""initial_schema

Revision ID: 001
Revises: 
Create Date: 2026-04-23

Esquema inicial para PostgreSQL — ARHIA v11.1
Tablas: user_profiles, user_interactions, user_feedback, chat_sessions, chat_messages
"""
from alembic import op
import sqlalchemy as sa

revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── user_profiles ─────────────────────────────────────────────────────────
    op.create_table(
        'user_profiles',
        sa.Column('student_id', sa.String(64), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('email', sa.String(255), nullable=True),
        sa.Column('preferences', sa.JSON, nullable=True, server_default='{}'),
        sa.Column('interaction_patterns', sa.JSON, nullable=True, server_default='{}'),
        sa.Column('model_interpretation', sa.JSON, nullable=True, server_default='{}'),
        sa.Column('total_interactions', sa.Integer, nullable=False, server_default='0'),
        sa.Column('total_messages', sa.Integer, nullable=False, server_default='0'),
        sa.Column('avg_satisfaction', sa.Float, nullable=False, server_default='0.0'),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        sa.Column('last_active', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        # Consentimiento Ley 1581/2012
        sa.Column('data_consent_at', sa.DateTime, nullable=True),
        sa.Column('data_consent_version', sa.String(16), nullable=True),
    )

    # ── user_interactions ─────────────────────────────────────────────────────
    op.create_table(
        'user_interactions',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('student_id', sa.String(64), sa.ForeignKey('user_profiles.student_id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_type', sa.String(64), nullable=False),
        sa.Column('topic', sa.String(255), nullable=True),
        sa.Column('message_length', sa.Integer, nullable=False),
        sa.Column('response_time_ms', sa.Integer, nullable=True),
        sa.Column('time_of_day', sa.String(16), nullable=True),
        sa.Column('day_of_week', sa.String(16), nullable=True),
        sa.Column('user_satisfaction', sa.Float, nullable=True),
        sa.Column('was_helpful', sa.String(16), nullable=True),
        sa.Column('follow_up_question', sa.String(16), nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('ix_user_interactions_student_id', 'user_interactions', ['student_id'])

    # ── user_feedback ─────────────────────────────────────────────────────────
    op.create_table(
        'user_feedback',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('student_id', sa.String(64), sa.ForeignKey('user_profiles.student_id', ondelete='CASCADE'), nullable=False),
        sa.Column('feedback_type', sa.String(64), nullable=False),
        sa.Column('rating', sa.Integer, nullable=False),
        sa.Column('comment', sa.Text, nullable=True),
        sa.Column('topic', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('ix_user_feedback_student_id', 'user_feedback', ['student_id'])

    # ── chat_sessions ─────────────────────────────────────────────────────────
    op.create_table(
        'chat_sessions',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('student_id', sa.String(64), nullable=False),
        sa.Column('title', sa.String(255), nullable=False, server_default='Chat general'),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('ix_chat_sessions_student_id', 'chat_sessions', ['student_id'])

    # ── chat_messages ─────────────────────────────────────────────────────────
    op.create_table(
        'chat_messages',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('session_id', sa.String(64), sa.ForeignKey('chat_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('content', sa.Text, nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
    )
    op.create_index('ix_chat_messages_session_id', 'chat_messages', ['session_id'])


def downgrade() -> None:
    op.drop_table('chat_messages')
    op.drop_table('chat_sessions')
    op.drop_table('user_feedback')
    op.drop_table('user_interactions')
    op.drop_table('user_profiles')
