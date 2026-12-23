from sqlalchemy import Column, Integer, String, Boolean, DateTime
from sqlalchemy.sql import func
from app.core.database import Base


UserId = int | str


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    mobile_number = Column(String(16), nullable=True)
    session_version = Column(Integer, nullable=False, default=0, server_default="0")
    sms_sent_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, default=True)
    is_owner = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
