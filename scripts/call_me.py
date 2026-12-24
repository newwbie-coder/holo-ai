"""Ask Plivo to ring a phone and connect it to the Gemini agent. This is billed.

start_phone.py must be running.

    .\\.venv\\Scripts\\python scripts\\call_me.py +91XXXXXXXXXX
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


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"\+91\d{10}", sys.argv[1]):
        print("Usage: call_me.py +91XXXXXXXXXX")
        return 1
    state_file = ROOT / "data" / "phone_state.json"
    if not state_file.exists():
        print("Start scripts/start_phone.py first.")
        return 1
    url = json.loads(state_file.read_text(encoding="utf-8"))["url"]
    settings = Settings.load()
    response = httpx.post(
        f"https://api.plivo.com/v1/Account/{settings.plivo_auth_id}/Call/",
        auth=(settings.plivo_auth_id, settings.plivo_auth_token),
        json={
            "from": settings.plivo_phone_number.lstrip("+"),
            "to": sys.argv[1].lstrip("+"),
            "answer_url": f"{url}/answer/{settings.phone_webhook_token}?direction=outbound",
            "answer_method": "POST",
            "hangup_url": f"{url}/hangup/{settings.phone_webhook_token}",
            "hangup_method": "POST",
        },
        timeout=30,
    )
    print(response.status_code, response.json().get("message") or response.json().get("error"))
    return 0 if response.status_code < 400 else 2


if __name__ == "__main__":
    raise SystemExit(main())
