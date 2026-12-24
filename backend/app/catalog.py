"""Voices documented for the current hosted voice APIs.

Gemini names are the 30 prebuilt studio voices from the Gemini speech-generation
guide. The Live API uses those same prebuilt names. OpenAI names are the
Realtime built-in voices; marin and cedar are the documented quality recommendation.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Voice:
    id: str
    label: str
    recommended: bool = False

    def as_dict(self) -> dict[str, object]:
        return {"id": self.id, "label": self.label, "recommended": self.recommended}


GEMINI_VOICES: tuple[Voice, ...] = (
    Voice("Zephyr", "Zephyr — Bright"),
    Voice("Puck", "Puck — Upbeat"),
    Voice("Charon", "Charon — Informative"),
    Voice("Kore", "Kore — Firm"),
    Voice("Fenrir", "Fenrir — Excitable"),
    Voice("Leda", "Leda — Youthful"),
    Voice("Orus", "Orus — Firm"),
    Voice("Aoede", "Aoede — Breezy"),
    Voice("Callirrhoe", "Callirrhoe — Easy-going"),
    Voice("Autonoe", "Autonoe — Bright"),
    Voice("Enceladus", "Enceladus — Breathy"),
    Voice("Iapetus", "Iapetus — Clear"),
    Voice("Umbriel", "Umbriel — Easy-going"),
    Voice("Algieba", "Algieba — Smooth"),
    Voice("Despina", "Despina — Smooth"),
    Voice("Erinome", "Erinome — Clear"),
    Voice("Algenib", "Algenib — Gravelly"),
    Voice("Rasalgethi", "Rasalgethi — Informative"),
    Voice("Laomedeia", "Laomedeia — Upbeat"),
    Voice("Achernar", "Achernar — Soft"),
    Voice("Alnilam", "Alnilam — Firm"),
    Voice("Schedar", "Schedar — Even"),
    Voice("Gacrux", "Gacrux — Mature"),
    Voice("Pulcherrima", "Pulcherrima — Forward"),
    Voice("Achird", "Achird — Friendly", recommended=True),
    Voice("Zubenelgenubi", "Zubenelgenubi — Casual"),
    Voice("Vindemiatrix", "Vindemiatrix — Gentle"),
    Voice("Sadachbia", "Sadachbia — Lively"),
    Voice("Sadaltager", "Sadaltager — Knowledgeable"),
    Voice("Sulafat", "Sulafat — Warm", recommended=True),
)

OPENAI_VOICES: tuple[Voice, ...] = (
    Voice("marin", "Marin", recommended=True),
    Voice("cedar", "Cedar", recommended=True),
    Voice("alloy", "Alloy"),
    Voice("ash", "Ash"),
    Voice("ballad", "Ballad"),
    Voice("coral", "Coral"),
    Voice("echo", "Echo"),
    Voice("sage", "Sage"),
    Voice("shimmer", "Shimmer"),
    Voice("verse", "Verse"),
)


def voices_for(provider: str) -> tuple[Voice, ...]:
    if provider == "gemini":
        return GEMINI_VOICES
    if provider == "openai":
        return OPENAI_VOICES
    raise ValueError(f"Unknown provider: {provider}")


def require_voice(provider: str, voice_id: str) -> Voice:
    for voice in voices_for(provider):
        if voice.id == voice_id:
            return voice
    raise ValueError(f"Voice {voice_id} is not in the {provider} catalog")
