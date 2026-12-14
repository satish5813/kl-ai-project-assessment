from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

_url = config.DATABASE_URL
for _prefix in ("postgres://", "postgresql://"):  # accept the common spellings; use the psycopg 3 driver
    if _url.startswith(_prefix):
        _url = "postgresql+psycopg://" + _url[len(_prefix):]
IS_SQLITE = _url.startswith("sqlite")
if IS_SQLITE:
    engine = create_engine(_url, connect_args={"check_same_thread": False, "timeout": 60})

    @event.listens_for(engine, "connect")
    def _sqlite_settings(connection, _record):
        # WAL lets readers carry on while one review is writing; several reviews then share the file safely.
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=60000")
        cursor.close()
else:
    engine = create_engine(_url, pool_size=config.DB_POOL, max_overflow=config.DB_POOL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def now() -> datetime:
    """Current time in UTC, stored without tzinfo."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") + "Z" if value else None


def parse_iso(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401

    try:
        Base.metadata.create_all(engine)
    except Exception:  # several server processes starting together can both try to create the tables
        Base.metadata.create_all(engine)
    # Columns added after the first release; older databases get them here.
    from sqlalchemy import inspect, text
    have = {c["name"] for c in inspect(engine).get_columns("teams")}
    if "stack" not in {c["name"] for c in inspect(engine).get_columns("submissions")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE submissions ADD COLUMN stack JSON"))
    with engine.begin() as conn:
        for name, ddl in (("batch", "VARCHAR(40) DEFAULT ''"), ("project_title", "VARCHAR(200) DEFAULT ''"),
                          ("leader_id", "INTEGER")):
            if name not in have:
                conn.execute(text(f"ALTER TABLE teams ADD COLUMN {name} {ddl}"))
        # Every team needs a leader: the first student in it, unless the admin chose one.
        conn.execute(text("UPDATE teams SET leader_id = (SELECT MIN(id) FROM users WHERE users.team_id = teams.id "
                          "AND users.role = 'student') WHERE leader_id IS NULL"))
