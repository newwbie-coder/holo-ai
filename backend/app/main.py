"""FastAPI application for the browser voice laboratory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.catalog import OPENAI_VOICES, GEMINI_VOICES, require_voice
from app.config import ROOT, Settings
from app.db import Database, open_database
from app.gemini import ProviderError, WS_URL, build_setup, create_ephemeral_token
from app.models import (
    ConversationMessage,
    ConversationSession,
    ExtractedAnswer,
    SessionLead,
    SessionMetrics,
    VoiceEvaluation,
)
from app.openai_realtime import build_session, exchange_sdp
from app.prompts import LANGUAGES, language_label, opening_instruction
from app.qualification import QualificationCall, StoredAnswer, apply_tool
from app.sip_bridge import SipBridge
from app.sangam import fields_from_qualification, list_recent_leads, update_lead
from app.schemas import (
    EndSessionIn,
    EvaluationIn,
    GeminiSessionRequest,
    MessagesIn,
    OpenAISessionRequest,
    ToolCallsIn,
)

logger = logging.getLogger(__name__)
FRONTEND = ROOT / "frontend"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _configure_logging()
        app.state.settings = settings
        app.state.database = database or open_database(settings)
        app.state.sip_bridge = None
        if settings.sip_enabled:
            bridge = SipBridge(settings, app.state.database)
            await bridge.start()
            app.state.sip_bridge = bridge
        logger.info(
            "Voice lab ready. gemini=%s openai=%s sangam=%s database=%s sip=%s",
            settings.gemini_configured,
            settings.openai_configured,
            settings.sangam_configured,
            app.state.database.kind,
            bool(app.state.sip_bridge),
        )
        yield
        if app.state.sip_bridge:
            await app.state.sip_bridge.stop()

    app = FastAPI(title="Holo AI voice lab", lifespan=lifespan)

    @app.get("/api/lab")
    def lab_config() -> dict:
        current: Settings = app.state.settings
        database_state: Database = app.state.database
        return {
            "company_name": current.company_name,
            "database": database_state.kind,
            "sangam_configured": current.sangam_configured,
            "sangam_login_configured": current.sangam_login_configured,
            "audio_recording": False,
            "languages": list(LANGUAGES),
            "providers": [
                {
                    "id": "gemini",
                    "label": "Google Gemini Live",
                    "configured": current.gemini_configured,
                    "model": current.gemini_model,
                    "transport": "websocket",
                    "voices": [voice.as_dict() for voice in GEMINI_VOICES],
                },
                {
                    "id": "openai",
                    "label": "OpenAI Realtime",
                    "configured": current.openai_configured,
                    "model": current.openai_model,
                    "transport": "webrtc",
                    "voices": [voice.as_dict() for voice in OPENAI_VOICES],
                },
            ],
        }

    @app.get("/api/sip")
    def sip_status() -> dict:
        bridge: SipBridge | None = app.state.sip_bridge
        if bridge is None:
            return {"enabled": False, "listening": False}
        return bridge.status()

    @app.get("/api/leads")
    def recent_leads() -> dict:
        current: Settings = app.state.settings
        if not current.sangam_login_configured:
            return {
                "configured": False,
                "leads": [],
                "detail": "Add SANGAM_USERNAME and SANGAM_PASSWORD to .env to load leads. The API token cannot list them.",
            }
        try:
            with httpx.Client(timeout=30) as client:
                leads = list_recent_leads(current, client)
        except ProviderError as error:
            logger.warning("Sangam lead list failed: %s", error)
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        return {"configured": True, "leads": [lead.as_dict() for lead in leads], "detail": ""}

    @app.post("/api/gemini/session")
    def gemini_session(body: GeminiSessionRequest) -> dict:
        current: Settings = app.state.settings
        _validate_language(body.language)
        try:
            require_voice("gemini", body.voice)
            lead = _lead_for_call(current, body.lead_id)
            setup = build_setup(current, body.voice, body.language, lead)
            token = create_ephemeral_token(current, setup)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except ProviderError as error:
            logger.warning("Gemini session was not created: %s", error)
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        session_id = _persist_session(
            app.state.database,
            provider="gemini",
            model=current.gemini_model,
            voice=body.voice,
            language=body.language,
        )
        _attach_lead(app.state.database, session_id, lead)
        return {
            "session_id": session_id,
            "model": current.gemini_model,
            "voice": body.voice,
            "language": body.language,
            "websocket_url": f"{WS_URL}?access_token={quote(token, safe='')}",
            "setup": setup,
            "opening_instruction": opening_instruction(current.company_name, lead),
        }

    @app.post("/api/openai/session")
    def openai_session(body: OpenAISessionRequest) -> dict:
        current: Settings = app.state.settings
        _validate_language(body.language)
        try:
            require_voice("openai", body.voice)
            lead = _lead_for_call(current, body.lead_id)
            session = build_session(current, body.voice, body.language, lead)
            answer, location = exchange_sdp(current, body.sdp, session)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except ProviderError as error:
            logger.warning("OpenAI session was not created: %s", error)
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        session_id = _persist_session(
            app.state.database,
            provider="openai",
            model=current.openai_model,
            voice=body.voice,
            language=body.language,
        )
        if location:
            logger.info("OpenAI call location received for session %s", session_id)
        _attach_lead(app.state.database, session_id, lead)
        return {
            "session_id": session_id,
            "model": current.openai_model,
            "voice": body.voice,
            "language": body.language,
            "sdp": answer,
            "call_location": location,
        }

    @app.post("/api/sessions/{session_id}/messages")
    def add_messages(session_id: str, body: MessagesIn) -> dict:
        with app.state.database.session() as db:
            session = db.get(ConversationSession, session_id)
            if session is None:
                raise HTTPException(status_code=404, detail="Session not found")
            for item in body.messages:
                message = ConversationMessage(
                    session_id=session_id,
                    speaker=item.speaker,
                    content=item.content,
                    language=item.language,
                    associated_question_id=item.associated_question_id,
                )
                if item.timestamp is not None:
                    message.timestamp = item.timestamp
                db.add(message)
            db.commit()
        return {"saved": len(body.messages)}

    @app.post("/api/sessions/{session_id}/tools")
    def run_tools(session_id: str, body: ToolCallsIn) -> dict:
        with app.state.database.session() as db:
            session = db.get(ConversationSession, session_id)
            if session is None:
                raise HTTPException(status_code=404, detail="Session not found")
            call = _load_qualification(db, session_id)
            responses = []
            for tool_call in body.calls:
                result = _apply_tool(call, tool_call.name, tool_call.args)
                responses.append(
                    {
                        "id": tool_call.id,
                        "name": tool_call.name,
                        "response": result,
                    }
                )
            _store_qualification(db, session_id, call)
            db.commit()
        return {"responses": responses}

    @app.post("/api/sessions/{session_id}/end")
    def end_session(session_id: str, body: EndSessionIn) -> dict:
        with app.state.database.session() as db:
            session = db.get(ConversationSession, session_id)
            if session is None:
                raise HTTPException(status_code=404, detail="Session not found")
            from datetime import datetime, timezone

            session.ended_at = datetime.now(timezone.utc)
            session.duration_seconds = body.duration_seconds
            session.completion_status = body.completion_status
            metrics = session.metrics or SessionMetrics(session_id=session_id)
            metrics.first_response_latency_ms = body.first_response_latency_ms
            metrics.average_response_latency_ms = body.average_response_latency_ms
            metrics.interruption_success = body.interruption_success
            metrics.language_switch_count = body.language_switch_count
            metrics.errors = body.errors
            db.add(metrics)
            lead_link = db.scalar(select(SessionLead).where(SessionLead.session_id == session_id))
            qualification = _load_qualification(db, session_id)
            lead_id = lead_link.lead_id if lead_link else ""
            db.commit()
        sangam = _write_sangam(app.state.settings, lead_id, qualification)
        return {
            "session_id": session_id,
            "completion_status": body.completion_status,
            "sangam": sangam,
        }

    @app.post("/api/sessions/{session_id}/evaluation")
    def save_evaluation(session_id: str, body: EvaluationIn) -> dict:
        with app.state.database.session() as db:
            session = db.get(ConversationSession, session_id)
            if session is None:
                raise HTTPException(status_code=404, detail="Session not found")
            evaluation = session.evaluation or VoiceEvaluation(session_id=session_id)
            for field_name in (
                "evaluator_id",
                "naturalness_score",
                "accent_score",
                "pronunciation_score",
                "rhythm_score",
                "timing_score",
                "interruption_score",
                "listening_comfort_score",
                "overall_score",
                "observations",
            ):
                setattr(evaluation, field_name, getattr(body, field_name))
            db.add(evaluation)
            db.commit()
            return {"evaluation_id": evaluation.id}

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(FRONTEND / "index.html")

    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
    return app


def _validate_language(language: str) -> None:
    try:
        language_label(language)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _write_sangam(settings: Settings, lead_id: str, call: QualificationCall) -> dict:
    if not lead_id:
        return {"updated": False, "detail": "No Sangam lead was attached to this call."}
    try:
        with httpx.Client(timeout=30) as client:
            detail = update_lead(settings, client, lead_id, fields_from_qualification(call))
    except ProviderError as error:
        logger.warning("Sangam update failed: %s", error)
        return {"updated": False, "detail": str(error)}
    return {"updated": True, "detail": detail}


def _lead_for_call(settings: Settings, lead_id: str) -> dict | None:
    if not lead_id:
        return None
    try:
        with httpx.Client(timeout=30) as client:
            leads = list_recent_leads(settings, client, limit=50)
    except ProviderError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    match = next((lead for lead in leads if lead.id == lead_id), None)
    if match is None:
        raise HTTPException(status_code=404, detail="That lead was not in the recent Sangam list.")
    context = match.as_dict()
    context.pop("phone_hint", None)
    return context


def _attach_lead(database: Database, session_id: str, lead: dict | None) -> None:
    if not lead:
        return
    with database.session() as db:
        db.add(
            SessionLead(
                session_id=session_id,
                lead_id=lead.get("id", ""),
                lead_name=lead.get("name", ""),
                lead_source=lead.get("source", ""),
                city=lead.get("city", ""),
                enquiry=lead.get("enquiry", ""),
            )
        )
        db.commit()


def _load_qualification(db, session_id: str) -> QualificationCall:
    from sqlalchemy import select

    call = QualificationCall()
    rows = db.scalars(select(ExtractedAnswer).where(ExtractedAnswer.session_id == session_id)).all()
    for row in rows:
        if row.question_id == "_end":
            call.end_reason = row.answer
            continue
        call.answers[row.question_id] = StoredAnswer(
            text=row.answer,
            classification=row.confidence or "",
            status=row.validation_status,
        )
    return call


def _store_qualification(db, session_id: str, call: QualificationCall) -> None:
    from sqlalchemy import select

    rows = db.scalars(select(ExtractedAnswer).where(ExtractedAnswer.session_id == session_id)).all()
    existing = {row.question_id: row for row in rows}
    stored = dict(call.answers)
    if call.end_reason:
        stored["_end"] = StoredAnswer(text=call.end_reason, status="complete")
    for question_id, answer in stored.items():
        row = existing.get(question_id)
        if row is None:
            row = ExtractedAnswer(
                session_id=session_id,
                question_id=question_id,
                answer=answer.text,
            )
            db.add(row)
        row.answer = answer.text
        row.confidence = answer.classification or None
        row.validation_status = answer.status


def _apply_tool(call: QualificationCall, name: str, args: dict) -> dict:
    return apply_tool(call, name, args)


def _persist_session(
    database: Database,
    provider: str,
    model: str,
    voice: str,
    language: str,
) -> str:
    with database.session() as db:
        session = ConversationSession(
            id=str(uuid4()),
            provider=provider,
            model=model,
            voice=voice,
            language=language,
        )
        db.add(session)
        db.commit()
        return session.id


app = create_app()
