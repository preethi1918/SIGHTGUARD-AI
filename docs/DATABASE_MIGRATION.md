# SIGHTGUARD AI — SQLite to Neon PostgreSQL Migration & Rollback Plan

## 1. Architecture Summary
- **Local Development / Offline Tests:** SQLite (`DATABASE_URL="sqlite:///./backend/data/sightguard.db"`) with `WAL` mode.
- **Production Free Tier (Render Free + Neon Free PostgreSQL):**
  - `DATABASE_URL`: Neon **pooled** connection string (`postgres://` or `postgresql://` normalized cleanly to `postgresql+psycopg://`, using synchronous SQLAlchemy + `pool_pre_ping=True` and `pool_recycle=300` for Neon serverless wakeups).
  - `DIRECT_DATABASE_URL`: Neon **direct (non-pooled)** connection string used automatically during `run_migrations()` (`CREATE TABLE`, `ALTER TABLE`, `CREATE INDEX`) before disposing the temporary direct engine and switching runtime traffic to the pooled connection.

## 2. Pre-Migration Backup (Mandatory)
Before migrating existing SQLite records:
```powershell
New-Item -ItemType Directory -Force -Path backend\data\backups
backend\venv\Scripts\python.exe -c "import sqlite3; src=sqlite3.connect('backend/data/sightguard.db'); dst=sqlite3.connect('backend/data/backups/sightguard_pre_migration.db'); src.backup(dst); dst.close(); src.close()"
```

## 3. Repeatable Migration Procedure
Run using your Neon **direct** connection URL (`DIRECT_DATABASE_URL`):
```powershell
backend\venv\Scripts\python.exe -m app.database.transfer_sqlite_to_postgres --source sqlite:///./backend/data/sightguard.db --target "<DIRECT_DATABASE_URL>"
```
The utility:
1. Executes `Base.metadata.create_all` and `run_migrations` idempotently.
2. Merges records in foreign-key-safe dependency order (never dropping existing seeded profiles).
3. Resets PostgreSQL `SERIAL` sequences (`setval(pg_get_serial_sequence(...))`).
4. Verifies `target_count >= source_count` per table.

## 4. Rollback Plan
1. The SQLite backup in `backend/data/backups/` remains untouched.
2. To roll back runtime to local SQLite or previous container state, restore `DATABASE_URL="sqlite:///./backend/data/sightguard.db"`, remove `DIRECT_DATABASE_URL`, and restart Uvicorn with the preserved backup copied back to `backend/data/sightguard.db`.
3. Zero destructive DDL (`DROP TABLE`) is executed by SIGHTGUARD AI migrations.
