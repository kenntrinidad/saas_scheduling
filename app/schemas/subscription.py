from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from app.models.user import UserId


class AccessOut(BaseModel):
    allowed: bool
    state: str
    reason: str | None = None
    period_end: datetime | None = None


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    monthly_amount: Decimal | None
    currency: str
    payment_instructions: str


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference: str
    amount: Decimal
    currency: str
    state: str
    submitted_at: datetime
    reviewed_at: datetime | None
    paid_on: date | None
    period_start: datetime | None
    period_end: datetime | None
    review_reason: str | None


class BillingOut(BaseModel):
    access: AccessOut
    plan: PlanOut
    support_email: str | None
    payments: list[PaymentOut]


class PaymentSubmission(BaseModel):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class PaymentConfirmation(BaseModel):
    paid_on: date


class ReasonIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TrialIn(ReasonIn):
    period_end: AwareDatetime


class WorkspaceStateIn(ReasonIn):
    suspended: bool


class AdminWorkspaceOut(BaseModel):
    id: int
    name: str
    owner_email: str
    status: str
    access: AccessOut
    pending_payments: int


class AdminWorkspacesOut(BaseModel):
    items: list[AdminWorkspaceOut]
    has_more: bool


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    actor_id: UserId
    action: str
    reason: str
    changes: dict
    created_at: datetime
