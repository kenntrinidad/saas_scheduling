from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum
from app.core.database import WorkspaceRecord


class AppointmentStatus(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"


class Appointment(WorkspaceRecord):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("workspace.clients.id"), nullable=False)
    staff_id = Column(Integer, ForeignKey("workspace.staff.id"), nullable=False)
    appointment_date = Column(DateTime(timezone=True), nullable=False)
    status = Column(Enum(AppointmentStatus, inherit_schema=True), default=AppointmentStatus.pending, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    services = relationship("AppointmentService", back_populates="appointment", cascade="all, delete-orphan")


class AppointmentService(WorkspaceRecord):
    __tablename__ = "appointment_services"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("workspace.appointments.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("workspace.services.id"), nullable=False)

    appointment = relationship("Appointment", back_populates="services")