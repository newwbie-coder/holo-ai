"""Rotate the Plivo SIP credential password and store it in .env.

Prints no secret values.
"""

from __future__ import annotations

import secrets
import string
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import read_env_file  # noqa: E402

CREDENTIAL_UUID = "2f3ca5a7-e6d0-448c-8b51-5e2851bee5a2"


def make_password() -> str:
    alphabet = string.ascii_letters + string.digits
    special = "~!@#$%^&*()_+"
    return "".join(secrets.choice(alphabet) for _ in range(15)) + secrets.choice(special)


def save_password(path: Path, password: str) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    written = False
    out: list[str] = []
    for row in lines:
        key = row.split("=", 1)[0].strip() if "=" in row and not row.strip().startswith("#") else ""
        if key == "PLIVO_SIP_PASSWORD":
            out.append(f"PLIVO_SIP_PASSWORD='{password}'")
            written = True
        else:
            out.append(row)
    if not written:
        out.append(f"PLIVO_SIP_PASSWORD='{password}'")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def redacted(text: str, password: str) -> str:
    if password:
        text = text.replace(password, "[redacted]")
    return text[:500]


def main() -> int:
    path = ROOT / ".env"
    env = read_env_file(path)
    reuse = "--reuse" in sys.argv
    password = env.get("PLIVO_SIP_PASSWORD", "") if reuse else make_password()
    if not reuse:
        save_password(path, password)
        env = read_env_file(path)
    saved = env.get("PLIVO_SIP_PASSWORD", "")
    if saved != password:
        print("env_save_failed")
        return 1

    auth_id = env.get("PLIVO_AUTH_ID", "").strip()
    auth_token = env.get("PLIVO_AUTH_TOKEN", "").strip()
    url = f"https://api.plivo.com/v1/Account/{auth_id}/Zentrunk/Credential/{CREDENTIAL_UUID}/"
    with httpx.Client(timeout=30.0, auth=(auth_id, auth_token)) as client:
        response = client.post(url, json={"username": "DineshJain", "password": saved})
        print(f"update_status={response.status_code}")
        try:
            body = response.json()
        except ValueError:
            body = {}
        print(f"update_message={body.get('message', '')}")
        if response.status_code >= 400:
            print(f"update_error={redacted(response.text, saved)}")
        check = client.get(url)
        print(f"get_status={check.status_code}")
        payload = check.json() if check.status_code == 200 else {}
        obj = payload.get("object") or payload
        print(f"cred_name={obj.get('name', '')}")
        print(f"cred_username={obj.get('username', '')}")
    print(f"password_saved_in_env={bool(read_env_file(path).get('PLIVO_SIP_PASSWORD'))}")
    print(f"password_length={len(saved)}")
    return 0 if response.status_code < 400 else 2


if __name__ == "__main__":
    raise SystemExit(main())
