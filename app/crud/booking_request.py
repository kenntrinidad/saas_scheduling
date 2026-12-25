# app/crud/booking_request.py
from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typing import Optional

from app.models.client import Client
from app.models.booking_request import BookingRequest, BookingRequestStatus
from app.models.appointment import AppointmentStatus
from app.models.service import Service
from app.models.staff import Staff
from app.models.user import UserId
from app.schemas.booking_request import BookingRequestApprove, BookingRequestCreate
from app.schemas.dashboard import BookingRequestSummary
from app.services.availability import get_available_slots
from app.services.booking import booking_time, stage_appointment


def summarize_booking_requests(
    db: Session, bounds: dict[str, tuple[datetime, datetime]],
) -> BookingRequestSummary:
    count = func.count()
    created = BookingRequest.created_at
    periods = [count.filter(created >= start, created < end).label(name)
               for name, (start, end) in bounds.items()]
    pending = count.filter(BookingRequest.status == BookingRequestStatus.pending).label("pending")
    result = db.execute(select(pending, *periods)).mappings().one()
    return BookingRequestSummary(**result)

def create_booking_request(
        db: Session,
        booking_request: BookingRequestCreate,
) -> BookingRequest:
    db_booking_request = BookingRequest(
        full_name=booking_request.full_name,
        phone=booking_request.phone,
        email=booking_request.email,
        preferred_time=booking_request.preferred_time,
        notes=booking_request.notes,
        status=BookingRequestStatus.pending,
    )

    db.add(db_booking_request)
    db.commit()
    db.refresh(db_booking_request)

    return db_booking_request

def get_booking_request(
        db: Session,
        booking_request_id: int,
) -> Optional[BookingRequest]:

    return (
        db.query(BookingRequest)
        .filter(BookingRequest.id == booking_request_id)
        .first()
    )

def get_booking_requests(
        db: Session,
        status: Optional[BookingRequestStatus] = None,
) -> list[BookingRequest]:
    query = db.query(BookingRequest)

    if status is not None:
        query = query.filter(BookingRequest.status == status)

    return (
        query.order_by(BookingRequest.created_at.desc())
        .all()
    )

def get_pending_booking_requests(
        db: Session,
) -> list[BookingRequest]:
    return (
        db.query(BookingRequest)
        .filter(
            BookingRequest.status == BookingRequestStatus.pending
        )
        .order_by(BookingRequest.created_at.desc())
        .all()
    )

def count_pending_booking_requests(
        db: Session,
) -> int:
    return (
        db.query(BookingRequest)
        .filter(
            BookingRequest.status == BookingRequestStatus.pending
        )
        .count()
    )

def reject_booking_request(
    db: Session,
    booking_request: BookingRequest,
    reviewed_by: UserId,
) -> BookingRequest:
    """
    Mark a booking request as rejected.
    """

    booking_request.status = BookingRequestStatus.rejected
    booking_request.reviewed_at = datetime.now().astimezone()
    booking_request.reviewed_by = reviewed_by

    db.commit()
    db.refresh(booking_request)

    return booking_request

def find_or_create_client_from_request(db: Session, req: BookingRequest) -> Client:
    client = None

    if req.email:
        client = db.query(Client).filter(func.lower(Client.email) == req.email.lower()).first()

    if client is None and req.phone:
        client = (
            db.query(Client)
            .filter(Client.contacts == req.phone)
            .first()
        )

    if client is None:
        client = Client(
            full_name=req.full_name,
            contacts=req.phone,
            email=req.email,
            notes=req.notes,
        )
        db.add(client)

    return client


def approve_booking_request(
    db: Session,
    booking_request: BookingRequest,
    reviewed_by: UserId,
    approval: BookingRequestApprove,
) -> BookingRequest:
    """Save approval, the requesting client, and the appointment in one transaction."""
    if booking_request.status != BookingRequestStatus.pending:
        raise ValueError("Only pending requests can be approved")

    staff = db.get(Staff, approval.staff_id)
    if staff is None or not staff.is_active:
        raise ValueError("Select an active staff member")
    service = db.get(Service, approval.service_id)
    if service is None or not service.is_active:
        raise ValueError("Select an active service")

    start = booking_time(approval.appointment_date)
    slots = get_available_slots(db, staff.id, service.id, start.date())
    if not any(slot.start == start.time() for slot in slots):
        raise ValueError("That time is no longer available for this staff member. Choose another time.")

    client = find_or_create_client_from_request(db, booking_request)
    db.flush()
    stage_appointment(
        db, client_id=client.id, staff_id=staff.id, appointment_date=start,
        service_ids=[service.id], status=AppointmentStatus.confirmed,
    )

    booking_request.status = BookingRequestStatus.approved
    booking_request.reviewed_at = datetime.now(timezone.utc)
    booking_request.reviewed_by = reviewed_by

    db.commit()
    db.refresh(booking_request)
    return booking_request
