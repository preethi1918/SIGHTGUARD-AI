"""Tests for PostgreSQL/Neon compatibility, startup PoseLandmarker download, and ephemeral safety."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

from app.core.config import Settings, get_settings
import app.database.session as db_session
from app.database.migrations import run_migrations
from app.database.models import SafetyIncident
from app.database.transfer_sqlite_to_postgres import transfer_database
from app.detection.pose_estimator import download_pose_landmarker_model
from app.main import lifespan
from app.vision.shared_engine import shared_vision_engine


def test_database_url_normalization_and_neon_pool_config():
    """Verify postgres:// and postgresql:// normalize cleanly to psycopg and configure Neon pooling."""
    s = Settings(
        database_url="postgres://user:pass@ep-cool-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        direct_database_url="postgresql://user:pass@ep-cool.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )
    assert s.resolved_database_url.startswith("postgresql+psycopg://")
    assert s.resolved_direct_database_url.startswith("postgresql+psycopg://")

    pg_engine = db_session.create_db_engine(s.resolved_database_url)
    try:
        assert pg_engine.dialect.name == "postgresql"
        assert pg_engine.pool._pre_ping is True
    finally:
        pg_engine.dispose()

    # Compile sample DDL under PostgreSQL dialect cleanly
    ddl = str(SafetyIncident.__table__.columns["created_at"].type.compile(dialect=postgresql.dialect()))
    assert "TIMESTAMP" in ddl.upper()


def test_idempotent_migrations_and_sqlite_transfer_verification(tmp_path):
    """Verify dialect-safe column inspection, idempotent re-run, and repeatable DB transfer."""
    src_db = tmp_path / "src.db"
    dst_db = tmp_path / "dst.db"

    src_url = f"sqlite:///{src_db.as_posix()}"
    dst_url = f"sqlite:///{dst_db.as_posix()}"

    src_engine = db_session.create_db_engine(src_url)
    try:
        run_migrations(custom_engine=src_engine)
        # Re-running migrations must be 100% idempotent
        run_migrations(custom_engine=src_engine)
        insp = inspect(src_engine)
        assert insp.has_table("safety_incidents")
        assert insp.has_table("audit_logs")
    finally:
        src_engine.dispose()

    summary = transfer_database(src_url, dst_url)
    assert summary["intelligence_profiles"][0] == summary["intelligence_profiles"][1]
    assert summary["safety_profiles"][0] == summary["safety_profiles"][1]


def test_startup_model_download_validation_and_graceful_failure(tmp_path, monkeypatch):
    """Verify AUTO_DOWNLOAD_POSE_MODEL validates payload size and falls back safely on failure."""
    target = tmp_path / "pose_landmarker_lite.task"

    # Reject corrupt tiny payloads atomically
    class _SmallResp:
        content = b"not-a-model"

        def raise_for_status(self):
            return None

    class _SmallClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, _url):
            return _SmallResp()

    import httpx

    monkeypatch.setattr(httpx, "Client", _SmallClient)
    try:
        download_pose_landmarker_model(target)
        assert False, "Expected RuntimeError for tiny invalid bundle"
    except RuntimeError:
        pass
    assert not target.exists()
    assert not target.with_suffix(".task.tmp").exists()

    # Valid sized download writes atomically without crashing
    class _ValidClient(_SmallClient):
        def get(self, _url):
            return SimpleNamespace(content=b"0" * 150_000, raise_for_status=lambda: None)

    monkeypatch.setattr(httpx, "Client", _ValidClient)
    out = download_pose_landmarker_model(target)
    assert out.exists() and out.stat().st_size == 150_000


async def test_startup_download_network_error_preserves_degraded_no_model(tmp_path, monkeypatch):
    """Verify startup continues cleanly in degraded_no_model if MediaPipe download raises."""
    db_file = tmp_path / "startup.db"
    missing_model = tmp_path / "missing_pose.task"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("POSE_MODEL_PATH", str(missing_model))
    monkeypatch.setenv("AUTO_DOWNLOAD_POSE_MODEL", "true")
    monkeypatch.setenv("EPHEMERAL_FILESYSTEM", "true")
    get_settings.cache_clear()
    db_session.reconfigure_database(get_settings().resolved_database_url)

    # Point shared engine to missing model path and fake failing downloader
    orig_path = shared_vision_engine.pose_estimator.model_path
    shared_vision_engine.pose_estimator.model_path = Path(missing_model)
    shared_vision_engine.pose_estimator.reload()

    def _boom(_dest=None):
        raise RuntimeError("network offline during startup")

    monkeypatch.setattr("app.main.download_pose_landmarker_model", _boom)

    async with lifespan(None):  # type: ignore[arg-type]
        assert shared_vision_engine.pose_estimator.status == "model_asset_missing"
        assert shared_vision_engine.pose_estimator.model_loaded is False

    shared_vision_engine.pose_estimator.model_path = orig_path
    shared_vision_engine.pose_estimator.reload()
    get_settings.cache_clear()


def test_ephemeral_filesystem_blocks_disk_snapshots_while_preserving_db_records(
    anon_client, monkeypatch
):
    """Verify EPHEMERAL_FILESYSTEM refuses permanent local snapshots while keeping metadata & capabilities honest."""
    monkeypatch.setenv("EPHEMERAL_FILESYSTEM", "true")
    get_settings.cache_clear()

    reg = anon_client.post(
        "/api/auth/register",
        json={
            "username": "ephem_admin",
            "display_name": "Ephemeral Admin",
            "password": "StrongAdminPass!123",
            "role": "administrator",
        },
    )
    assert reg.status_code == 201
    hdrs = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    caps = anon_client.get("/api/system/capabilities").json()
    assert caps["ephemeral_filesystem"] is True
    assert caps["evidence_snapshot_storage"] == "disabled_ephemeral_disk"
    assert any("ephemeral" in lim.lower() for lim in caps["limitations"])

    ready = anon_client.get("/api/health/ready").json()
    assert ready["ephemeral_filesystem"] is True
    assert ready["database_dialect"] == "sqlite"

    # Attempting to turn on local snapshot persistence on ephemeral disk is rejected
    denied = anon_client.put(
        "/api/evidence/policy",
        json={"snapshot_capture_enabled": True},
        headers=hdrs,
    )
    assert denied.status_code == 409

    # Metadata/audit state still persists normally
    policy = anon_client.get("/api/evidence/policy", headers=hdrs).json()
    assert policy["snapshot_capture_enabled"] is False
    get_settings.cache_clear()
