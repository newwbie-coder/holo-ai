"""Import Plivo outbound SIP number into ElevenLabs. Does NOT place calls."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import read_env_file  # noqa: E402

PHONE = "+918031006264"
TRUNK_ADDRESS = "15420045222081697.zt.plivo.com"
LABEL = "Plivo India Outbound"
API_BASE = "https://api.elevenlabs.io"


def save_env(key: str, value: str) -> None:
    path = ROOT / ".env"
    text = path.read_text(encoding="utf-8-sig")
    line = f"{key}={value}"
    if f"{key}=" in text:
        rows = [line if row.startswith(f"{key}=") else row for row in text.splitlines()]
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    else:
        path.write_text(text.rstrip() + "\n" + line + "\n", encoding="utf-8")


def main() -> int:
    env = read_env_file(ROOT / ".env")
    api_key = env.get("ELEVENLABS_API_KEY", "")
    agent_id = env.get("ELEVENLABS_AGENT_ID", "")
    username = env.get("PLIVO_SIP_USERNAME", "")
    password = env.get("PLIVO_SIP_PASSWORD", "")
    if not all([api_key, agent_id, username, password]):
        print("Missing env values")
        return 1

    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
    # Secure trunk showed False on CDR; use TCP first for reliability matching Plivo auth,
    # keep credentials. User can re-enable TLS after CLI works.
    trunk = {
        "address": TRUNK_ADDRESS,
        "transport": "tcp",
        "media_encryption": "allowed",
        "credentials": {"username": username, "password": password},
    }
    body = {
        "phone_number": PHONE,
        "label": LABEL,
        "provider": "sip_trunk",
        "agent_id": agent_id,
        "outbound_trunk_config": trunk,
    }

    with httpx.Client(timeout=60.0) as client:
        listed = client.get(f"{API_BASE}/v1/convai/phone-numbers", headers=headers)
        print(f"LIST -> {listed.status_code}")
        if listed.status_code != 200:
            print(listed.text[:500])
            return 2
        items = listed.json()
        if not isinstance(items, list):
            items = items.get("phone_numbers") or items.get("items") or []

        for item in items:
            number = item.get("phone_number")
            phone_id = item.get("phone_number_id") or item.get("id")
            print(f"existing: {number} id={phone_id}")
            if number == PHONE:
                patch = client.patch(
                    f"{API_BASE}/v1/convai/phone-numbers/{phone_id}",
                    headers=headers,
                    json={
                        "agent_id": agent_id,
                        "outbound_trunk_config": trunk,
                        "label": LABEL,
                    },
                )
                print(f"PATCH -> {patch.status_code}")
                print(patch.text[:800])
                if patch.status_code < 400:
                    save_env("ELEVENLABS_PHONE_NUMBER_ID", str(phone_id))
                    save_env("PLIVO_PHONE_NUMBER", PHONE)
                    print("Updated correct Plivo number; no call placed.")
                    return 0
            # Unassign wrong number from agent so outbound uses the real CLI
            if number == "+918209720200":
                unassign = client.patch(
                    f"{API_BASE}/v1/convai/phone-numbers/{phone_id}",
                    headers=headers,
                    json={"agent_id": None},
                )
                print(f"UNASSIGN old number -> {unassign.status_code}")

        create = client.post(f"{API_BASE}/v1/convai/phone-numbers", headers=headers, json=body)
        print(f"CREATE -> {create.status_code}")
        print(create.text[:1500])
        if create.status_code >= 400:
            return 3
        data = create.json()
        phone_id = data.get("phone_number_id") or data.get("id")
        if phone_id:
            save_env("ELEVENLABS_PHONE_NUMBER_ID", str(phone_id))
        save_env("PLIVO_PHONE_NUMBER", PHONE)
        print("Imported +918031006264; no call placed.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
