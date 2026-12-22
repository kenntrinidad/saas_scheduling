from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from app.models.user import UserId


class AccessOut(BaseModel):
    allowed: bool
    state: str
    status_mode: Literal["automatic", "manual"] = "automatic"
    reason: str | None = None
    period_end: datetime | None = None
    overdue_at: datetime | None = None
    suspension_at: datetime | None = None
    archive_at: datetime | None = None
    termination_at: datetime | None = None
    can_read: bool = False
    can_export: bool = False
    can_renew: bool = True
    can_request_support: bool = False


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
    support_request_id: int | None = Field(default=None, gt=0)


class PaymentConfirmation(BaseModel):
    paid_on: date
    support_request_id: int | None = Field(default=None, gt=0)


class ReasonIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class SupportRequestIn(BaseModel):
    kind: Literal["recovery", "export"]


class SupportReviewIn(ReasonIn):
    approve: bool


class SupportRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: Literal["recovery", "export"]
    status: str
    created_at: datetime


class DeletionHoldIn(ReasonIn):
    held: bool


class DeletionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    eligible_at: datetime
    completed_at: datetime | None
    hold_reason: str | None
    outcome: str


class LifecycleEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    effective_at: datetime
    detail: dict


class TrialIn(ReasonIn):
    period_end: AwareDatetime


class WorkspaceStateIn(ReasonIn):
    suspended: bool | None = None
    status: Literal["automatic", "active", "past_due", "suspended", "archived", "terminated"] | None = None

    @model_validator(mode="after")
    def one_status_input(self):
        if (self.suspended is None) == (self.status is None):
            raise ValueError("Provide either status or suspended")
        return self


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
