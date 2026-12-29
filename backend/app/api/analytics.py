"""Safety analytics and downloadable report API endpoints."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.schemas import AnalyticsOverviewOut
from app.core.security import OPERATIONAL_ROLES, get_current_user, require_roles
from app.database.models import User
from app.database.session import get_db
from app.services.analytics_service import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


def _validate_range(start_date: Optional[date], end_date: Optional[date]) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=422, detail="start_date cannot be later than end_date."
        )


@router.get("/overview", response_model=AnalyticsOverviewOut)
def get_analytics_overview(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewOut:
    """Compute real safety incident, camera, uptime, and performance analytics from SQLite."""
    _validate_range(start_date, end_date)
    data = analytics_service.compute_overview(db, start_date=start_date, end_date=end_date)
    return AnalyticsOverviewOut(**data)


@router.get("/report.csv")
def download_analytics_csv(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    """Export computed analytics metrics as formula-safe CSV."""
    _validate_range(start_date, end_date)
    data = analytics_service.compute_overview(db, start_date=start_date, end_date=end_date)
    csv_body = analytics_service.export_csv(data)
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sightguard_analytics.csv"'},
    )


@router.get("/report.json")
def download_analytics_json(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    _user: User = Depends(require_roles(*OPERATIONAL_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    """Export computed analytics metrics as structured JSON report."""
    _validate_range(start_date, end_date)
    data = analytics_service.compute_overview(db, start_date=start_date, end_date=end_date)
    json_body = analytics_service.export_json(data)
    return Response(
        content=json_body,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="sightguard_analytics.json"'},
    )
