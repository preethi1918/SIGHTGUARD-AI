"""Safe, repeatable SQLite-to-PostgreSQL data migration utility with row-count verification."""

from __future__ import annotations

import argparse
from typing import Dict, Tuple

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.migrations import run_migrations
from app.database.models import (
    ActivityRecord,
    AlertNotification,
    AnalyticsSnapshot,
    ArchivedIncident,
    AuditLog,
    ChatMessage,
    ConsentRecord,
    DataRetentionPolicy,
    DetectionEvent,
    EvidencePolicy,
    IncidentEvidence,
    IncidentTimelineEntry,
    IntelligenceProfile,
    MonitoringSession,
    NotificationSetting,
    RegisteredCamera,
    RevokedToken,
    SafetyIncident,
    SafetyProfile,
    User,
)
from app.database.session import Base, create_db_engine

# Foreign-key safe insertion order
ORDERED_MODELS = [
    User,
    IntelligenceProfile,
    RegisteredCamera,
    SafetyProfile,
    EvidencePolicy,
    NotificationSetting,
    DataRetentionPolicy,
    ConsentRecord,
    MonitoringSession,
    DetectionEvent,
    ActivityRecord,
    SafetyIncident,
    IncidentTimelineEntry,
    IncidentEvidence,
    AlertNotification,
    AnalyticsSnapshot,
    ChatMessage,
    RevokedToken,
    AuditLog,
    ArchivedIncident,
]


def transfer_database(source_url: str, target_url: str) -> Dict[str, Tuple[int, int]]:
    """Copy rows from SQLite source to PostgreSQL target idempotently and verify counts."""
    settings = get_settings()
    src_engine = create_db_engine(settings._normalize_db_url(source_url))
    dst_engine = create_db_engine(settings._normalize_db_url(target_url))

    try:
        Base.metadata.create_all(bind=dst_engine)
        run_migrations(custom_engine=dst_engine)

        report: Dict[str, Tuple[int, int]] = {}
        with Session(bind=src_engine) as src_db, Session(bind=dst_engine) as dst_db:
            for model in ORDERED_MODELS:
                rows = list(src_db.scalars(select(model)).all())
                for row in rows:
                    data = {col.name: getattr(row, col.name) for col in model.__table__.columns}
                    dst_db.merge(model(**data))
                dst_db.commit()

                if dst_engine.dialect.name == "postgresql" and "id" in model.__table__.c:
                    table_name = model.__tablename__
                    dst_db.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), "
                            f"(SELECT MAX(id) IS NOT NULL FROM {table_name}))"
                        )
                    )
                    dst_db.commit()

                src_count = len(rows)
                dst_count = len(list(dst_db.scalars(select(model)).all()))
                report[model.__tablename__] = (src_count, dst_count)
                if dst_count < src_count:
                    raise RuntimeError(
                        f"Row count mismatch for '{model.__tablename__}': src={src_count}, dst={dst_count}"
                    )
        return report
    finally:
        src_engine.dispose()
        dst_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate SIGHTGUARD AI SQLite DB to PostgreSQL.")
    parser.add_argument(
        "--source",
        default="sqlite:///./backend/data/sightguard.db",
        help="Source SQLite database URL.",
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Target direct PostgreSQL connection URL (DIRECT_DATABASE_URL).",
    )
    args = parser.parse_args()
    summary = transfer_database(args.source, args.target)
    for table_name, (src_c, dst_c) in summary.items():
        print(f"{table_name}: source={src_c}, target={dst_c}")


if __name__ == "__main__":
    main()
