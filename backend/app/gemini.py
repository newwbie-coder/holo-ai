"""Gemini Live browser session credentials.

Official flow used here, checked against the Live API docs on 27 Nov 2026:
the server creates a one-use ephemeral token at
POST /v1beta/auth_tokens, and the browser connects to
BidiGenerateContentConstrained with that token. The permanent API key
never goes to the browser.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from app.config import Settings
from app.prompts import build_instructions

TOKEN_URL = "https://generativelanguage.googleapis.com/v1beta/auth_tokens"
WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService."
    "BidiGenerateContentConstrained"
)


class ProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utc_z(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _string_schema(description: str) -> dict:
    return {"type": "STRING", "description": description}


def _qualification_tools() -> dict:
    return {
        "functionDeclarations": [
            {
                "name": "get_current_question",
                "description": "Return the next qualification question that still needs an answer.",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "save_answer",
                "description": "Store the caller's answer for one qualification question.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "question_id": _string_schema("Question id returned by get_current_question."),
                        "answer": _string_schema("The caller's answer, in their own words."),
                        "classification": _string_schema(
                            "convenient_time: now or later. buyer_type: business, personal, or unclear. Otherwise omit."
                        ),
                    },
                    "required": ["question_id", "answer"],
                },
            },
            {
                "name": "request_clarification",
                "description": "Mark a saved answer as unclear so the same question is asked again.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "question_id": _string_schema("Question that needs another attempt."),
                    },
                    "required": ["question_id"],
                },
            },
            {
                "name": "mark_question_complete",
                "description": "Mark a saved answer as complete.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "question_id": _string_schema("Question that is now answered."),
                    },
                    "required": ["question_id"],
                },
            },
            {
                "name": "end_conversation",
                "description": "End the call once get_current_question says it is ready to end, or the caller asks for a person or a callback.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "reason": _string_schema(
                            "One of not_convenient, personal_small_order, business_follow_up, caller_requested_human, callback."
                        ),
                    },
                    "required": ["reason"],
                },
            },
        ]
    }


def build_setup(
    settings: Settings, voice: str, language: str, lead: dict | None = None, inbound: bool = False
) -> dict:
    return {
        "model": f"models/{settings.gemini_model}",
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
            },
        },
        "systemInstruction": {
            "parts": [{"text": build_instructions(settings.company_name, language, lead, inbound)}]
        },
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "realtimeInputConfig": {
            "automaticActivityDetection": {
                "disabled": False,
                "prefixPaddingMs": 200,
                "silenceDurationMs": settings.gemini_silence_ms,
                "startOfSpeechSensitivity": "START_SENSITIVITY_LOW",
                "endOfSpeechSensitivity": "END_SENSITIVITY_LOW",
            }
        },
        "tools": [_qualification_tools()],
    }


def create_ephemeral_token(settings: Settings, setup: dict, client: httpx.Client | None = None) -> str:
    if not settings.gemini_configured:
        raise ProviderError("GeminiApiKey is missing from .env", status_code=503)
    now = datetime.now(timezone.utc)
    payload = {
        "uses": 1,
        "expireTime": _utc_z(now + timedelta(minutes=30)),
        "newSessionExpireTime": _utc_z(now + timedelta(minutes=1)),
        "bidiGenerateContentSetup": setup,
    }
    owns_client = client is None
    client = client or httpx.Client(timeout=30)
    try:
        response = client.post(
            TOKEN_URL,
            headers={
                "x-goog-api-key": settings.gemini_api_key,
                "Content-Type": "application/json",
            },
            json=payload,
        )
    finally:
        if owns_client:
            client.close()
    if response.status_code >= 400:
        detail = _safe_error(response)
        raise ProviderError(f"Gemini token request failed: {detail}", status_code=502)
    name = response.json().get("name")
    if not isinstance(name, str) or not name:
        raise ProviderError("Gemini token response did not include a token name")
    return name


def _safe_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])[:300]
    return f"HTTP {response.status_code}"
