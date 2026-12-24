"""Server-side Gemini Live session for a Plivo SIP call."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from uuid import uuid4

import websockets

from app.config import Settings
from app.db import Database
from app.gemini import ProviderError, build_setup
from app.models import ConversationMessage, ConversationSession, ExtractedAnswer
from app.prompts import inbound_opening_instruction
from app.qualification import QualificationCall, StoredAnswer, apply_tool

logger = logging.getLogger(__name__)

LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

OnAudio = Callable[[bytes, int], Awaitable[None] | None]
OnInterrupt = Callable[[], Awaitable[None] | None]
OnEnded = Callable[[str], Awaitable[None] | None]


class GeminiPhoneSession:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        *,
        on_audio: OnAudio,
        on_interrupt: OnInterrupt,
        on_ended: OnEnded,
        opening: str = "",
    ) -> None:
        self.opening = opening or inbound_opening_instruction(settings.company_name)
        self.settings = settings
        self.database = database
        self.on_audio = on_audio
        self.on_interrupt = on_interrupt
        self.on_ended = on_ended
        self.session_id = str(uuid4())
        self.qualification = QualificationCall()
        self._socket = None
        self._receive_task: asyncio.Task | None = None
        self._closed = asyncio.Event()
        self._setup_ready = asyncio.Event()
        self._setup_error: str = ""
        self._ending_reason = ""

    async def start(self) -> None:
        if not self.settings.gemini_configured:
            raise ProviderError("GeminiApiKey is missing from .env", status_code=503)
        self._persist_start()
        url = f"{LIVE_WS_URL}?key={self.settings.gemini_api_key}"
        self._socket = await websockets.connect(url, max_size=8_000_000)
        setup = build_setup(
            self.settings,
            self.settings.gemini_phone_voice,
            self.settings.gemini_phone_language,
            inbound=self.opening == inbound_opening_instruction(self.settings.company_name),
        )
        await self._socket.send(json.dumps({"setup": setup}))
        self._receive_task = asyncio.create_task(self._receive_loop())
        try:
            await asyncio.wait_for(self._setup_ready.wait(), timeout=15)
        except TimeoutError as error:
            await self.close("gemini_setup_timeout")
            raise ProviderError("Gemini setup did not complete.") from error
        if self._setup_error:
            await self.close("gemini_setup_failed")
            raise ProviderError(self._setup_error)
        await self._socket.send(
            json.dumps(
                {
                    "clientContent": {
                        "turns": [
                            {
                                "role": "user",
                                "parts": [{"text": self.opening}],
                            }
                        ],
                        "turnComplete": True,
                    }
                }
            )
        )

    async def send_pcm16(self, pcm16_16k: bytes) -> None:
        if not self._socket or self._closed.is_set() or not pcm16_16k:
            return
        await self._socket.send(
            json.dumps(
                {
                    "realtimeInput": {
                        "audio": {
                            "data": base64.b64encode(pcm16_16k).decode("ascii"),
                            "mimeType": "audio/pcm;rate=16000",
                        }
                    }
                }
            )
        )

    async def close(self, reason: str = "hangup", notify: bool = True) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        # The receive loop calls close() itself. Cancelling it there would
        # stop this method before the call record is saved.
        if self._receive_task and self._receive_task is not asyncio.current_task():
            self._receive_task.cancel()
        if self._socket:
            await self._socket.close()
        self._persist_end(reason)
        if notify:
            await _maybe_await(self.on_ended(reason))

    async def _receive_loop(self) -> None:
        assert self._socket is not None
        try:
            async for raw in self._socket:
                message = json.loads(await _decode(raw))
                if "setupComplete" in message:
                    self._setup_ready.set()
                    continue
                if message.get("error"):
                    self._setup_error = str(message["error"].get("message") or "Gemini error")
                    self._setup_ready.set()
                    logger.warning("Gemini phone session error: %s", self._setup_error)
                    break
                if message.get("toolCall", {}).get("functionCalls"):
                    await self._answer_tools(message["toolCall"]["functionCalls"])
                content = message.get("serverContent") or {}
                if content.get("interrupted"):
                    await _maybe_await(self.on_interrupt())
                if content.get("inputTranscription", {}).get("text"):
                    self._store_message("caller", content["inputTranscription"]["text"])
                if content.get("outputTranscription", {}).get("text"):
                    self._store_message("assistant", content["outputTranscription"]["text"])
                for part in content.get("modelTurn", {}).get("parts") or []:
                    inline = part.get("inlineData") or part.get("inline_data") or {}
                    data = inline.get("data")
                    if not data:
                        continue
                    mime = inline.get("mimeType") or inline.get("mime_type") or ""
                    rate = 24000
                    if "rate=" in mime:
                        try:
                            rate = int(mime.split("rate=", 1)[1].split(";", 1)[0])
                        except ValueError:
                            rate = 24000
                    await _maybe_await(self.on_audio(base64.b64decode(data), rate))
                if self._ending_reason and content.get("turnComplete"):
                    await self.close(self._ending_reason)
                    return
                if message.get("goAway"):
                    break
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Gemini phone receive loop failed")
        finally:
            if not self._setup_ready.is_set():
                self._setup_error = self._setup_error or "Gemini closed before setup."
                self._setup_ready.set()
            if not self._closed.is_set():
                await self.close("gemini_closed")

    async def _answer_tools(self, calls: list[dict]) -> None:
        responses = []
        for call in calls:
            result = apply_tool(self.qualification, call.get("name", ""), call.get("args") or {})
            if call.get("name") == "end_conversation" and result.get("accepted"):
                self._ending_reason = str(result.get("reason") or "ended")
                result = {
                    **result,
                    "note": "If you have already said goodbye, say nothing more. Otherwise say one short goodbye.",
                }
            responses.append(
                {
                    "id": call.get("id"),
                    "name": call.get("name"),
                    "response": result,
                }
            )
        self._store_qualification()
        if self._socket:
            await self._socket.send(json.dumps({"toolResponse": {"functionResponses": responses}}))

    def _persist_start(self) -> None:
        with self.database.session() as db:
            db.add(
                ConversationSession(
                    id=self.session_id,
                    provider="gemini",
                    model=self.settings.gemini_model,
                    voice=self.settings.gemini_phone_voice,
                    language=self.settings.gemini_phone_language,
                )
            )
            db.commit()

    def _persist_end(self, reason: str) -> None:
        with self.database.session() as db:
            session = db.get(ConversationSession, self.session_id)
            if session is None:
                return
            ended = datetime.now(timezone.utc)
            session.ended_at = ended
            started = session.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            session.duration_seconds = max(0, int((ended - started).total_seconds()))
            session.completion_status = reason
            db.commit()
        self._store_qualification()

    def _store_message(self, speaker: str, content: str) -> None:
        text = content.strip()
        if not text:
            return
        with self.database.session() as db:
            db.add(
                ConversationMessage(
                    session_id=self.session_id,
                    speaker=speaker,
                    content=text,
                    language=self.settings.gemini_phone_language,
                )
            )
            db.commit()

    def _store_qualification(self) -> None:
        with self.database.session() as db:
            rows = db.query(ExtractedAnswer).filter_by(session_id=self.session_id).all()
            existing = {row.question_id: row for row in rows}
            stored = dict(self.qualification.answers)
            if self.qualification.end_reason:
                stored["_end"] = StoredAnswer(text=self.qualification.end_reason, status="complete")
            for question_id, answer in stored.items():
                row = existing.get(question_id)
                if row is None:
                    row = ExtractedAnswer(
                        session_id=self.session_id,
                        question_id=question_id,
                        answer=answer.text,
                    )
                    db.add(row)
                row.answer = answer.text
                row.confidence = answer.classification or None
                row.validation_status = answer.status
            db.commit()


async def _decode(raw: str | bytes) -> str:
    if isinstance(raw, bytes):
        return raw.decode("utf-8")
    return raw


async def _maybe_await(result: Awaitable[None] | None) -> None:
    if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
        await result
