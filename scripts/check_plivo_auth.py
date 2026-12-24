"""Verify Plivo Auth ID/Token. Does not place calls."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import read_env_file  # noqa: E402


def main() -> int:
    env = read_env_file(ROOT / ".env")
    auth_id = env.get("PLIVO_AUTH_ID", "").strip()
    auth_token = env.get("PLIVO_AUTH_TOKEN", "").strip()
    if not auth_id or not auth_token:
        print("PLIVO_AUTH_ID or PLIVO_AUTH_TOKEN missing")
        return 1

    auth = (auth_id, auth_token)
    with httpx.Client(timeout=30.0, auth=auth) as client:
        account = client.get(f"https://api.plivo.com/v1/Account/{auth_id}/")
        print(f"ACCOUNT -> {account.status_code}")
        if account.status_code != 200:
            print(account.text[:800])
            return 2
        data = account.json()
        safe = {
            k: data.get(k)
            for k in (
                "account_type",
                "city",
                "country",
                "timezone",
                "auto_recharge",
                "cash_credits",
                "resource_uri",
            )
            if k in data
        }
        # Prefer non-sensitive fields only
        for k in ("account_type", "city", "country", "timezone"):
            if k in data:
                print(f"{k}={data.get(k)}")
        print(f"cash_credits_present={'cash_credits' in data}")

        numbers = client.get(
            f"https://api.plivo.com/v1/Account/{auth_id}/Number/",
            params={"limit": 20},
        )
        print(f"NUMBERS -> {numbers.status_code}")
        if numbers.status_code == 200:
            for item in numbers.json().get("objects", []):
                print(
                    "number=",
                    item.get("number"),
                    "type=",
                    item.get("type"),
                    "region=",
                    item.get("region"),
                    "app=",
                    item.get("application"),
                )

        # Probe agent-related endpoints without creating anything destructive
        probes = [
            f"https://api.plivo.com/v1/Account/{auth_id}/Agent/",
            f"https://api.plivo.com/v1/Account/{auth_id}/AIAgent/",
            "https://api.plivo.com/v1/Agent",
            "https://ai.plivo.com/v1/agents",
        ]
        for url in probes:
            try:
                response = client.get(url)
                print(f"PROBE {url} -> {response.status_code} {response.text[:160]!r}")
            except Exception as exc:  # noqa: BLE001
                print(f"PROBE {url} -> ERR {exc}")

        trunks = client.get(f"https://api.plivo.com/v1/Account/{auth_id}/Zentrunk/Trunk/")
        print(f"TRUNKS -> {trunks.status_code}")
        if trunks.status_code == 200:
            payload = trunks.json()
            objects = payload.get("objects") or payload.get("trunks") or []
            if isinstance(objects, dict):
                objects = [objects]
            for item in objects[:10]:
                print(
                    "trunk=",
                    item.get("name") or item.get("trunk_id"),
                    "dir=",
                    item.get("trunk_direction"),
                    "domain=",
                    item.get("trunk_domain"),
                    "secure=",
                    item.get("secure"),
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
