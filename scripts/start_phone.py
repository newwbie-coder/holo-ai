"""Start phone calls on this PC: phone server, public link, Plivo routing.

Run it and keep the window open:

    .\\.venv\\Scripts\\python scripts\\start_phone.py

The public link changes on every start, so this script updates the Plivo
application each time. No secret values are printed.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.phone_app import create_phone_app  # noqa: E402

PORT = 8100
APP_NAME = "audio-stream-holo-1"
CLOUDFLARED = ROOT / "tools" / "cloudflared.exe"
TUNNEL_LOG = ROOT / "data" / "cloudflared.log"
STATE_FILE = ROOT / "data" / "phone_state.json"

logger = logging.getLogger("start_phone")


def ensure_token() -> None:
    if len(Settings.load().phone_webhook_token) >= 20:
        return
    path = ROOT / ".env"
    text = path.read_text(encoding="utf-8-sig").rstrip("\n")
    path.write_text(f"{text}\nPHONE_WEBHOOK_TOKEN={secrets.token_urlsafe(24)}\n", encoding="utf-8")


def wait_for_tunnel(process: subprocess.Popen) -> str:
    deadline = time.time() + 90
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"cloudflared stopped. See {TUNNEL_LOG}")
        text = TUNNEL_LOG.read_text(encoding="utf-8", errors="replace")
        found = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", text)
        if found and "Registered tunnel connection" in text:
            return found.group(0)
        time.sleep(1)
    raise RuntimeError(f"No public link after 90 seconds. See {TUNNEL_LOG}")


def wait_until_reachable(url: str) -> bool:
    time.sleep(15)  # asking too early can cache a "no such host" answer
    for _ in range(30):
        try:
            if httpx.get(f"{url}/health", timeout=10).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(3)
    return False


def point_plivo_at(settings: Settings, url: str) -> None:
    token = settings.phone_webhook_token
    number = settings.plivo_phone_number.lstrip("+")
    base = f"https://api.plivo.com/v1/Account/{settings.plivo_auth_id}"
    fields = {
        "answer_url": f"{url}/answer/{token}",
        "answer_method": "POST",
        "hangup_url": f"{url}/hangup/{token}",
        "hangup_method": "POST",
    }
    with httpx.Client(timeout=30, auth=(settings.plivo_auth_id, settings.plivo_auth_token)) as client:
        listed = client.get(f"{base}/Application/", params={"limit": 20})
        listed.raise_for_status()
        app_id = next(
            (row["app_id"] for row in listed.json().get("objects", []) if row.get("app_name") == APP_NAME),
            "",
        )
        if app_id:
            client.post(f"{base}/Application/{app_id}/", json=fields).raise_for_status()
        else:
            created = client.post(f"{base}/Application/", json={"app_name": APP_NAME, **fields})
            created.raise_for_status()
            app_id = created.json()["app_id"]

        current = client.get(f"{base}/Number/{number}/")
        current.raise_for_status()
        if f"/Application/{app_id}/" not in (current.json().get("application") or ""):
            moved = client.post(f"{base}/Number/{number}/", json={"app_id": app_id})
            if moved.status_code >= 400:
                raise RuntimeError(f"Plivo refused to move the number: {moved.text[:300]}")
        check = client.get(f"{base}/Number/{number}/")
        if f"/Application/{app_id}/" not in (check.json().get("application") or ""):
            raise RuntimeError("The number is still not on the phone application.")
    STATE_FILE.write_text(json.dumps({"url": url, "app_id": app_id}), encoding="utf-8")


def connect(settings: Settings, process: subprocess.Popen, route: bool) -> None:
    try:
        url = wait_for_tunnel(process)
        location = re.findall(r"location=(\w+)", TUNNEL_LOG.read_text(encoding="utf-8", errors="replace"))
        logger.info("Public link: %s (Cloudflare edge %s)", url, ",".join(sorted(set(location))) or "unknown")
        if not wait_until_reachable(url):
            logger.error("The public link did not answer. The Plivo number was not changed.")
            return
        if not route:
            STATE_FILE.write_text(json.dumps({"url": url}), encoding="utf-8")
            logger.info("Link is up. Plivo was not changed (--no-route).")
            return
        point_plivo_at(settings, url)
        logger.info("READY. Call %s now. Keep this window open.", settings.plivo_phone_number)
    except Exception as error:  # report and keep the server up for inspection
        logger.error("Phone setup failed: %s", error)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs carry the secret
    if not CLOUDFLARED.exists():
        print(f"Missing {CLOUDFLARED}")
        return 1
    ensure_token()
    settings = Settings.load()
    if not (settings.gemini_configured and settings.plivo_configured and settings.plivo_phone_number):
        print("GeminiApiKey, PLIVO_AUTH_ID, PLIVO_AUTH_TOKEN and PLIVO_PHONE_NUMBER must be in .env")
        return 1

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            print("The phone server is already running. Close it before starting another one.")
            return 1

    TUNNEL_LOG.parent.mkdir(exist_ok=True)
    with TUNNEL_LOG.open("w", encoding="utf-8") as log:
        tunnel = subprocess.Popen(
            [str(CLOUDFLARED), "tunnel", "--url", f"http://127.0.0.1:{PORT}"],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            route = "--no-route" not in sys.argv
            threading.Thread(target=connect, args=(settings, tunnel, route), daemon=True).start()
            # access_log is off because request paths contain the secret
            uvicorn.run(create_phone_app(settings), host="127.0.0.1", port=PORT, access_log=False)
        finally:
            tunnel.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
