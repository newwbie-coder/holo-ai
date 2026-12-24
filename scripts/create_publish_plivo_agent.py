"""Create and publish the Hologram Lead Qualifier Plivo CX agent. No outbound call."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import read_env_file  # noqa: E402

FLOW_PATH = ROOT / "scripts" / "plivo_holo_qualify_flow.json"


def main() -> int:
    env = read_env_file(ROOT / ".env")
    auth_id = env.get("PLIVO_AUTH_ID", "").strip()
    auth_token = env.get("PLIVO_AUTH_TOKEN", "").strip()
    if not auth_id or not auth_token:
        print("PLIVO_AUTH_ID / PLIVO_AUTH_TOKEN missing")
        return 1
    flow = json.loads(FLOW_PATH.read_text(encoding="utf-8"))
    base = f"https://api.plivo.com/v1/Account/{auth_id}"
    auth = (auth_id, auth_token)
    headers = {"Content-Type": "application/json"}

    with httpx.Client(timeout=60.0, auth=auth, headers=headers) as client:
        create = client.post(f"{base}/AgentFlow/", json=flow)
        print(f"CREATE -> {create.status_code}")
        print(create.text[:1500])
        if create.status_code >= 400:
            return 2
        data = create.json()
        agent_uuid = data.get("agent_uuid") or (data.get("data") or {}).get("agent_uuid")
        if not agent_uuid:
            print("No agent_uuid in create response")
            return 3

        publish = client.post(f"{base}/AgentFlow/{agent_uuid}/Publish")
        print(f"PUBLISH -> {publish.status_code}")
        print(publish.text[:800])
        if publish.status_code >= 400:
            return 4

        detail = client.get(f"{base}/AgentFlow/{agent_uuid}/")
        print(f"GET -> {detail.status_code}")
        body = detail.json() if detail.status_code < 400 else {}
        state = body.get("state") or (body.get("data") or {}).get("state")
        name = body.get("name") or (body.get("data") or {}).get("name")
        print(f"name={name} state={state} agent_uuid={agent_uuid}")

        env_path = ROOT / ".env"
        text = env_path.read_text(encoding="utf-8-sig")
        line = f"PLIVO_AGENT_UUID={agent_uuid}"
        if "PLIVO_AGENT_UUID=" in text:
            rows = [
                line if row.startswith("PLIVO_AGENT_UUID=") else row
                for row in text.splitlines()
            ]
            env_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        else:
            env_path.write_text(text.rstrip() + "\n" + line + "\n", encoding="utf-8")
        print("Saved PLIVO_AGENT_UUID to .env")
        print("No call placed.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
