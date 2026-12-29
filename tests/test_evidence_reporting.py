"""Unit and integration tests for Commit 6 incident evidence, retention, PDF & CSV reporting."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from app.activity.behaviour import BehaviourConfig
from app.core.config import get_settings
import app.database.session as db_session
from app.database.models import IncidentEvidence
from app.services.notification_service import notification_service
from app.vision.camera import camera_manager
from app.vision.shared_engine import shared_vision_engine


def _pose_inside():
    pts = {i: (0.5, 0.5, 0.0, 0.92, 0.92) for i in range(33)}
    pts[0] = (0.5, 0.16, 0.0, 0.92, 0.92)
    pts[11] = (0.45, 0.27, 0.0, 0.92, 0.92)
    pts[12] = (0.55, 0.27, 0.0, 0.92, 0.92)
    pts[23] = (0.47, 0.52, 0.0, 0.92, 0.92)
    pts[24] = (0.53, 0.52, 0.0, 0.92, 0.92)
    pts[25] = (0.47, 0.72, 0.0, 0.92, 0.92)
    pts[26] = (0.53, 0.72, 0.0, 0.92, 0.92)
    pts[27] = (0.47, 0.90, 0.0, 0.92, 0.92)
    pts[28] = (0.53, 0.90, 0.0, 0.92, 0.92)
    return [
        SimpleNamespace(x=x, y=y, z=z, visibility=v, presence=p)
        for i in range(33)
        for (x, y, z, v, p) in [pts[i]]
    ]


def _trigger_zone_incident(isolated_app) -> int:
    isolated_app.post(
        "/api/behaviour/config",
        json={
            "min_consecutive_frames": 2,
            "restricted_zone_polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
            "cooldown_seconds": 0.5,
        },
    )

    class _Landmarker:
        def detect(self, _mp_image):
            return SimpleNamespace(pose_landmarks=[_pose_inside()])

        def close(self):
            pass

    orig_landmarker = shared_vision_engine.pose_estimator._landmarker
    orig_loaded = shared_vision_engine.pose_estimator.model_loaded
    orig_status = shared_vision_engine.pose_estimator.status
    try:
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.pose_estimator._landmarker = _Landmarker()
        shared_vision_engine.pose_estimator.model_loaded = True
        shared_vision_engine.pose_estimator.status = "ready"

        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        cv2.circle(frame, (160, 120), 30, (255, 200, 100), -1)
        ok, buf = cv2.imencode(".jpg", frame)
        assert ok
        raw_jpeg = buf.tobytes()

        with isolated_app.websocket_connect("/ws/stream") as ws:
            _ = ws.receive_json()
            ws.send_bytes(raw_jpeg)
            _ = ws.receive_json()
            ws.send_bytes(raw_jpeg)
            t2 = ws.receive_json()
            inc_id = t2["profile_insights"]["behaviour_events"][0]["incident_id"]
            assert inc_id is not None
            return int(inc_id)
    finally:
        shared_vision_engine.pose_estimator._landmarker = orig_landmarker
        shared_vision_engine.pose_estimator.model_loaded = orig_loaded
        shared_vision_engine.pose_estimator.status = orig_status
        shared_vision_engine.tracker.reset()
        shared_vision_engine.behaviour_engine.reset_state()
        shared_vision_engine.behaviour_engine.update_config(BehaviourConfig().to_dict())
        camera_manager.stop()


def test_default_zero_snapshots_without_consent_and_policy_and_pdf_csv(isolated_app):
    camera_manager.stop()
    notification_service.reset_cooldowns()
    evidence_dir = Path(get_settings().resolved_evidence_dir)
    for leftover in evidence_dir.glob("incident_*.jpg"):
        leftover.unlink(missing_ok=True)

    # Default: consent is False & policy snapshot_capture_enabled is False -> zero snapshots
    inc_id = _trigger_zone_incident(isolated_app)
    assert list(evidence_dir.glob("incident_*.jpg")) == []

    detail = isolated_app.get(f"/api/incidents/{inc_id}").json()
    assert detail["evidence_items"] == []
    assert len(detail["timeline"]) >= 1

    # Save notes & resolve with notes
    notes_res = isolated_app.post(
        f"/api/incidents/{inc_id}/notes",
        json={"resolution_notes": "Verified laboratory operator posture.", "actor": "manager"},
    )
    assert notes_res.status_code == 200
    assert notes_res.json()["resolution_notes"] == "Verified laboratory operator posture."

    resolve_res = isolated_app.post(
        f"/api/incidents/{inc_id}/resolve",
        json={"resolution_notes": "Confirmed benign entry.", "actor": "manager"},
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == "resolved"
    assert len(resolve_res.json()["timeline"]) >= 3

    # Download valid PDF report
    pdf_res = isolated_app.get(f"/api/incidents/{inc_id}/report.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_res.content

    # Download CSV export
    csv_res = isolated_app.get("/api/incidents/export.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Confirmed benign entry." in csv_res.text


def test_consented_snapshot_secure_access_retention_purge_and_deletion(isolated_app):
    camera_manager.stop()
    notification_service.reset_cooldowns()
    evidence_dir = Path(get_settings().resolved_evidence_dir)
    for leftover in evidence_dir.glob("incident_*.jpg"):
        leftover.unlink(missing_ok=True)

    # Grant consent ONLY without enabling policy -> still blocked!
    c_res = isolated_app.post("/api/evidence/consents/incident_snapshots", json={"granted": True})
    assert c_res.status_code == 200
    assert c_res.json()["granted"] is True
    inc1 = _trigger_zone_incident(isolated_app)
    assert isolated_app.get(f"/api/incidents/{inc1}").json()["evidence_items"] == []

    # Enable snapshot policy as well -> now single snapshot is captured
    p_res = isolated_app.put(
        "/api/evidence/policy",
        json={"snapshot_capture_enabled": True, "retention_days": 7},
    )
    assert p_res.status_code == 200
    assert p_res.json()["snapshot_capture_enabled"] is True
    assert p_res.json()["retention_days"] == 7

    inc2 = _trigger_zone_incident(isolated_app)
    detail2 = isolated_app.get(f"/api/incidents/{inc2}").json()
    assert len(detail2["evidence_items"]) == 1
    ev_id = detail2["evidence_items"][0]["id"]

    # Secure evidence fetch works
    file_res = isolated_app.get(f"/api/evidence/{ev_id}/file")
    assert file_res.status_code == 200
    assert file_res.headers["content-type"] == "image/jpeg"
    assert len(file_res.content) > 100

    # Delete evidence removes file & DB row
    del_res = isolated_app.delete(f"/api/evidence/{ev_id}")
    assert del_res.status_code == 200
    assert isolated_app.get(f"/api/evidence/{ev_id}/file").status_code == 404
    assert list(evidence_dir.glob("incident_*.jpg")) == []

    # Test retention purge on aged snapshot
    inc3 = _trigger_zone_incident(isolated_app)
    ev3_id = isolated_app.get(f"/api/incidents/{inc3}").json()["evidence_items"][0]["id"]
    with db_session.SessionLocal() as db:
        row = db.get(IncidentEvidence, ev3_id)
        assert row is not None
        row.created_at = datetime.now(timezone.utc) - timedelta(days=10)
        db.commit()

    purge_res = isolated_app.post("/api/evidence/purge-expired?retention_days=7")
    assert purge_res.status_code == 200
    assert purge_res.json()["purged"] == 1
    assert list(evidence_dir.glob("incident_*.jpg")) == []
