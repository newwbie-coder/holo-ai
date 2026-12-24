"""Load local configuration without printing secrets."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]

_ALIASES: dict[str, tuple[str, ...]] = {
    "sangam_api_url": ("SANGAM_API_URL", "API URL"),
    "sangam_token": ("SANGAM_TOKEN", "TOKEN"),
    "gemini_api_key": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GeminiApiKey"),
    "openai_api_key": ("OPENAI_API_KEY", "ChatgptApiKey"),
    "company_name": ("COMPANY_NAME",),
    "gemini_model": ("GEMINI_LIVE_MODEL",),
    "openai_model": ("OPENAI_REALTIME_MODEL",),
    "database_url": ("DATABASE_URL",),
    "gemini_silence_ms": ("GEMINI_SILENCE_MS",),
    "sangam_username": ("SANGAM_USERNAME", "CRM_USERNAME"),
    "sangam_password": ("SANGAM_PASSWORD", "CRM_PASSWORD"),
    "elevenlabs_api_key": ("ELEVENLABS_API_KEY",),
    "elevenlabs_agent_id": ("ELEVENLABS_AGENT_ID",),
    "elevenlabs_phone_number_id": ("ELEVENLABS_PHONE_NUMBER_ID",),
    "elevenlabs_voice_id": ("ELEVENLABS_VOICE_ID",),
    "elevenlabs_tts_model": ("ELEVENLABS_TTS_MODEL",),
    "elevenlabs_llm": ("ELEVENLABS_LLM",),
    "plivo_sip_username": ("PLIVO_SIP_USERNAME",),
    "plivo_sip_password": ("PLIVO_SIP_PASSWORD",),
    "plivo_auth_id": ("PLIVO_AUTH_ID",),
    "plivo_auth_token": ("PLIVO_AUTH_TOKEN",),
    "plivo_phone_number": ("PLIVO_PHONE_NUMBER",),
    "plivo_sip_domain": ("PLIVO_SIP_DOMAIN",),
    "sip_enabled": ("SIP_ENABLED",),
    "sip_bind_host": ("SIP_BIND_HOST",),
    "sip_port": ("SIP_PORT",),
    "sip_public_host": ("SIP_PUBLIC_HOST",),
    "sip_rtp_port_min": ("SIP_RTP_PORT_MIN",),
    "sip_rtp_port_max": ("SIP_RTP_PORT_MAX",),
    "gemini_phone_voice": ("GEMINI_PHONE_VOICE",),
    "gemini_phone_language": ("GEMINI_PHONE_LANGUAGE",),
    "phone_webhook_token": ("PHONE_WEBHOOK_TOKEN",),
}


def read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _first(source: dict[str, str], names: tuple[str, ...]) -> str:
    for name in names:
        value = source.get(name, "").strip()
        if value:
            return value
    return ""


class Settings(BaseModel):
    sangam_api_url: str = ""
    sangam_token: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    company_name: str = "the hologram company"
    gemini_model: str = "gemini-3.8-live"
    openai_model: str = "gpt-realtime-2.1"
    database_url: str = "postgresql+psycopg://hologram:hologram@127.0.0.1:5433/holo_ai"
    gemini_silence_ms: int = Field(default=1000, ge=500, le=2000)
    sangam_username: str = ""
    sangam_password: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_phone_number_id: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_tts_model: str = ""
    elevenlabs_llm: str = ""
    plivo_sip_username: str = ""
    plivo_sip_password: str = ""
    plivo_auth_id: str = ""
    plivo_auth_token: str = ""
    plivo_phone_number: str = ""
    plivo_sip_domain: str = ""
    sip_enabled: bool = False
    sip_bind_host: str = "0.0.0.0"
    sip_port: int = Field(default=5060, ge=1, le=65535)
    sip_public_host: str = ""
    sip_rtp_port_min: int = Field(default=10000, ge=1024, le=65535)
    sip_rtp_port_max: int = Field(default=10100, ge=1024, le=65535)
    gemini_phone_voice: str = "Sulafat"
    gemini_phone_language: str = "en-IN"
    phone_webhook_token: str = ""
    host: str = "127.0.0.1"
    port: int = 8000

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def elevenlabs_configured(self) -> bool:
        return bool(self.elevenlabs_api_key and self.elevenlabs_agent_id)

    @property
    def plivo_sip_configured(self) -> bool:
        return bool(self.plivo_sip_username and self.plivo_sip_password)

    @property
    def plivo_configured(self) -> bool:
        return bool(self.plivo_auth_id and self.plivo_auth_token)

    @property
    def sangam_configured(self) -> bool:
        return bool(self.sangam_api_url and self.sangam_token)

    @property
    def sangam_login_configured(self) -> bool:
        return bool(self.sangam_api_url and self.sangam_username and self.sangam_password)

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        file_values = read_env_file(path or ROOT / ".env")
        environment = {key: value for key, value in os.environ.items() if value.strip()}
        resolved: dict[str, object] = {}
        for field_name, aliases in _ALIASES.items():
            value = _first(environment, aliases) or _first(file_values, aliases)
            if value:
                resolved[field_name] = value
        return cls.model_validate(resolved)
