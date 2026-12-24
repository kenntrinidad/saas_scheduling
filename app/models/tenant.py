from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    booking_contact_phone = Column(String(16), nullable=True)
    booking_contact_email = Column(String(254), nullable=True)
    slug = Column(String(220), unique=True, index=True, nullable=False)
    schema_name = Column(String(63), unique=True, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    status = Column(String(30), nullable=False, default="active", server_default="active")
    status_since = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TenantMembership(Base):
    __tablename__ = "tenant_memberships"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    tenant = relationship(Tenant)
