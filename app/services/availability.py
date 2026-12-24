from sqlalchemy.orm import Session
from datetime import date, datetime, timedelta, time
from app.crud.schedule import get_schedules_for_staff_day, is_staff_off_on
from app.crud import service as service_crud
from app.services.booking import BOOKING_TIMEZONE, booked_intervals, intervals_overlap
from app.schemas.schedule import TimeSlot


def get_available_slots(db: Session, staff_id: int, service_id: int, target_date: date) -> list[TimeSlot]:
    if is_staff_off_on(db, staff_id, target_date):
        return []

    service = service_crud.get_service(db, service_id)
    if service is None:
        raise ValueError(f"Service {service_id} not found")
    if service.duration_minutes <= 0:
        raise ValueError(f"Service {service_id} must have a positive duration")

    day_of_week = target_date.weekday()
    working_blocks = get_schedules_for_staff_day(db, staff_id, day_of_week)
    if not working_blocks:
        return []

    duration = timedelta(minutes=service.duration_minutes)
    day_start = datetime.combine(target_date, time.min, BOOKING_TIMEZONE)
    day_end = day_start + timedelta(days=1)
    booked = [interval for interval in booked_intervals(db, staff_id=staff_id, before=day_end)
              if interval[1] > day_start]
    slots: list[TimeSlot] = []

    for block in working_blocks:
        cursor = datetime.combine(target_date, block.start_time, BOOKING_TIMEZONE)
        block_end = datetime.combine(target_date, block.end_time, BOOKING_TIMEZONE)

        while cursor + duration <= block_end:
            end = cursor + duration
            if not intervals_overlap(cursor, end, booked):
                slots.append(TimeSlot(start=cursor.time(), end=end.time()))
            cursor += duration

    return slots
