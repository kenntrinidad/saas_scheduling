from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentStatus
from app.models.payment import Payment, PaymentStatus
from app.models.staff import Staff
from app.models.staff_schedule import StaffSchedule, StaffTimeOff


def _naive(dt: datetime) -> datetime:
    """Match the existing naive query bounds for timezone-aware DB columns."""
    return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt


def _range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min), datetime.combine(end, time.max)


def _dates(start: date, end: date) -> list[date]:
    result = []
    current = start
    while current <= end:
        result.append(current)
        current += timedelta(days=1)
    return result


def get_staff_availability_summary(
    db: Session,
    today: date,
    week_start: date,
    week_end: date,
    month_start: date,
    month_end: date,
) -> dict:
    """Calculate dashboard staff metrics from a fixed number of database reads."""
    staff_ids = [row[0] for row in db.query(Staff.id).filter(Staff.is_active.is_(True)).all()]
    week_dates = _dates(week_start, week_end)
    month_dates = _dates(month_start, month_end)

    if not staff_ids:
        return {
            "available_today": 0,
            "total_staff": 0,
            "week": {"unique_available": 0, "daily": [0] * len(week_dates)},
            "month": {"unique_available": 0, "daily": [0] * len(month_dates)},
        }

    range_start = min(week_start, month_start)
    range_end = max(week_end, month_end)
    weekdays = sorted({day.weekday() for day in _dates(range_start, range_end)})

    schedules = (
        db.query(StaffSchedule.staff_id, StaffSchedule.day_of_week)
        .filter(
            StaffSchedule.staff_id.in_(staff_ids),
            StaffSchedule.is_active.is_(True),
            StaffSchedule.day_of_week.in_(weekdays),
        )
        .distinct()
        .all()
    )
    scheduled_weekdays: dict[int, set[int]] = {}
    for staff_id, weekday in schedules:
        scheduled_weekdays.setdefault(staff_id, set()).add(weekday)

    time_off_rows = (
        db.query(StaffTimeOff.staff_id, StaffTimeOff.date)
        .filter(
            StaffTimeOff.staff_id.in_(staff_ids),
            StaffTimeOff.date >= range_start,
            StaffTimeOff.date <= range_end,
        )
        .all()
    )
    time_off = {(staff_id, day) for staff_id, day in time_off_rows}

    def available_on(day: date) -> set[int]:
        weekday = day.weekday()
        return {
            staff_id
            for staff_id, staff_weekdays in scheduled_weekdays.items()
            if weekday in staff_weekdays and (staff_id, day) not in time_off
        }

    week_available = [available_on(day) for day in week_dates]
    month_available = [available_on(day) for day in month_dates]
    return {
        "available_today": len(available_on(today)),
        "total_staff": len(staff_ids),
        "week": {
            "unique_available": len(set().union(*week_available)) if week_available else 0,
            "daily": [len(staff) for staff in week_available],
        },
        "month": {
            "unique_available": len(set().union(*month_available)) if month_available else 0,
            "daily": [len(staff) for staff in month_available],
        },
    }


def _period_metrics(
    db: Session,
    model,
    status,
    periods: dict[str, tuple[date, date]],
    include_clients: bool = False,
) -> dict[str, dict[str, int]]:
    """Count matching records (and optionally distinct clients) for periods in one query."""
    outer_start = min(period[0] for period in periods.values())
    outer_end = max(period[1] for period in periods.values())
    outer_start_dt, _ = _range_bounds(outer_start, outer_end)
    _, outer_end_dt = _range_bounds(outer_start, outer_end)

    expressions = []
    for name, (period_start, period_end) in periods.items():
        period_start_dt, period_end_dt = _range_bounds(period_start, period_end)
        condition = model.appointment_date.between(_naive(period_start_dt), _naive(period_end_dt))
        expressions.append(func.count(case((condition, model.id), else_=None)).label(f"{name}_count"))
        if include_clients:
            expressions.append(
                func.count(func.distinct(case((condition, model.client_id), else_=None))).label(f"{name}_clients")
            )

    row = (
        db.query(*expressions)
        .filter(
            model.status == status,
            model.appointment_date >= _naive(outer_start_dt),
            model.appointment_date <= _naive(outer_end_dt),
        )
        .one()
    )
    values = row._mapping
    result = {}
    for name in periods:
        result[name] = {"count": int(values[f"{name}_count"] or 0)}
        if include_clients:
            result[name]["clients"] = int(values[f"{name}_clients"] or 0)
    return result


def get_appointment_summary(
    db: Session,
    today: date,
    week_start: date,
    week_end: date,
    month_start: date,
    month_end: date,
) -> dict:
    periods = {
        "today": (today, today),
        "week": (week_start, week_end),
        "month": (month_start, month_end),
    }
    metrics = _period_metrics(db, Appointment, AppointmentStatus.confirmed, periods, True)
    return {
        "confirmed_today": metrics["today"]["count"],
        "confirmed_week": metrics["week"]["count"],
        "confirmed_month": metrics["month"]["count"],
        "unique_clients_today": metrics["today"]["clients"],
        "unique_clients_week": metrics["week"]["clients"],
        "unique_clients_month": metrics["month"]["clients"],
    }


def get_earnings_summary(
    db: Session,
    today: date,
    week_start: date,
    week_end: date,
    month_start: date,
    month_end: date,
) -> dict[str, Decimal]:
    periods = {
        "today": (today, today),
        "week": (week_start, week_end),
        "month": (month_start, month_end),
    }
    range_start = min(start for start, _ in periods.values())
    range_end = max(end for _, end in periods.values())
    range_start_dt, range_end_dt = _range_bounds(range_start, range_end)

    expressions = []
    for name, (start, end) in periods.items():
        start_dt, end_dt = _range_bounds(start, end)
        condition = Payment.paid_at.between(_naive(start_dt), _naive(end_dt))
        expressions.append(
            func.coalesce(func.sum(case((condition, Payment.amount), else_=Decimal("0.00"))), Decimal("0.00")).label(name)
        )

    row = (
        db.query(*expressions)
        .filter(
            Payment.status == PaymentStatus.paid,
            Payment.paid_at >= _naive(range_start_dt),
            Payment.paid_at <= _naive(range_end_dt),
        )
        .one()
    )
    return {name: Decimal(getattr(row, name) or 0) for name in periods}


def get_earnings(db: Session, start: date, end: date) -> Decimal:
    start_dt, end_dt = _range_bounds(start, end)
    total = (
        db.query(func.coalesce(func.sum(Payment.amount), Decimal("0.00")))
        .filter(
            Payment.status == PaymentStatus.paid,
            Payment.paid_at >= _naive(start_dt),
            Payment.paid_at <= _naive(end_dt),
        )
        .scalar()
    )
    return Decimal(total or 0)
