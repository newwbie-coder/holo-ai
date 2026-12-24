"""Ask whether the Gemini Live model can reply in text, so another voice can read it."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.gemini_phone import LIVE_WS_URL  # noqa: E402


async def main() -> None:
    settings = Settings.load()
    async with websockets.connect(f"{LIVE_WS_URL}?key={settings.gemini_api_key}") as socket:
        await socket.send(
            json.dumps(
                {
                    "setup": {
                        "model": f"models/{settings.gemini_model}",
                        "generationConfig": {"responseModalities": ["TEXT"]},
                    }
                }
            )
        )
        try:
            reply = await asyncio.wait_for(socket.recv(), timeout=15)
            text = reply.decode("utf-8") if isinstance(reply, bytes) else reply
            print("text mode:", "accepted" if "setupComplete" in text else text[:200])
        except websockets.ConnectionClosed as closed:
            print("text mode: refused:", closed.rcvd.reason if closed.rcvd else closed)


if __name__ == "__main__":
    asyncio.run(main())
