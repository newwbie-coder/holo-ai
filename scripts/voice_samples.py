"""Download Plivo's sample clips for its Indian voices. Free: nothing is synthesized.

    .\\.venv\\Scripts\\python scripts\\voice_samples.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402

FOLDER = ROOT / "voice_samples"


def main() -> None:
    settings = Settings.load()
    url = f"https://api.plivo.com/v1/Account/{settings.plivo_auth_id}/TTS/Voices/"
    FOLDER.mkdir(exist_ok=True)
    saved = {}
    with httpx.Client(timeout=60) as client:
        for language in ("en-IN", "hi"):
            listed = client.get(
                url,
                params={"language": language},
                auth=(settings.plivo_auth_id, settings.plivo_auth_token),
            )
            listed.raise_for_status()
            for voice in listed.json().get("objects", []):
                if not voice.get("sample_url"):
                    print(f"{voice['name']} ({language}): no sample")
                    continue
                clip = client.get(voice["sample_url"], follow_redirects=True)
                clip.raise_for_status()
                suffix = ".wav" if clip.content[:4] == b"RIFF" else ".mp3"
                name = re.sub(r"[^A-Za-z0-9]+", "", voice["name"])
                path = FOLDER / f"{language} {voice['gender']} {name}{suffix}"
                path.write_bytes(clip.content)
                saved[name] = voice["voice_id"]
                print(f"{path.name}  ({len(clip.content) // 1024} KB)  {voice.get('description', '')}")
    (FOLDER / "voice_ids.json").write_text(json.dumps(saved, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
