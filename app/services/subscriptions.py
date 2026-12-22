from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.subscription import (
    PlatformAudit, SaasPayment, SaasPlan, SaasSubscription, SubscriptionDeletion, SubscriptionLifecycleEvent,
    SubscriptionSupportRequest,
)
from app.models.tenant import Tenant
from app.models.user import UserId
from app.schemas.subscription import AccessOut


LIFECYCLE_DAYS = {"past_due": 0, "suspended": 7, "archived": 37, "terminated": 67}


def lifecycle_milestones(overdue_at: datetime) -> dict[str, datetime]:
    start = overdue_at.astimezone(timezone.utc)
    return {stage: start + timedelta(days=days) for stage, days in LIFECYCLE_DAYS.items()}


def workspace_access(tenant: Tenant, subscription: SaasSubscription | None, now: datetime | None = None,
                     *, billing_only: bool = False) -> AccessOut:
    now = now or datetime.now(timezone.utc)
    state = subscription.state if subscription else "pending"
    end = subscription.period_end if subscription else None
    overdue_at = None
    if state in {"paid", "trial"} and (end is None or end <= now):
        state = "expired"
        if subscription.state == "paid" and subscription.lifecycle_enabled and end is not None:
            overdue_at = end
    if subscription and subscription.period_start and subscription.period_start > now:
        state = "pending"
    status = "active" if billing_only else tenant.status
    manual = not billing_only and (status != "active" or tenant.status_since is not None)
    if status in LIFECYCLE_DAYS and tenant.status_since is not None:
        overdue_at = tenant.status_since - timedelta(days=LIFECYCLE_DAYS[status])
    dates = {}
    if overdue_at is not None:
        stages = lifecycle_milestones(overdue_at)
        state = next(stage for stage in reversed(stages) if stages[stage] <= now)
        dates = {
            "suspension_at": stages["suspended"], "archive_at": stages["archived"],
            "termination_at": stages["terminated"],
        }
    legacy_suspension = status == "suspended" and tenant.status_since is None
    if legacy_suspension and state not in {"archived", "terminated"}:
        state = "suspended"
    allowed = state in {"legacy", "paid", "trial", "past_due"}
    recoverable = state == "suspended"
    reason = "workspace_suspended" if legacy_suspension and recoverable else None if allowed else state
    if status not in {"active", *LIFECYCLE_DAYS}:
        allowed, recoverable, reason = False, False, f"workspace_{status}"
    return AccessOut(
        allowed=allowed, state=state, status_mode="manual" if manual else "automatic",
        reason=reason, period_end=end, overdue_at=overdue_at,
        can_read=recoverable, can_export=recoverable, can_renew=state not in {"archived", "terminated"},
        can_request_support=state == "archived", **dates,
    )


def access_for(db: Session, tenant: Tenant) -> AccessOut:
    return workspace_access(tenant, db.get(SaasSubscription, tenant.id))


def require_workspace_access(db: Session, tenant: Tenant, *, public: bool = False) -> None:
    access = access_for(db, tenant)
    if not access.allowed:
        if public:
            raise HTTPException(status_code=404, detail="Booking workspace not found",
                                headers={"Cache-Control": "no-store"})
        raise HTTPException(
            status_code=403,
            detail={"code": "workspace_access_required", "reason": access.reason},
        )


def payments_for(db: Session, tenant_id: int, offset: int = 0, limit: int = 20) -> list[SaasPayment]:
    return list(db.scalars(
        select(SaasPayment).where(SaasPayment.tenant_id == tenant_id)
        .order_by(SaasPayment.id.desc()).offset(offset).limit(limit)
    ))


def lock_subscription(db: Session, tenant_id: int) -> tuple[Tenant, SaasSubscription]:
    # All billing and lifecycle mutations take the same workspace row lock.
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update()
                       .execution_options(populate_existing=True))
    if tenant is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    subscription = db.get(SaasSubscription, tenant_id)
    if subscription is None:
        raise HTTPException(status_code=409, detail="Workspace has no subscription record")
    return tenant, subscription


