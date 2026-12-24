"""Phone-call server for Plivo Audio Streaming.

This is deliberately separate from the browser lab. Only these routes are
reachable through the public link, and each needs the secret in its path.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import json
import logging
from contextlib import asynccontextmanager
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect

import httpx

from app.config import Settings
from app.crm import save_phone_call
from app.db import Database, open_database
from app.g711 import Resampler, pcm16_to_ulaw, ulaw_to_pcm16
from app.gemini_phone import GeminiPhoneSession
from app.prompts import inbound_opening_instruction, opening_instruction

logger = logging.getLogger(__name__)

MAX_CALLS = 2
MAX_CALL_SECONDS = 900
GOODBYE_TIMEOUT_SECONDS = 15


def answer_xml(stream_url: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>"
        f'<Stream bidirectional="true" keepCallAlive="true" streamTimeout="{MAX_CALL_SECONDS}" '
        f'contentType="audio/x-mulaw;rate=8000">{escape(stream_url)}</Stream>'
        "</Response>"
    )


class PhoneStream:
    """One call: Plivo's WebSocket on one side, Gemini Live on the other."""

    def __init__(
        self,
        websocket: WebSocket,
        settings: Settings,
        database: Database,
        opening: str,
        session_factory,
        numbers: dict[str, str] | None = None,
    ) -> None:
        self.settings = settings
        self.numbers = numbers if numbers is not None else {}
        self.caller_number = ""
        self.websocket = websocket
        self.stream_id = ""
        self.ready = False
        self.upsample = Resampler(8000, 16000)
        self.downsample = Resampler(24000, 8000)
        self._send_lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []
        self.gemini = session_factory(
            settings,
            database,
            on_audio=self._play,
            on_interrupt=self._clear,
            on_ended=self._finish,
            opening=opening,
        )

    async def run(self) -> None:
        try:
            while True:
                event = json.loads(await self.websocket.receive_text())
                kind = event.get("event")
                if kind == "start" and not self.stream_id:
                    self.stream_id = event.get("start", {}).get("streamId", "")
                    self.caller_number = self.numbers.pop(event.get("start", {}).get("callId", ""), "")
                    logger.info("Call stream started %s", self.stream_id)
                    self._tasks.append(asyncio.create_task(self._start_gemini()))
                elif kind == "media" and self.ready:
                    ulaw = base64.b64decode(event.get("media", {}).get("payload", ""))
                    if ulaw:
                        await self.gemini.send_pcm16(self.upsample.convert(ulaw_to_pcm16(ulaw)))
                elif kind == "playedStream" and event.get("name") == "goodbye":
                    break
                elif kind == "stop":
                    break
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            for task in self._tasks:
                task.cancel()
            await self.gemini.close("call_ended", notify=False)
            with contextlib.suppress(Exception):
                await self.websocket.close()
            logger.info("Call stream closed %s", self.stream_id)
            await self._save_to_crm()

    async def _save_to_crm(self) -> None:
        call = getattr(self.gemini, "qualification", None)
        if not (self.caller_number and call and self.settings.sangam_login_configured):
            return

        def save() -> str:
            with httpx.Client(timeout=30) as client:
                return save_phone_call(self.settings, client, self.caller_number, call)

        try:
            logger.info("Sangam: lead %s", await asyncio.to_thread(save))
        except Exception as error:  # the call is already over; report and move on
            logger.error("Sangam was not updated: %s", error)

    async def _start_gemini(self) -> None:
        try:
            await self.gemini.start()
            self.ready = True
        except asyncio.CancelledError:
            raise
        except Exception as error:  # the call must end rather than stay silent
            logger.warning("Gemini did not start: %s", type(error).__name__)
            with contextlib.suppress(Exception):
                await self.websocket.close()

    async def _send(self, message: dict) -> None:
        async with self._send_lock:
            with contextlib.suppress(Exception):
                await self.websocket.send_text(json.dumps(message))

    async def _play(self, pcm: bytes, rate: int) -> None:
        if rate != 24000:
            pcm = Resampler(rate, 24000).convert(pcm)
        ulaw = pcm16_to_ulaw(self.downsample.convert(pcm))
        if ulaw:
            await self._send(
                {
                    "event": "playAudio",
                    "media": {
                        "contentType": "audio/x-mulaw",
                        "sampleRate": 8000,
                        "payload": base64.b64encode(ulaw).decode("ascii"),
                    },
                }
            )

    async def _clear(self) -> None:
        await self._send({"event": "clearAudio", "streamId": self.stream_id})

    async def _finish(self, reason: str) -> None:
        """Let the goodbye finish playing, then close so Plivo ends the call."""
        logger.info("Conversation ended: %s", reason)
        await self._send({"event": "checkpoint", "streamId": self.stream_id, "name": "goodbye"})
        self._tasks.append(asyncio.create_task(self._close_later()))

    async def _close_later(self) -> None:
        await asyncio.sleep(GOODBYE_TIMEOUT_SECONDS)
        with contextlib.suppress(Exception):
            await self.websocket.close()


def create_phone_app(
    settings: Settings | None = None,
    database: Database | None = None,
    session_factory=GeminiPhoneSession,
) -> FastAPI:
    settings = settings or Settings.load()
    if len(settings.phone_webhook_token) < 20:
        raise RuntimeError("PHONE_WEBHOOK_TOKEN is missing. Start with scripts/start_phone.py.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = database or open_database(settings)
        app.state.active_calls = 0
        app.state.numbers = {}  # call id -> the other party's number
        yield

    app = FastAPI(title="Holo AI phone", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def allowed(token: str) -> bool:
        return hmac.compare_digest(token.encode(), settings.phone_webhook_token.encode())

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.api_route("/answer/{token}", methods=["GET", "POST"])
    async def answer(token: str, request: Request, direction: str = "inbound") -> Response:
        if not allowed(token):
            raise HTTPException(status_code=404)
        host = request.headers.get("host", "")
        direction = "outbound" if direction == "outbound" else "inbound"
        url = f"wss://{host}/stream/{token}?direction={direction}"
        # Kept here rather than in the stream URL, so numbers do not reach logs.
        form = parse_qs((await request.body()).decode("utf-8", errors="replace"))
        call_id = form.get("CallUUID", [""])[0]
        number = form.get("To" if direction == "outbound" else "From", [""])[0]
        if call_id and number:
            while len(app.state.numbers) >= 50:
                app.state.numbers.pop(next(iter(app.state.numbers)))
            app.state.numbers[call_id] = number
        logger.info("Answering %s call", direction)
        return Response(content=answer_xml(url), media_type="application/xml")

    @app.post("/hangup/{token}")
    async def hangup(token: str, request: Request) -> dict:
        if not allowed(token):
            raise HTTPException(status_code=404)
        form = parse_qs((await request.body()).decode("utf-8", errors="replace"))
        logger.info(
            "Call over: duration=%ss cause=%s",
            form.get("Duration", ["?"])[0],
            form.get("HangupCauseName", ["?"])[0],
        )
        return {"ok": True}

    @app.websocket("/stream/{token}")
    async def stream(websocket: WebSocket, token: str, direction: str = "inbound") -> None:
        if not allowed(token) or app.state.active_calls >= MAX_CALLS:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        app.state.active_calls += 1
        try:
            opening = (
                opening_instruction(settings.company_name)
                if direction == "outbound"
                else inbound_opening_instruction(settings.company_name)
            )
            call = PhoneStream(
                websocket, settings, app.state.database, opening, session_factory, app.state.numbers
            )
            await call.run()
        finally:
            app.state.active_calls -= 1

    return app
