"""Incident detail, timeline, resolution notes, PDF/CSV reports, and consent-gated evidence APIs."""

from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.behaviour import _to_incident_out
from app.api.schemas import (
    ConsentRecordOut,
    ConsentUpdateRequest,
    EvidencePolicyOut,
    EvidencePolicyUpdateRequest,
    IncidentDetailOut,
    IncidentEvidenceOut,
    IncidentResolveRequest,
    IncidentTimelineEntryOut,
)
from app.core.security import MANAGEMENT_ROLES, OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import (
    ConsentRecord,
    DetectionEvent,
    IncidentEvidence,
    IncidentTimelineEntry,
    SafetyIncident,
    User,
)
from app.database.session import get_db
from app.services.audit_service import audit_service
from app.services.evidence_service import evidence_service
from app.services.pdf_report import build_incident_pdf, build_incidents_csv

router = APIRouter(tags=["Incidents & Evidence"])


def _build_detail(db: Session, inc: SafetyIncident) -> IncidentDetailOut:
    ev = db.get(DetectionEvent, inc.event_id) if inc.event_id else None
    base = _to_incident_out(inc, ev).model_dump()
    timeline = db.scalars(
        select(IncidentTimelineEntry)
        .where(IncidentTimelineEntry.incident_id == inc.id)
        .order_by(IncidentTimelineEntry.created_at.asc(), IncidentTimelineEntry.id.asc())
    ).all()
    evidence = db.scalars(
        select(IncidentEvidence)
        .where(IncidentEvidence.incident_id == inc.id)
        .order_by(IncidentEvidence.created_at.asc(), IncidentEvidence.id.asc())
    ).all()
    return IncidentDetailOut(
        **base,
        resolution_notes=inc.resolution_notes,
        timeline=[IncidentTimelineEntryOut.model_validate(t) for t in timeline],
        evidence_items=[IncidentEvidenceOut.model_validate(e) for e in evidence],
    )


@router.get("/api/incidents/export.csv")
def export_incidents_csv(
    risk_level: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    """Export stored safety incidents as formula-safe CSV."""
    stmt = (
        select(SafetyIncident)
        .options(joinedload(SafetyIncident.event))
        .order_by(SafetyIncident.created_at.desc(), SafetyIncident.id.desc())
    )
    if status:
        stmt = stmt.where(SafetyIncident.status == status)
    rows = db.scalars(stmt).unique().all()

    items = []
    for inc in rows:
        out = _to_incident_out(inc, inc.event).model_dump()
        out["resolution_notes"] = inc.resolution_notes or ""
        if risk_level and out["risk_level"].upper() != risk_level.upper():
            continue
        items.append(out)

    csv_text = build_incidents_csv(items)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sightguard_incidents.csv"'},
    )


