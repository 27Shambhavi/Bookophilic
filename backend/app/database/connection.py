import logging
import os
from urllib.parse import urlparse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config.config import settings
from app.database.db import Base

logger = logging.getLogger("bookophilic.db")


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URLs (postgres:// -> postgresql://) and enforce sslmode=require for hosted DBs."""
    url = (raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql") and "sslmode=" not in url:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host and host not in ("localhost", "127.0.0.1", "::1"):
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}sslmode=require"
    return url


def _safe_sqlite_fallback(in_production: bool):
    if os.path.exists("/data") and os.path.isdir("/data"):
        sqlite_url = "sqlite:////data/bookophilic.db"
        logger.info("Using persistent SQLite database on disk: sqlite:////data/bookophilic.db")
        return create_engine(sqlite_url, connect_args={"check_same_thread": False}), True

    if in_production:
        logger.warning(
            "WARNING: DATABASE_URL is not set or unreachable in production; "
            "using ephemeral local SQLite (data will be lost on restart)."
        )
    else:
        logger.info("Using local SQLite database: sqlite:///bookophilic.db")
    sqlite_url = "sqlite:///bookophilic.db"
    return create_engine(sqlite_url, connect_args={"check_same_thread": False}), False


engine = None
DB_PERSISTENT = False
configured_url = normalize_database_url(settings.DATABASE_URL)

if not configured_url:
    engine, DB_PERSISTENT = _safe_sqlite_fallback(settings.is_production)
else:
    try:
        if configured_url.startswith("mysql"):
            test_engine = create_engine(configured_url, connect_args={"connect_timeout": 2})
            with test_engine.connect():
                pass
            engine = create_engine(configured_url, pool_pre_ping=True, pool_recycle=3600)
            DB_PERSISTENT = True
            logger.info("Connected to MySQL database successfully.")
        elif configured_url.startswith("postgresql"):
            test_engine = create_engine(configured_url, pool_pre_ping=True)
            with test_engine.connect():
                pass
            engine = test_engine
            DB_PERSISTENT = True
            logger.info("Connected to PostgreSQL database successfully.")
        elif configured_url.startswith("sqlite"):
            engine = create_engine(configured_url, connect_args={"check_same_thread": False})
            with engine.connect():
                pass
            DB_PERSISTENT = configured_url.startswith("sqlite:////data/")
            logger.info("Connected to SQLite database successfully.")
        else:
            test_engine = create_engine(configured_url)
            with test_engine.connect():
                pass
            engine = test_engine
            DB_PERSISTENT = True
            logger.info("Connected to database successfully.")
    except Exception as e:
        logger.warning("Warning: Could not connect to configured DATABASE_URL (%s); falling back to SQLite.", type(e).__name__)
        engine, DB_PERSISTENT = _safe_sqlite_fallback(settings.is_production)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