def submit_payment(db: Session, tenant_id: int, user_id: UserId, reference: str,
                   support_request_id: int | None = None) -> SaasPayment:
    tenant, subscription = lock_subscription(db, tenant_id)
    access = workspace_access(tenant, subscription)
    if access.state == "archived":
        get_support_request(db, tenant_id, access.overdue_at, support_request_id, "recovery", "approved")
    elif not access.can_renew:
        raise HTTPException(status_code=409, detail="Contact support about this subscription")
    plan = db.get(SaasPlan, subscription.plan_id)
    if plan is None or plan.monthly_amount is None or not plan.payment_instructions.strip():
        raise HTTPException(status_code=409, detail="Payment instructions are not available yet")
    if db.scalar(select(SaasPayment.id).filter_by(tenant_id=tenant_id, state="pending")) is not None:
        raise HTTPException(status_code=409, detail="A payment is already awaiting review")
    if db.scalar(select(SaasPayment.id).filter_by(
        tenant_id=tenant_id, confirmed_reference=reference.casefold()
    )) is not None:
        raise HTTPException(status_code=409, detail="This payment reference has already been confirmed")

    payment = SaasPayment(
        tenant_id=tenant_id, submitted_by=user_id, reference=reference,
        amount=plan.monthly_amount, currency=plan.currency,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


def _payment_for_review(db: Session, tenant_id: int, payment_id: int) -> SaasPayment:
    payment = db.scalar(select(SaasPayment).filter_by(id=payment_id, tenant_id=tenant_id))
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment


def _audit(db: Session, actor_id: UserId, tenant_id: int, action: str, reason: str, changes: dict) -> None:
    db.add(PlatformAudit(actor_id=actor_id, tenant_id=tenant_id, action=action, reason=reason, changes=changes))


def record_lifecycle(db: Session, tenant: Tenant, access: AccessOut, now: datetime) -> None:
    if access.overdue_at is None:
        return
    stages = lifecycle_milestones(access.overdue_at)
    recorded = set(db.scalars(select(SubscriptionLifecycleEvent.kind).filter_by(
        tenant_id=tenant.id, overdue_at=access.overdue_at,
    )))
    manual_start = tenant.status_since if tenant.status in LIFECYCLE_DAYS else None
    previous = "paid"
    for kind, effective_at in stages.items():
        if effective_at > now:
            break
        if kind not in recorded and (manual_start is None or effective_at >= manual_start):
            db.add(SubscriptionLifecycleEvent(
                tenant_id=tenant.id, overdue_at=access.overdue_at,
                kind=kind, effective_at=effective_at, detail={"from": previous, "to": kind},
            ))
        previous = kind


def schedule_deletion(db: Session, tenant_id: int, access: AccessOut) -> None:
    if access.state != "terminated" or db.get(SubscriptionDeletion, tenant_id) is not None:
        return
    policy_days = settings.SAAS_DELETION_RETENTION_DAYS
    db.add(SubscriptionDeletion(
        tenant_id=tenant_id, terminated_at=access.termination_at,
        eligible_at=access.termination_at + timedelta(days=policy_days or 0),
        outcome="scheduled" if policy_days is not None else "policy_required",
    ))


def get_support_request(db: Session, tenant_id: int, overdue_at: datetime, request_id: int | None,
                        kind: str, status: str) -> SubscriptionSupportRequest:
    request = db.scalar(select(SubscriptionSupportRequest).filter_by(
        id=request_id, tenant_id=tenant_id, overdue_at=overdue_at,
        kind=kind, status=status,
    ))
    if request is None:
        raise HTTPException(status_code=409, detail=f"An {status} support request for {kind} is required")
    return request


def _subscription_snapshot(subscription: SaasSubscription) -> dict:
    return {
        "state": subscription.state,
        "period_start": subscription.period_start.isoformat() if subscription.period_start else None,
        "period_end": subscription.period_end.isoformat() if subscription.period_end else None,
    }


def _next_month(start: datetime) -> datetime:
    year = start.year + (start.month == 12)
    month = start.month % 12 + 1
    return start.replace(year=year, month=month, day=min(start.day, monthrange(year, month)[1]))


def confirm_payment(db: Session, tenant_id: int, payment_id: int, actor_id: UserId, paid_on: date,
                    support_request_id: int | None = None) -> SaasPayment:
    tenant, subscription = lock_subscription(db, tenant_id)
    payment = _payment_for_review(db, tenant_id, payment_id)
    if payment.state == "confirmed":
        return payment
    if payment.state != "pending":
        raise HTTPException(status_code=409, detail="Only pending payments can be confirmed")

    now = datetime.now(timezone.utc)
    if paid_on > now.date():
        raise HTTPException(status_code=422, detail="Payment date cannot be in the future")
    access = workspace_access(tenant, subscription, now)
    if access.state == "terminated":
        raise HTTPException(status_code=409, detail="This workspace has terminated. Refer the payment to support.")
    recovery = None
    if access.state == "archived":
        recovery = get_support_request(db, tenant_id, access.overdue_at, support_request_id, "recovery", "approved")
        if recovery.requester_id != tenant.owner_id:
            raise HTTPException(status_code=409, detail="The approved requester no longer owns this workspace")
    record_lifecycle(db, tenant, access, now)

    before = _subscription_snapshot(subscription)
    start = max(now, subscription.period_end) if subscription.period_end else now
    end = _next_month(start.astimezone(timezone.utc))
    # The existing period remains usable until the new paid period starts.
    if subscription.period_end is None or subscription.period_end <= now:
        subscription.period_start = start
    subscription.period_end = end
    subscription.state = "paid"
    subscription.lifecycle_enabled = True
    if tenant.status in LIFECYCLE_DAYS and tenant.status_since is not None:
        tenant.status, tenant.status_since = "active", None
    if recovery is not None:
        recovery.status = "completed"
    payment.state = "confirmed"
    payment.confirmed_reference = payment.reference.casefold()
    payment.reviewed_by = actor_id
    payment.reviewed_at = now
    payment.paid_on = paid_on
    payment.period_start = start
    payment.period_end = end
    _audit(db, actor_id, tenant_id, "payment_confirmed", payment.reference, {
        "payment_id": payment.id, "from": before, "to": _subscription_snapshot(subscription),
        "support_request_id": recovery.id if recovery else None,
    })
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "saas_payments_confirmed_reference_key":
            raise HTTPException(status_code=409, detail="This payment reference has already been confirmed") from error
        raise
    db.refresh(payment)
    return payment


def reject_payment(db: Session, tenant_id: int, payment_id: int, actor_id: UserId, reason: str) -> SaasPayment:
    lock_subscription(db, tenant_id)
    payment = _payment_for_review(db, tenant_id, payment_id)
    if payment.state != "pending":
        raise HTTPException(status_code=409, detail="Only pending payments can be rejected")
    payment.state = "rejected"
    payment.reviewed_by = actor_id
    payment.reviewed_at = datetime.now(timezone.utc)
    payment.review_reason = reason
    _audit(db, actor_id, tenant_id, "payment_rejected", reason, {
        "payment_id": payment.id, "reference": payment.reference, "from": "pending", "to": "rejected",
    })
    db.commit()
    db.refresh(payment)
    return payment


def grant_trial(db: Session, tenant_id: int, actor_id: UserId, period_end: datetime, reason: str) -> AccessOut:
    tenant, subscription = lock_subscription(db, tenant_id)
    now = datetime.now(timezone.utc)
    if period_end <= now:
        raise HTTPException(status_code=422, detail="Trial end must be in the future")
    if workspace_access(tenant, subscription, now).state in {"past_due", "suspended", "archived", "terminated"}:
        raise HTTPException(status_code=409, detail="A trial cannot replace an overdue paid subscription")
    if subscription.period_end and subscription.period_end > now:
        if subscription.state == "paid" or period_end < subscription.period_end:
            raise HTTPException(status_code=409, detail="A trial cannot replace or shorten current access")
    before = _subscription_snapshot(subscription)
    subscription.state = "trial"
    subscription.period_start = now
    subscription.period_end = period_end
    _audit(db, actor_id, tenant_id, "trial_granted", reason, {
        "from": before, "to": _subscription_snapshot(subscription),
    })
    db.commit()
    return workspace_access(tenant, subscription)


def change_workspace_state(db: Session, tenant_id: int, actor_id: UserId, reason: str, *,
                           status: str | None = None, suspended: bool | None = None) -> AccessOut:
    tenant, subscription = lock_subscription(db, tenant_id)
    now = datetime.now(timezone.utc)
    before = workspace_access(tenant, subscription, now)
    if before.state == "terminated" or db.get(SubscriptionDeletion, tenant_id) is not None:
        raise HTTPException(status_code=409, detail="A terminated workspace cannot change status")
    if status is None:
        expected, status = ("active", "suspended") if suspended else ("suspended", "automatic")
        if tenant.status != expected:
            raise HTTPException(status_code=409, detail=f"Workspace must be {expected} to make this change")
    if status == "active" and workspace_access(tenant, subscription, now, billing_only=True).state not in {
        "paid", "trial", "legacy",
    }:
        raise HTTPException(status_code=409, detail="Active requires a valid subscription, trial, or rollout access")
    if status == before.state and tenant.status == status and tenant.status_since is not None:
        return before
    record_lifecycle(db, tenant, before, now)
    tenant.status = "active" if status == "automatic" else status
    tenant.status_since = now if status != "automatic" and suspended is None else None
    after = workspace_access(tenant, subscription, now)
    if status == "terminated":
        record_lifecycle(db, tenant, after, now)
        schedule_deletion(db, tenant.id, after)
    _audit(db, actor_id, tenant_id, f"workspace_{tenant.status}", reason, {
        "from": before.state, "to": after.state, "selection": status,
    })
    db.commit()
    return after
