"""SQLAlchemy engine, declarative base, and request-scoped sessions."""

from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.config import DATABASE_URL, DATA_DIR

DATA_DIR.mkdir(parents=True, exist_ok=True)

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, future=True)
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def migrate_legacy_alert_table(target_engine: Engine = engine) -> None:
    """Add fields introduced after the starter schema to an existing demo DB."""
    inspector = inspect(target_engine)
    if "alerts" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("alerts")}
    is_mysql = target_engine.dialect.name == "mysql"
    additions = {
        "line_id": "VARCHAR(40)",
        "alert_type": "VARCHAR(40) NOT NULL DEFAULT 'disruption_risk'",
        "description": "TEXT NULL" if is_mysql else "TEXT NOT NULL DEFAULT ''",
        "evidence_json": "TEXT NULL" if is_mysql else "TEXT NOT NULL DEFAULT '[]'",
        "recommended_action": "TEXT NULL" if is_mysql else "TEXT NOT NULL DEFAULT ''",
        "assigned_department": "VARCHAR(80) NOT NULL DEFAULT 'Plant Operations'",
        "assigned_role": "VARCHAR(40) NOT NULL DEFAULT 'plant_manager'",
        "updated_at": "DATETIME",
        "resolved_by": "VARCHAR(80)",
        "resolved_at": "DATETIME",
        "escalation_count": "INTEGER NOT NULL DEFAULT 0",
        "last_escalated_at": "DATETIME",
    }
    added_columns = set()
    with target_engine.begin() as connection:
        for column, definition in additions.items():
            if column not in columns:
                connection.execute(
                    text(f"ALTER TABLE alerts ADD COLUMN {column} {definition}")
                )
                added_columns.add(column)
        if "message" in columns:
            connection.execute(
                text(
                    "UPDATE alerts SET description = message "
                    "WHERE message IS NOT NULL AND "
                    "(description IS NULL OR description = '')"
                )
            )
        if is_mysql:
            for column, default in (
                ("description", ""),
                ("evidence_json", "[]"),
                ("recommended_action", ""),
            ):
                if column in added_columns:
                    connection.execute(
                        text(f"UPDATE alerts SET {column} = :value WHERE {column} IS NULL"),
                        {"value": default},
                    )
                    connection.execute(
                        text(f"ALTER TABLE alerts MODIFY COLUMN {column} TEXT NOT NULL")
                    )
        connection.execute(
            text("UPDATE alerts SET status = UPPER(status) WHERE status != UPPER(status)")
        )
        connection.execute(
            text("UPDATE alerts SET severity = UPPER(severity) WHERE severity != UPPER(severity)")
        )
        connection.execute(
            text("UPDATE alerts SET updated_at = created_at WHERE updated_at IS NULL")
        )


def get_db() -> Generator:
    """Yield a database session and always close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
