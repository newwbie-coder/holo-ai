"""Show the last phone conversations saved on this PC. No secrets.

    .\\.venv\\Scripts\\python scripts\\recent_calls.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.db import open_database  # noqa: E402
from app.models import ConversationMessage, ConversationSession  # noqa: E402


def main() -> None:
    database = open_database(Settings.load())
    with database.session() as db:
        sessions = db.scalars(
            select(ConversationSession).order_by(ConversationSession.started_at.desc()).limit(3)
        ).all()
        for session in sessions:
            print(f"{session.started_at} UTC  {session.duration_seconds}s  {session.completion_status}")
            messages = db.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.session_id == session.id)
                .order_by(ConversationMessage.timestamp)
            ).all()
            spoken: list[list[str]] = []
            for message in messages:  # transcripts arrive in small pieces
                if spoken and spoken[-1][0] == message.speaker:
                    spoken[-1][1] += " " + message.content
                else:
                    spoken.append([message.speaker, message.content])
            for speaker, text in spoken:
                print(f"    {speaker}: {text}")


if __name__ == "__main__":
    main()