@router.get("/api/incidents/{incident_id}", response_model=IncidentDetailOut)
def get_incident_detail(
    incident_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IncidentDetailOut:
    """Fetch complete incident detail, timeline, resolution notes, and attached evidence metadata."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return _build_detail(db, inc)


@router.post("/api/incidents/{incident_id}/notes", response_model=IncidentDetailOut)
def update_incident_notes(
    incident_id: int,
    payload: IncidentResolveRequest,
    current_user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> IncidentDetailOut:
    """Save incident resolution/investigation notes and append a timeline entry."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    actor = payload.actor or current_user.username
    inc.resolution_notes = payload.resolution_notes
    db.add(
        IncidentTimelineEntry(
            incident_id=inc.id,
            action="notes_updated",
            actor=actor,
            note=payload.resolution_notes,
        )
    )
    db.commit()
    db.refresh(inc)
    audit_service.log_action(
        db,
        category="incident",
        action="incident_notes_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="incident",
        resource_id=str(inc.id),
        details={"actor_note": actor},
    )
    return _build_detail(db, inc)


@router.post("/api/incidents/{incident_id}/resolve", response_model=IncidentDetailOut)
def resolve_incident_with_notes(
    incident_id: int,
    payload: Optional[IncidentResolveRequest] = Body(default=None),
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> IncidentDetailOut:
    """Resolve an incident, optionally persisting final resolution notes and timeline record."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    inc.status = "resolved"
    inc.resolved_at = datetime.now(timezone.utc)
    note_text = "Incident marked as resolved."
    actor = current_user.username
    if payload is not None:
        inc.resolution_notes = payload.resolution_notes
        note_text = f"Resolved: {payload.resolution_notes}"
        actor = payload.actor or current_user.username
    db.add(
        IncidentTimelineEntry(
            incident_id=inc.id,
            action="resolved",
            actor=actor,
            note=note_text,
        )
    )
    db.commit()
    db.refresh(inc)
    audit_service.log_action(
        db,
        category="incident",
        action="incident_resolved",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="incident",
        resource_id=str(inc.id),
        details={"incident_type": inc.incident_type, "has_notes": payload is not None},
    )
    return _build_detail(db, inc)


@router.get("/api/incidents/{incident_id}/report.pdf")
def download_incident_pdf(
    incident_id: int,
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    """Generate and download a PDF incident report from persisted records."""
    inc = db.get(SafetyIncident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    detail = _build_detail(db, inc).model_dump()
    pdf_bytes = build_incident_pdf(
        incident=detail,
        timeline=detail.get("timeline", []),
        evidence_items=detail.get("evidence_items", []),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="sightguard_incident_{incident_id}.pdf"'
        },
    )


@router.get("/api/evidence/policy", response_model=EvidencePolicyOut)
def get_evidence_policy(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidencePolicyOut:
    """Read evidence snapshot opt-in and retention policy."""
    return EvidencePolicyOut.model_validate(evidence_service.get_or_create_policy(db))


@router.put("/api/evidence/policy", response_model=EvidencePolicyOut)
def update_evidence_policy(
    payload: EvidencePolicyUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> EvidencePolicyOut:
    """Configure evidence retention days and consent-gated snapshot capture."""
    try:
        policy = evidence_service.update_policy(
            db,
            snapshot_capture_enabled=payload.snapshot_capture_enabled,
            retention_days=payload.retention_days,
            auto_purge_enabled=payload.auto_purge_enabled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit_service.log_action(
        db,
        category="config",
        action="evidence_policy_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="evidence_policy",
        details=payload.model_dump(exclude_none=True),
    )
    return EvidencePolicyOut.model_validate(policy)


@router.get("/api/evidence/consents", response_model=List[ConsentRecordOut])
def list_consents(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ConsentRecordOut]:
    """List purpose-specific privacy consent statuses."""
    rows = db.scalars(select(ConsentRecord).order_by(ConsentRecord.id)).all()
    return [ConsentRecordOut.model_validate(r) for r in rows]


@router.post("/api/evidence/consents/{purpose}", response_model=ConsentRecordOut)
def update_consent(
    purpose: str,
    payload: ConsentUpdateRequest,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> ConsentRecordOut:
    """Grant or revoke explicit consent for a specific processing purpose."""
    updated = evidence_service.set_consent(db, purpose, payload.granted)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Unknown consent purpose '{purpose}'.")
    audit_service.log_action(
        db,
        category="config",
        action="consent_updated",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="consent",
        resource_id=purpose,
        details={"granted": payload.granted},
    )
    return ConsentRecordOut.model_validate(updated)


@router.get("/api/evidence/{evidence_id}/file")
def download_evidence_file(
    evidence_id: int,
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Securely stream a consented incident snapshot verified inside the evidence directory."""
    resolved = evidence_service.get_safe_evidence_file(db, evidence_id)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Evidence item not found.")
    ev, path = resolved
    return FileResponse(path=str(path), media_type=ev.mime_type, filename=path.name)


@router.delete("/api/evidence/{evidence_id}")
def delete_evidence_item(
    evidence_id: int,
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    """Delete a stored snapshot from disk and database."""
    deleted = evidence_service.delete_evidence(db, evidence_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Evidence item not found.")
    audit_service.log_action(
        db,
        category="retention",
        action="evidence_deleted",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="evidence",
        resource_id=str(evidence_id),
    )
    return {"deleted": True}


@router.post("/api/evidence/purge-expired")
def purge_expired_evidence(
    retention_days: Optional[int] = Query(default=None, ge=0, le=3650),
    current_user: User = Depends(require_roles(*MANAGEMENT_ROLES)),
    db: Session = Depends(get_db),
) -> Dict[str, int]:
    """Purge evidence snapshots older than the configured retention period."""
    purged = evidence_service.purge_expired_evidence(db, override_days=retention_days)
    audit_service.log_action(
        db,
        category="retention",
        action="evidence_purged",
        actor_user_id=current_user.id,
        actor_username=current_user.username,
        resource_type="evidence",
        details={"purged": purged, "retention_days": retention_days},
    )
    return {"purged": purged}
