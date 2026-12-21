from sqlalchemy import (
    CheckConstraint, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, func,
)
from sqlalchemy.orm import Mapped, mapped_column
from datetime import date, datetime
from decimal import Decimal

from app.core.database import Base


class PlatformAdmin(Base):
    __tablename__ = "platform_admins"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SaasPlan(Base):
    __tablename__ = "saas_plans"
    __table_args__ = (CheckConstraint("monthly_amount > 0", name="positive_monthly_amount"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(120))
    monthly_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    payment_instructions: Mapped[str] = mapped_column(Text)


class SaasSubscription(Base):
    __tablename__ = "saas_subscriptions"
    __table_args__ = (
        CheckConstraint("state IN ('legacy', 'pending', 'trial', 'paid')", name="valid_subscription_state"),
        CheckConstraint(
            "(state IN ('legacy', 'pending') AND period_start IS NULL AND period_end IS NULL) OR "
            "(state IN ('trial', 'paid') AND period_start IS NOT NULL AND period_end IS NOT NULL "
            "AND period_start < period_end)",
            name="valid_subscription_period",
        ),
    )

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("saas_plans.id"), default=1)
    state: Mapped[str] = mapped_column(String(12), default="pending")
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SaasPayment(Base):
    __tablename__ = "saas_payments"
    __table_args__ = (
        CheckConstraint("state IN ('pending', 'confirmed', 'rejected')", name="valid_saas_payment_state"),
        CheckConstraint("amount > 0", name="positive_saas_payment_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("saas_subscriptions.tenant_id"), index=True)
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reference: Mapped[str] = mapped_column(String(100))
    # Only a verified payment claims a reference across the platform.
    confirmed_reference: Mapped[str | None] = mapped_column(String(200), unique=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    state: Mapped[str] = mapped_column(String(12), default="pending")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_on: Mapped[date | None] = mapped_column(Date)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_reason: Mapped[str | None] = mapped_column(Text)


class PlatformAudit(Base):
    __tablename__ = "platform_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    changes: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
