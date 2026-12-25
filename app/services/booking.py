from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models.appointment import Appointment, AppointmentService, AppointmentStatus
from app.models.service import Service
from app.crud import service as service_crud

# Statuses that still "occupy" a time slot — cancelled/no-show appointments
# free up that slot for rebooking.
ACTIVE_STATUSES = (AppointmentStatus.pending, AppointmentStatus.confirmed, AppointmentStatus.completed)
BOOKING_TIMEZONE = timezone(timedelta(hours=8))

def booking_time(value: datetime) -> datetime:
    if value.utcoffset() is None:
        return value.replace(tzinfo=BOOKING_TIMEZONE)
    return value.astimezone(BOOKING_TIMEZONE)

def _total_duration_minutes(db: Session, service_ids: list[int]) -> int:
    total = 0
    for sid in service_ids:
        svc = service_crud.get_service(db, sid)
        if svc is None:
            raise ValueError(f"Service {sid} not found")
        if svc.duration_minutes <= 0:
            raise ValueError(f"Service {sid} must have a positive duration")
        total += svc.duration_minutes
    return total


def booked_intervals(
    db: Session, *, before: datetime, staff_id: int | None = None, client_id: int | None = None,
    exclude_appointment_id: int | None = None,
) -> list[tuple[datetime, datetime]]:
    query = (
        select(Appointment.appointment_date, func.coalesce(func.sum(Service.duration_minutes), 0))
        .select_from(Appointment)
        .outerjoin(AppointmentService, AppointmentService.appointment_id == Appointment.id)
        .outerjoin(Service, Service.id == AppointmentService.service_id)
        .where(Appointment.status.in_(ACTIVE_STATUSES), Appointment.appointment_date < before)
        .group_by(Appointment.id, Appointment.appointment_date)
    )
    if staff_id is not None:
        query = query.where(Appointment.staff_id == staff_id)
    if client_id is not None:
        query = query.where(Appointment.client_id == client_id)
    if exclude_appointment_id is not None:
        query = query.where(Appointment.id != exclude_appointment_id)

    intervals = []
    for start, minutes in db.execute(query):
        start = booking_time(start)
        # Keep legacy appointments with missing or invalid service durations occupied at their start.
        intervals.append((start, start + timedelta(minutes=max(1, minutes))))
    return intervals


def intervals_overlap(start: datetime, end: datetime, booked: list[tuple[datetime, datetime]]) -> bool:
    return any(start < booked_end and booked_start < end for booked_start, booked_end in booked)


def ensure_slot_available(
    db: Session, *, staff_id: int, client_id: int, start: datetime, end: datetime,
    exclude_appointment_id: int | None = None,
) -> None:
    staff_bookings = booked_intervals(db, before=end, staff_id=staff_id, exclude_appointment_id=exclude_appointment_id)
    if intervals_overlap(start, end, staff_bookings):
        raise ValueError("This staff member already has an appointment that overlaps this time")
    client_bookings = booked_intervals(db, before=end, client_id=client_id, exclude_appointment_id=exclude_appointment_id)
    if intervals_overlap(start, end, client_bookings):
        raise ValueError("This client already has an appointment that overlaps this time")


def ensure_appointment_can_be_reopened(db: Session, appointment: Appointment) -> None:
    start = booking_time(appointment.appointment_date)
    service_ids = [link.service_id for link in appointment.services]
    end = start + timedelta(minutes=max(1, _total_duration_minutes(db, service_ids)))
    ensure_slot_available(db, staff_id=appointment.staff_id, client_id=appointment.client_id,
                          start=start, end=end, exclude_appointment_id=appointment.id)

def stage_appointment(
    db: Session, *, client_id: int, staff_id: int, appointment_date: datetime,
    service_ids: list[int], status: AppointmentStatus = AppointmentStatus.pending,
) -> Appointment:
    duration = _total_duration_minutes(db, service_ids)
    start = booking_time(appointment_date)
    end = start + timedelta(minutes=duration)
    ensure_slot_available(db, staff_id=staff_id, client_id=client_id, start=start, end=end)

    appointment = Appointment(
        client_id=client_id,
        staff_id=staff_id,
        appointment_date=start,
        status=status,
    )
    db.add(appointment)
    db.flush()  # get appointment.id before committing, for the join rows

    for sid in service_ids:
        db.add(AppointmentService(appointment_id=appointment.id, service_id=sid))
    return appointment


def create_appointment(db: Session, *, client_id: int, staff_id: int,
                       appointment_date: datetime, service_ids: list[int]) -> Appointment:
    appointment = stage_appointment(db, client_id=client_id, staff_id=staff_id,
                                    appointment_date=appointment_date, service_ids=service_ids)
    db.commit()
    db.refresh(appointment)
    return appointment

def get_appointment(db: Session, appointment_id: int) -> Appointment | None:
    return db.query(Appointment).filter(
        Appointment.id == appointment_id
    ).first()
