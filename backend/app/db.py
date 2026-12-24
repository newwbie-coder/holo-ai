"""Database startup. PostgreSQL is preferred. A local SQLite file is the fallback."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import ROOT, Settings
from app.models import Base

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, engine: Engine, kind: str) -> None:
        self.engine = engine
        self.kind = kind
        self.session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def session(self) -> Session:
        return self.session_factory()


def _sqlite_engine(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(
        f"sqlite+pysqlite:///{path.as_posix()}",
        connect_args={"check_same_thread": False},
    )


def open_database(settings: Settings) -> Database:
    url = make_url(settings.database_url)
    if url.drivername.startswith("postgresql"):
        engine = create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 3},
        )
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            Base.metadata.create_all(engine)
            logger.info("Using PostgreSQL for voice-lab records")
            return Database(engine, "postgresql")
        except Exception:
            logger.warning("PostgreSQL is unavailable. Voice-lab records will use local SQLite.")
            engine.dispose()
    sqlite_path = ROOT / "data" / "lab.sqlite"
    engine = _sqlite_engine(sqlite_path)
    Base.metadata.create_all(engine)
    logger.info("Using SQLite at %s", sqlite_path)
    return Database(engine, "sqlite")
