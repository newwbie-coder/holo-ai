"""Act like Plivo against the running phone server. No phone call, no Plivo charge.

start_phone.py must be running.

    .\\.venv\\Scripts\\python scripts\\simulate_call.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402

LISTEN_SECONDS = 15
SILENCE = base64.b64encode(b"\xff" * 160).decode("ascii")  # 20 ms of mu-law silence


async def talk(url: str) -> tuple[int, float | None]:
    heard = 0
    first: float | None = None
    async with websockets.connect(url, open_timeout=30) as socket:
        started = time.monotonic()
        await socket.send(json.dumps({"event": "start", "start": {"streamId": "sim", "callId": "sim"}}))

        async def send_silence() -> None:
            while True:
                await socket.send(json.dumps({"event": "media", "media": {"payload": SILENCE}}))
                await asyncio.sleep(0.02)

        sender = asyncio.create_task(send_silence())
        try:
            while time.monotonic() - started < LISTEN_SECONDS:
                try:
                    message = json.loads(await asyncio.wait_for(socket.recv(), timeout=1))
                except TimeoutError:
                    continue
                if message.get("event") == "playAudio":
                    if first is None:
                        first = time.monotonic() - started
                    heard += len(base64.b64decode(message["media"]["payload"]))
        finally:
            sender.cancel()
        await socket.send(json.dumps({"event": "stop"}))
    return heard, first


def main() -> int:
    state_file = ROOT / "data" / "phone_state.json"
    if not state_file.exists():
        print("Start scripts/start_phone.py first.")
        return 1
    url = json.loads(state_file.read_text(encoding="utf-8"))["url"]
    token = Settings.load().phone_webhook_token
    answer = httpx.post(f"{url}/answer/{token}", timeout=15)
    stream = re.search(r">(wss://[^<]+)</Stream>", answer.text)
    print(f"answer: HTTP {answer.status_code}, stream address {'found' if stream else 'missing'}")
    if not stream:
        return 2
    heard, first = asyncio.run(talk(stream.group(1).replace("&amp;", "&")))
    seconds = heard / 8000
    delay = "never" if first is None else f"{first:.1f}s after connect"
    print(f"agent audio received: {seconds:.1f}s, first sound {delay}")
    return 0 if heard else 2


if __name__ == "__main__":
    raise SystemExit(main())
