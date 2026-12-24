"""Database models for voice-lab sessions. Audio is not stored."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import JSON


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(120))
    voice: Mapped[str] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_status: Mapped[str] = mapped_column(String(32), default="in_progress")

    messages: Mapped[list["ConversationMessage"]] = relationship(back_populates="session")
    evaluation: Mapped["VoiceEvaluation | None"] = relationship(
        back_populates="session",
        uselist=False,
    )
    metrics: Mapped["SessionMetrics | None"] = relationship(
        back_populates="session",
        uselist=False,
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation_sessions.id"))
    speaker: Mapped[str] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    associated_question_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    session: Mapped[ConversationSession] = relationship(back_populates="messages")


class SessionLead(Base):
    __tablename__ = "session_leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation_sessions.id"), unique=True)
    lead_id: Mapped[str] = mapped_column(String(64))
    lead_name: Mapped[str] = mapped_column(String(200), default="")
    lead_source: Mapped[str] = mapped_column(String(80), default="")
    city: Mapped[str] = mapped_column(String(120), default="")
    enquiry: Mapped[str] = mapped_column(Text, default="")


class ExtractedAnswer(Base):
    """Answers captured by the qualification controller."""

    __tablename__ = "extracted_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation_sessions.id"))
    question_id: Mapped[str] = mapped_column(String(64))
    answer: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)
    validation_status: Mapped[str] = mapped_column(String(32), default="unreviewed")


class VoiceEvaluation(Base):
    __tablename__ = "voice_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation_sessions.id"), unique=True)
    evaluator_id: Mapped[str] = mapped_column(String(80), default="local")
    naturalness_score: Mapped[int] = mapped_column(Integer)
    accent_score: Mapped[int] = mapped_column(Integer)
    pronunciation_score: Mapped[int] = mapped_column(Integer)
    rhythm_score: Mapped[int] = mapped_column(Integer)
    timing_score: Mapped[int] = mapped_column(Integer)
    interruption_score: Mapped[int] = mapped_column(Integer)
    listening_comfort_score: Mapped[int] = mapped_column(Integer)
    overall_score: Mapped[int] = mapped_column(Integer)
    observations: Mapped[str] = mapped_column(Text, default="")

    session: Mapped[ConversationSession] = relationship(back_populates="evaluation")


class SessionMetrics(Base):
    __tablename__ = "session_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("conversation_sessions.id"), unique=True)
    first_response_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    average_response_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    interruption_success: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language_switch_count: Mapped[int] = mapped_column(Integer, default=0)
    extraction_accuracy: Mapped[int | None] = mapped_column(Integer, nullable=True)
    errors: Mapped[list] = mapped_column(JSON, default=list)

    session: Mapped[ConversationSession] = relationship(back_populates="metrics")
