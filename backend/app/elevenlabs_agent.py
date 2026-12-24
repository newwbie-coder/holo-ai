"""ElevenLabs Agents config for the hologram lead-filter bot.

This module only builds and syncs agent *settings* (GET/PATCH).
It never starts conversations, signed call URLs, or TTS synthesize
requests, so running sync does not burn agent call minutes.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.config import Settings
from app.gemini import ProviderError
from app.prompts import QUESTIONS, build_instructions, opening_instruction

API_BASE = "https://api.elevenlabs.io/v1"
DEFAULT_VOICE_ID = "oO7sLA3dWfQXsKeSAjpA"  # Sia — Sweet & Smart Sales Professional
DEFAULT_TTS_MODEL = "eleven_flash_v2"  # required for English agents
DEFAULT_LLM = "gemini-2.5-flash"
AGENT_NAME = "Hologram Lead Qualifier"


def agent_prompt(company_name: str, language_id: str = "en-IN") -> str:
    """Phase-1 qualify prompt, adapted for ElevenLabs built-in end_call."""

    base = build_instructions(company_name, language_id, lead=None)
    extra = """
ElevenLabs tools:
- Use language_detection when the caller switches language.
- When the call is ready to end, speak a short polite closing, then use end_call.
- Do not invent prices, MOQs, or product specs.
- Map the final outcome to end_reason: personal_small_order, business_follow_up, callback, not_convenient, caller_requested_human, or unclear.
- Suggested Sangam status: personal_small_order -> Lost Opportunity; business_follow_up -> Qualified; callback/not_convenient/caller_requested_human -> FollowUp.
""".strip()
    return f"{base}\n\n{extra}\n"


def data_collection_schema() -> dict[str, dict[str, Any]]:
    return {
        "buyer_type": {
            "type": "string",
            "description": "Whether the enquiry is for business or personal use.",
            "enum": ["business", "personal", "unclear"],
            "name": "buyer_type",
        },
        "quantity": {
            "type": "string",
            "description": "Spoken quantity or volume the caller wants.",
            "name": "quantity",
        },
        "order_value": {
            "type": "string",
            "description": "Rough order value mentioned by the caller.",
            "name": "order_value",
        },
        "location": {
            "type": "string",
            "description": "Business city and project location.",
            "name": "location",
        },
        "organisation": {
            "type": "string",
            "description": "Organisation or company name.",
            "name": "organisation",
        },
        "end_reason": {
            "type": "string",
            "description": "Why the qualification call ended.",
            "enum": [
                "personal_small_order",
                "business_follow_up",
                "callback",
                "not_convenient",
                "caller_requested_human",
                "unclear",
            ],
            "name": "end_reason",
        },
        "sangam_status": {
            "type": "string",
            "description": "Suggested Sangam CRM status after the call.",
            "enum": ["Lost Opportunity", "Qualified", "FollowUp"],
            "name": "sangam_status",
        },
        "remarks_summary": {
            "type": "string",
            "description": "Short summary for Sangam remarks_c.",
            "name": "remarks_summary",
        },
    }


def build_agent_patch(
    settings: Settings,
    *,
    voice_id: str | None = None,
    language_id: str = "en-IN",
) -> dict[str, Any]:
    company = settings.company_name
    first = (
        f"Hello, I'm an AI assistant calling from {company} about your enquiry. "
        "Is this a convenient time to talk?"
    )
    return {
        "name": AGENT_NAME,
        "tags": ["holo-ai", "phase1", "sangam", "india"],
        "conversation_config": {
            "agent": {
                "language": "en",
                "first_message": first,
                "disable_first_message_interruptions": False,
                "prompt": {
                    "prompt": agent_prompt(company, language_id),
                    "llm": settings.elevenlabs_llm or DEFAULT_LLM,
                    "temperature": 0.4,
                    "built_in_tools": {
                        "end_call": {
                            "type": "system",
                            "name": "end_call",
                            "params": {"system_tool_type": "end_call"},
                        },
                        "language_detection": {
                            "type": "system",
                            "name": "language_detection",
                            "params": {
                                "system_tool_type": "language_detection",
                                "only_at_conversation_start": False,
                            },
                        },
                    },
                },
            },
            "tts": {
                "voice_id": voice_id
                or settings.elevenlabs_voice_id
                or DEFAULT_VOICE_ID,
                "model_id": settings.elevenlabs_tts_model or DEFAULT_TTS_MODEL,
            },
        },
        "platform_settings": {"data_collection": data_collection_schema()},
    }


def build_create_body(settings: Settings) -> dict[str, Any]:
    patch = build_agent_patch(settings)
    return {
        "name": patch["name"],
        "tags": patch["tags"],
        "conversation_config": patch["conversation_config"],
        "platform_settings": patch["platform_settings"],
    }


def _headers(settings: Settings) -> dict[str, str]:
    if not settings.elevenlabs_api_key:
        raise ProviderError("ELEVENLABS_API_KEY is missing from .env.", status_code=503)
    return {
        "xi-api-key": settings.elevenlabs_api_key,
        "Content-Type": "application/json",
    }


def get_agent(settings: Settings, client: httpx.Client, agent_id: str | None = None) -> dict:
    """Read agent config. Does not start a call."""

    agent_id = (agent_id or settings.elevenlabs_agent_id or "").strip()
    if not agent_id:
        raise ProviderError("ELEVENLABS_AGENT_ID is missing from .env.", status_code=503)
    response = client.get(
        f"{API_BASE}/convai/agents/{agent_id}",
        headers=_headers(settings),
        timeout=30.0,
    )
    if response.status_code >= 400:
        raise ProviderError(
            f"ElevenLabs agent get failed ({response.status_code}).",
            status_code=502,
        )
    return response.json()


def sync_agent(settings: Settings, client: httpx.Client, agent_id: str | None = None) -> dict:
    """Create or PATCH agent settings only. Never starts a conversation."""

    body = build_agent_patch(settings)
    agent_id = (agent_id or settings.elevenlabs_agent_id or "").strip()
    headers = _headers(settings)
    if agent_id:
        response = client.patch(
            f"{API_BASE}/convai/agents/{agent_id}",
            headers=headers,
            json=body,
            timeout=60.0,
        )
    else:
        response = client.post(
            f"{API_BASE}/convai/agents/create",
            headers=headers,
            json=build_create_body(settings),
            timeout=60.0,
        )
    if response.status_code >= 400:
        detail = response.text[:500]
        raise ProviderError(
            f"ElevenLabs agent sync failed ({response.status_code}): {detail}",
            status_code=502,
        )
    return response.json()


def question_checklist() -> list[dict[str, str]]:
    return [{"id": item["id"], "ask": item["ask"]} for item in QUESTIONS]


def opening_line(company_name: str) -> str:
    return opening_instruction(company_name)
