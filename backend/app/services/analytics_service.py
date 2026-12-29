"""Database-backed safety analytics, measured performance metrics, and report exports."""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timezone
import io
import json
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.behaviour import _to_incident_out
from app.database.models import DetectionEvent, MonitoringSession, SafetyIncident
from app.vision.shared_engine import shared_vision_engine


def _parse_date_bounds(
    start_date: Optional[date],
    end_date: Optional[date],
) -> tuple[Optional[datetime], Optional[datetime]]:
    start_dt = (
        datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        if start_date is not None
        else None
    )
    end_dt = (
        datetime.combine(end_date, time.max, tzinfo=timezone.utc)
        if end_date is not None
        else None
    )
    return start_dt, end_dt


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _csv_safe(value: Any) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


class AnalyticsService:
    """Computes genuine analytics strictly from SQLite records and CV telemetry."""

    def compute_overview(
        self,
        db: Session,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        start_dt, end_dt = _parse_date_bounds(start_date, end_date)

        inc_stmt = (
            select(SafetyIncident)
            .options(joinedload(SafetyIncident.event))
            .order_by(SafetyIncident.created_at.asc())
        )
        if start_dt is not None:
            inc_stmt = inc_stmt.where(SafetyIncident.created_at >= start_dt)
        if end_dt is not None:
            inc_stmt = inc_stmt.where(SafetyIncident.created_at <= end_dt)
        incidents = list(db.scalars(inc_stmt).unique().all())

        sess_stmt = select(MonitoringSession).order_by(MonitoringSession.started_at.asc())
        if start_dt is not None:
            sess_stmt = sess_stmt.where(MonitoringSession.started_at >= start_dt)
        if end_dt is not None:
            sess_stmt = sess_stmt.where(MonitoringSession.started_at <= end_dt)
        sessions = list(db.scalars(sess_stmt).all())

        risk_counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
        trends_map: Dict[str, Dict[str, int]] = {}
        cam_incidents: Dict[str, Dict[str, int]] = {}
        event_type_counts: Dict[str, int] = {}
        confidences: List[float] = []

        resolved_count = 0
        pending_count = 0
        acknowledged_count = 0

        for inc in incidents:
            ev = inc.event
            out = _to_incident_out(inc, ev)

            if inc.status == "resolved":
                resolved_count += 1
            else:
                pending_count += 1
                if inc.status == "acknowledged":
                    acknowledged_count += 1

            risk_key = out.risk_level if out.risk_level in risk_counts else "MEDIUM"
            risk_counts[risk_key] += 1

            created_utc = _ensure_utc(inc.created_at) or datetime.now(timezone.utc)
            day_key = created_utc.strftime("%Y-%m-%d")
            bucket = trends_map.setdefault(
                day_key, {"total": 0, "resolved": 0, "high_risk": 0}
            )
            bucket["total"] += 1
            if inc.status == "resolved":
                bucket["resolved"] += 1
            if risk_key == "HIGH":
                bucket["high_risk"] += 1

            cam_entry = cam_incidents.setdefault(
                out.camera_id,
                {"incidents": 0, "open_incidents": 0, "sessions": 0, "frames": 0},
            )
            cam_entry["incidents"] += 1
            if inc.status != "resolved":
                cam_entry["open_incidents"] += 1

            event_type_counts[inc.incident_type] = event_type_counts.get(inc.incident_type, 0) + 1
            if out.confidence > 0:
                confidences.append(out.confidence)

        now_utc = datetime.now(timezone.utc)
        total_uptime_sec = 0.0
        total_frames = 0
        fps_values: List[float] = []
        active_sessions = 0

        for sess in sessions:
            started = _ensure_utc(sess.started_at) or now_utc
            ended = _ensure_utc(sess.ended_at) or (now_utc if sess.status == "active" else started)
            total_uptime_sec += max(0.0, (ended - started).total_seconds())
            total_frames += int(sess.frames_processed or 0)
            if sess.avg_fps and sess.avg_fps > 0:
                fps_values.append(float(sess.avg_fps))
            if sess.status == "active":
                active_sessions += 1

            cam_key = sess.camera_id or f"{sess.camera_source}:{sess.device_index}"
            cam_entry = cam_incidents.setdefault(
                cam_key,
                {"incidents": 0, "open_incidents": 0, "sessions": 0, "frames": 0},
            )
            cam_entry["sessions"] += 1
            cam_entry["frames"] += int(sess.frames_processed or 0)

        vision_status = shared_vision_engine.get_status()

        return {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "total_incidents": len(incidents),
            "resolved_incidents": resolved_count,
            "pending_incidents": pending_count,
            "acknowledged_incidents": acknowledged_count,
            "risk_distribution": [
                {"risk_level": k, "count": v} for k, v in risk_counts.items()
            ],
            "trends_by_date": [
                {"date": day, **vals} for day, vals in sorted(trends_map.items())
            ],
            "camera_analytics": [
                {"camera_id": cid, **vals} for cid, vals in sorted(cam_incidents.items())
            ],
            "event_type_distribution": [
                {"event_type": etype, "count": cnt}
                for etype, cnt in sorted(event_type_counts.items(), key=lambda x: (-x[1], x[0]))
            ],
            "monitoring_uptime_seconds": round(total_uptime_sec, 1),
            "total_sessions": len(sessions),
            "active_sessions": active_sessions,
            "total_frames_processed": total_frames,
            "avg_stream_fps": round(sum(fps_values) / len(fps_values), 2) if fps_values else 0.0,
            "performance_metrics": {
                "avg_inference_ms": float(vision_status.get("avg_inference_ms", 0.0)),
                "latest_inference_ms": float(vision_status.get("inference_ms", 0.0)),
                "inference_fps": float(vision_status.get("inference_fps", 0.0)),
                "frames_analyzed": int(vision_status.get("frames_analyzed", 0)),
                "avg_detection_confidence": (
                    round(sum(confidences) / len(confidences), 4) if confidences else 0.0
                ),
                "model_loaded": bool(vision_status.get("model_loaded", False)),
            },
        }

    def export_csv(self, overview: Dict[str, Any]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["section", "metric", "value"])
        writer.writerow(["summary", "total_incidents", _csv_safe(overview["total_incidents"])])
        writer.writerow(["summary", "resolved_incidents", _csv_safe(overview["resolved_incidents"])])
        writer.writerow(["summary", "pending_incidents", _csv_safe(overview["pending_incidents"])])
        writer.writerow(
            ["summary", "monitoring_uptime_seconds", _csv_safe(overview["monitoring_uptime_seconds"])]
        )
        writer.writerow(
            [
                "performance",
                "avg_inference_ms",
                _csv_safe(overview["performance_metrics"]["avg_inference_ms"]),
            ]
        )
        writer.writerow(
            [
                "performance",
                "avg_detection_confidence",
                _csv_safe(overview["performance_metrics"]["avg_detection_confidence"]),
            ]
        )
        for item in overview["risk_distribution"]:
            writer.writerow(["risk_distribution", _csv_safe(item["risk_level"]), _csv_safe(item["count"])])
        for item in overview["camera_analytics"]:
            writer.writerow(
                [
                    "camera_incidents",
                    _csv_safe(item["camera_id"]),
                    _csv_safe(item["incidents"]),
                ]
            )
        for item in overview["trends_by_date"]:
            writer.writerow(["daily_trend", _csv_safe(item["date"]), _csv_safe(item["total"])])
        return buf.getvalue()

    def export_json(self, overview: Dict[str, Any]) -> str:
        return json.dumps(overview, indent=2)


analytics_service = AnalyticsService()
