import logging
from datetime import date, timedelta
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_workspace_db, get_current_user
from app.crud import dashboard as dashboard_crud
from app.schemas.dashboard import DashboardSummaryOut, DashboardEarningsOut

router = APIRouter()
logger = logging.getLogger(__name__)


def _week_bounds(today: date) -> tuple[date, date]:
    start = today - timedelta(days=today.weekday())  # Monday
    end = start + timedelta(days=6)  # Sunday
    return start, end


def _month_bounds(today: date) -> tuple[date, date]:
    start = today.replace(day=1)
    if today.month == 12:
        next_month_start = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month_start = today.replace(month=today.month + 1, day=1)
    end = next_month_start - timedelta(days=1)
    return start, end


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
def dashboard_summary(db: Session = Depends(get_workspace_db), current_user=Depends(get_current_user)):
    started_at = perf_counter()
    today = date.today()  # TODO: use Asia/Manila-aware "today" once timezone handling is added project-wide
    week_start, week_end = _week_bounds(today)
    month_start, month_end = _month_bounds(today)

    staff_summary = dashboard_crud.get_staff_availability_summary(
        db, today, week_start, week_end, month_start, month_end
    )
    appointments_summary = dashboard_crud.get_appointment_summary(
        db, today, week_start, week_end, month_start, month_end
    )
    earnings_summary = dashboard_crud.get_earnings_summary(
        db, today, week_start, week_end, month_start, month_end
    )

    response = DashboardSummaryOut(staff=staff_summary, appointments=appointments_summary, earnings=earnings_summary)
    logger.info("Dashboard summary calculated in %.1f ms", (perf_counter() - started_at) * 1000)
    return response


@router.get("/dashboard/earnings", response_model=DashboardEarningsOut)
def dashboard_earnings(
    start_date: date,
    end_date: date,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_user),
):
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must not be after end_date")

    total = dashboard_crud.get_earnings(db, start_date, end_date)
    return DashboardEarningsOut(start_date=start_date, end_date=end_date, total_earnings=total)
