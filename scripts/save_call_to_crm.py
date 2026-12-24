"""Save an earlier phone call to Sangam, for calls made before saving was automatic.

    .\\.venv\\Scripts\\python scripts\\save_call_to_crm.py +91XXXXXXXXXX [how many recent calls]

Give the number of the person on the calls. Calls are taken newest last.
"""

from __future__ import annotations

import sys
from datetime import timezone
from pathlib import Path

import httpx
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.crm import caller_digits, find_lead, save_phone_call  # noqa: E402
from app.db import open_database  # noqa: E402
from app.models import ConversationSession, ExtractedAnswer  # noqa: E402
from app.qualification import QualificationCall, StoredAnswer  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2 or not caller_digits(sys.argv[1]):
        print("Usage: save_call_to_crm.py +91XXXXXXXXXX [count]")
        return 1
    number, count = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    settings = Settings.load()
    calls: list[tuple] = []
    with open_database(settings).session() as db:
        sessions = db.scalars(
            select(ConversationSession).order_by(ConversationSession.started_at.desc())
        )
        for session in sessions:
            rows = db.scalars(select(ExtractedAnswer).where(ExtractedAnswer.session_id == session.id)).all()
            if not rows:
                continue
            call = QualificationCall()
            for row in rows:
                if row.question_id == "_end":
                    call.end_reason = row.answer
                else:
                    call.answers[row.question_id] = StoredAnswer(
                        text=row.answer,
                        classification=row.confidence or "",
                        status=row.validation_status,
                    )
            calls.append((session.started_at.replace(tzinfo=timezone.utc), call))
            if len(calls) == count:
                break
    with httpx.Client(timeout=30) as client:
        for started, call in reversed(calls):
            print(f"{started:%H:%M} UTC -> lead {save_phone_call(settings, client, number, call, started)}")
        lead = find_lead(settings, client, caller_digits(number))
    if not lead:
        print("The lead was not found afterwards.")
        return 2
    print(f"Lead now: name={lead.get('name')!r} quantity={lead.get('quantity_c')!r}")
    print(lead.get("remarks_c", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
