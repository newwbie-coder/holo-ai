"""Show what Plivo recorded for recent calls, and how the number is set up. Read-only.

    .\\.venv\\Scripts\\python scripts\\plivo_calls.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402


def mask(number: object) -> str:
    text = str(number or "")
    return f"...{text[-4:]}" if len(text) > 4 else text


def main() -> None:
    settings = Settings.load()
    base = f"https://api.plivo.com/v1/Account/{settings.plivo_auth_id}"
    number = settings.plivo_phone_number.lstrip("+")
    with httpx.Client(timeout=30, auth=(settings.plivo_auth_id, settings.plivo_auth_token)) as client:
        calls = client.get(f"{base}/Call/", params={"limit": 8})
        print("calls ->", calls.status_code)
        for call in calls.json().get("objects", []):
            print(
                f"  {call.get('initiation_time')} {call.get('call_direction')} "
                f"from {mask(call.get('from_number'))} to {mask(call.get('to_number'))} "
                f"duration={call.get('call_duration')}s state={call.get('call_state')} "
                f"cause={call.get('hangup_cause_name')} code={call.get('hangup_cause_code')} "
                f"source={call.get('hangup_source')}"
            )
        trunk_calls = client.get(f"{base}/Zentrunk/Call/", params={"limit": 8})
        print("sip trunk calls ->", trunk_calls.status_code)
        if trunk_calls.status_code == 200:
            for call in trunk_calls.json().get("objects", []):
                print(
                    f"  {call.get('initiation_time')} {call.get('call_direction')} "
                    f"from {mask(call.get('from_number'))} to {mask(call.get('to_number'))} "
                    f"duration={call.get('call_duration')}s "
                    f"cause={call.get('hangup_cause_name')} code={call.get('hangup_cause_code')}"
                )
        live = client.get(f"{base}/Call/", params={"status": "live"})
        print("live calls ->", live.status_code, len(live.json().get("calls", [])))
        account = client.get(f"{base}/").json()
        for key in ("account_type", "state", "currency", "billing_mode", "cash_credits"):
            print(f"account {key}: {account.get(key, '(not reported)')}")
        info = client.get(f"{base}/Number/{number}/").json()
        for key in ("voice_enabled", "active", "type", "compliance_status", "compliance_application_id"):
            print(f"number {key}: {info.get(key, '(not reported)')}")
        linked = (info.get("application") or "").rstrip("/").rsplit("/", 1)[-1]
        app = client.get(f"{base}/Application/{linked}/").json()
        print("application:", app.get("app_name"), "enabled:", app.get("enabled"))
        compliance = client.get(f"{base}/ComplianceApplication/", params={"limit": 10})
        print("compliance ->", compliance.status_code)
        if compliance.status_code == 200:
            for row in compliance.json().get("objects", compliance.json().get("applications", [])):
                print(f"  {row.get('alias')} country={row.get('country_iso')} status={row.get('status')}")


if __name__ == "__main__":
    main()
