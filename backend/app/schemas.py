"""Request and response models for the voice lab."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GeminiSessionRequest(BaseModel):
    voice: str
    language: str
    lead_id: str = ""


class OpenAISessionRequest(BaseModel):
    voice: str
    language: str
    sdp: str = Field(min_length=1)
    lead_id: str = ""


class MessageIn(BaseModel):
    speaker: str
    content: str
    language: str | None = None
    associated_question_id: str | None = None
    timestamp: datetime | None = None


class MessagesIn(BaseModel):
    messages: list[MessageIn]


class ToolCallIn(BaseModel):
    id: str
    name: str
    args: dict = Field(default_factory=dict)


class ToolCallsIn(BaseModel):
    calls: list[ToolCallIn]


class EndSessionIn(BaseModel):
    completion_status: str = "completed"
    duration_seconds: int | None = None
    first_response_latency_ms: int | None = None
    average_response_latency_ms: int | None = None
    interruption_success: int | None = None
    language_switch_count: int = 0
    errors: list[str] = Field(default_factory=list)


class EvaluationIn(BaseModel):
    naturalness_score: int = Field(ge=1, le=5)
    accent_score: int = Field(ge=1, le=5)
    pronunciation_score: int = Field(ge=1, le=5)
    rhythm_score: int = Field(ge=1, le=5)
    timing_score: int = Field(ge=1, le=5)
    interruption_score: int = Field(ge=1, le=5)
    listening_comfort_score: int = Field(ge=1, le=5)
    overall_score: int = Field(ge=1, le=5)
    observations: str = ""
    evaluator_id: str = "local"
