# tests/test_booking.py
import pytest
from datetime import datetime, time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.database import Base
from app.models.staff import Staff
from app.models.service import Service
from app.models.client import Client
from app.models.user import User
from app.models.staff_schedule import StaffSchedule
from app.services.availability import get_available_slots
from app.services.booking import create_appointment


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", execution_options={"schema_translate_map": {"workspace": None}})
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def seed(db):
    client = Client(full_name="Test Client")
    staff = Staff(full_name="Test Staff", user_id=1)
    service = Service(name="Haircut", duration_minutes=30, price=200)
    db.add_all([client, staff, service])
    db.commit()
    return {"client": client, "staff": staff, "service": service}


def test_create_appointment_success(db, seed):
    appt = create_appointment(
        db,
        client_id=seed["client"].id,
        staff_id=seed["staff"].id,
        appointment_date=datetime(2026, 9, 7, 9, 0),  # a Monday
        service_ids=[seed["service"].id],
    )
    assert appt.id is not None
    assert appt.status.value == "pending"
    assert len(appt.services) == 1


def test_staff_double_booking_rejected(db, seed):
    create_appointment(
        db, client_id=seed["client"].id, staff_id=seed["staff"].id,
        appointment_date=datetime(2026, 9, 7, 9, 0), service_ids=[seed["service"].id],
    )
    with pytest.raises(ValueError, match="staff member"):
        create_appointment(
            db, client_id=seed["client"].id, staff_id=seed["staff"].id,
            appointment_date=datetime(2026, 9, 7, 9, 15),  # overlaps
            service_ids=[seed["service"].id],
        )


def test_client_double_booking_rejected(db, seed):
    other_staff = Staff(full_name="Other Staff", user_id=2)
    db.add(other_staff)
    db.commit()

    create_appointment(
        db, client_id=seed["client"].id, staff_id=seed["staff"].id,
        appointment_date=datetime(2026, 9, 7, 9, 0), service_ids=[seed["service"].id],
    )
    with pytest.raises(ValueError, match="client"):
        create_appointment(
            db, client_id=seed["client"].id, staff_id=other_staff.id,
            appointment_date=datetime(2026, 9, 7, 9, 15),  # overlaps, different staff
            service_ids=[seed["service"].id],
        )


def test_non_overlapping_bookings_both_succeed(db, seed):
    create_appointment(
        db, client_id=seed["client"].id, staff_id=seed["staff"].id,
        appointment_date=datetime(2026, 9, 7, 9, 0), service_ids=[seed["service"].id],
    )
    # starts exactly when the first one ends (30 min later) — should NOT conflict
    appt2 = create_appointment(
        db, client_id=seed["client"].id, staff_id=seed["staff"].id,
        appointment_date=datetime(2026, 9, 7, 9, 30), service_ids=[seed["service"].id],
    )
    assert appt2.id is not None


def test_availability_excludes_appointment_ending_after_midnight(db, seed):
    staff_id = seed["staff"].id
    service_id = seed["service"].id
    day = datetime(2026, 9, 7).date()
    db.add(StaffSchedule(staff_id=staff_id, day_of_week=day.weekday(), start_time=time(0), end_time=time(1)))
    db.commit()

    create_appointment(
        db, client_id=seed["client"].id, staff_id=staff_id, service_ids=[service_id, service_id],
        appointment_date=datetime.fromisoformat("2026-09-06T15:30:00+00:00"),
    )

    assert [slot.start for slot in get_available_slots(db, staff_id, service_id, day)] == [time(0, 30)]
