from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from app.core.config import settings
import os

def _make_engine():
    os.makedirs(os.path.dirname(settings.resolved_db_path), exist_ok=True)
    connect_args = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(
        f"sqlite:///{settings.resolved_db_path}",
        connect_args=connect_args,
        pool_pre_ping=True,
    )

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragmas(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()
    return eng

engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def rebind_engine():
    """Recreate engine/session after settings change (used by tests)."""
    global engine, SessionLocal
    try:
        engine.dispose()
    except Exception:
        pass
    engine = _make_engine()
    SessionLocal.configure(bind=engine)
    return engine
