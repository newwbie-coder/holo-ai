"""OpenAI Realtime browser session through the unified WebRTC interface.

The browser sends its SDP offer here. This server adds the session
configuration and posts multipart form data to POST /v1/realtime/calls
with the standard API key. The key stays on the server.
"""

from __future__ import annotations

import json

import httpx

from app.config import Settings
from app.gemini import ProviderError
from app.prompts import build_instructions

CALLS_URL = "https://api.openai.com/v1/realtime/calls"


def build_session(settings: Settings, voice: str, language: str, lead: dict | None = None) -> dict:
    return {
        "type": "realtime",
        "model": settings.openai_model,
        "instructions": build_instructions(settings.company_name, language, lead),
        "output_modalities": ["audio"],
        "audio": {
            "input": {
                "noise_reduction": {"type": "near_field"},
                "transcription": {"model": "gpt-4o-mini-transcribe"},
                "turn_detection": {
                    "type": "semantic_vad",
                    "eagerness": "low",
                    "create_response": True,
                    "interrupt_response": True,
                },
            },
            "output": {"voice": voice},
        },
    }


def exchange_sdp(
    settings: Settings,
    sdp: str,
    session: dict,
    client: httpx.Client | None = None,
) -> tuple[str, str | None]:
    if not settings.openai_configured:
        raise ProviderError("ChatgptApiKey is missing from .env", status_code=503)
    if not sdp.strip():
        raise ProviderError("An SDP offer is required", status_code=400)
    owns_client = client is None
    client = client or httpx.Client(timeout=30)
    try:
        response = client.post(
            CALLS_URL,
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "OpenAI-Safety-Identifier": "holo-ai-voice-lab",
            },
            files={
                "sdp": (None, sdp, "application/sdp"),
                "session": (None, json.dumps(session), "application/json"),
            },
        )
    finally:
        if owns_client:
            client.close()
    if response.status_code >= 400:
        raise ProviderError(
            f"OpenAI Realtime call failed: {_safe_error(response)}",
            status_code=502,
        )
    answer = response.text
    if "v=" not in answer:
        raise ProviderError("OpenAI did not return an SDP answer")
    return answer, response.headers.get("location")


def _safe_error(response: httpx.Response) -> str:
    content_type = response.headers.get("content-type", "")
    if "json" in content_type:
        try:
            payload = response.json()
        except ValueError:
            return f"HTTP {response.status_code}"
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])[:300]
        if isinstance(error, str):
            return error[:300]
    text = response.text.strip()
    if text and not text.startswith("v="):
        return text[:300]
    return f"HTTP {response.status_code}"
