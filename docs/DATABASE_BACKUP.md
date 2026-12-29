# SIGHTGUARD AI — Database Backup, Archival, and Recovery Guide

SIGHTGUARD AI persists metadata, incident timelines, audit trails, consent records, and configuration state in SQLite (`sqlalchemy`), using Write-Ahead Logging (`WAL`) mode and foreign-key enforcement (`PRAGMA foreign_keys=ON`). Continuous webcam video streams are never stored in the database.

## 1. Consistent Online SQLite Backup

Because SQLite runs in `WAL` mode, copying only the main `.db` file while the backend is actively writing may omit recent transactions in `-wal`. Always use SQLite's online backup API or pause writes first:

```powershell
# Recommended online backup using Python's built-in sqlite3 backup API (zero downtime)
backend\venv\Scripts\python.exe -c "import sqlite3; src = sqlite3.connect('backend/data/sightguard.db'); dst = sqlite3.connect('backups/sightguard_backup.db'); src.backup(dst); dst.close(); src.close()"
```

If performing a filesystem copy instead, stop the Uvicorn process first or run `PRAGMA wal_checkpoint(TRUNCATE);` so `-wal` and `-shm` changes are flushed cleanly into the `.db` file.

## 2. Backup Verification and Restore

Verify database integrity before storing or restoring any backup:

```powershell
backend\venv\Scripts\python.exe -c "import sqlite3; conn = sqlite3.connect('backups/sightguard_backup.db'); print(conn.execute('PRAGMA integrity_check;').fetchone())"
```

To restore:
1. Stop the SIGHTGUARD AI backend service.
2. Back up any existing corrupted `sightguard.db`, `sightguard.db-wal`, and `sightguard.db-shm`.
3. Copy the verified backup into `DATABASE_URL` target path (default `backend/data/sightguard.db`).
4. Start the backend (`run_migrations()` applies any newer additive schema changes idempotently on startup).

## 3. Consent-Gated Evidence Snapshots

If optional incident snapshots (`ConsentRecord` + `EvidencePolicy`) are enabled, snapshots live under `backend/data/evidence/` hashed by SHA-256 and linked via `incident_evidence`. Include `backend/data/evidence/` alongside DB backups when full evidence recovery is required, and respect legal/privacy retention limits.

## 4. Safe Archival and Retention Maintenance

Administrators can inspect table/index telemetry and execute safe archival + token/log cleanup via **Privacy & Settings -> Audit & Retention** or `POST /api/audit/maintenance`:
- **Resolved Incident Archival**: Moves resolved incidents older than the configured `incident_archive_days` window into `archived_incidents`, preserving summary and resolution notes while maintaining an immutable audit entry.
- **Expired Revoked Token Cleanup**: Removes expired JWT revocation rows whose `expires_at` has already passed.
- **Audit Log Retention**: Prunes audit entries older than `audit_log_retention_days` (minimum 7 days, default 90 days) while recording the maintenance run itself.
