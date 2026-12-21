from calendar import monthrange
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.subscription import PlatformAudit, SaasPayment, SaasPlan, SaasSubscription
from app.models.tenant import Tenant
from app.models.user import UserId
from app.schemas.subscription import AccessOut


def workspace_access(tenant: Tenant, subscription: SaasSubscription | None, now: datetime | None = None) -> AccessOut:
    now = now or datetime.now(timezone.utc)
    state = subscription.state if subscription else "pending"
    end = subscription.period_end if subscription else None
    if state in {"paid", "trial"} and (end is None or end <= now):
        state = "expired"
    if subscription and subscription.period_start and subscription.period_start > now:
        state = "pending"
    if tenant.status != "active":
        reason = f"workspace_{tenant.status}"
    elif state not in {"legacy", "paid", "trial"}:
        reason = state
    else:
        return AccessOut(allowed=True, state=state, period_end=end)
    return AccessOut(allowed=False, state=state, reason=reason, period_end=end)


def access_for(db: Session, tenant: Tenant) -> AccessOut:
    return workspace_access(tenant, db.get(SaasSubscription, tenant.id))


def require_workspace_access(db: Session, tenant: Tenant) -> None:
    access = access_for(db, tenant)
    if not access.allowed:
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


def submit_payment(db: Session, tenant_id: int, user_id: UserId, reference: str) -> SaasPayment:
    _, subscription = lock_subscription(db, tenant_id)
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


def confirm_payment(db: Session, tenant_id: int, payment_id: int, actor_id: UserId, paid_on: date) -> SaasPayment:
    _, subscription = lock_subscription(db, tenant_id)
    payment = _payment_for_review(db, tenant_id, payment_id)
    if payment.state == "confirmed":
        return payment
    if payment.state != "pending":
        raise HTTPException(status_code=409, detail="Only pending payments can be confirmed")

    now = datetime.now(timezone.utc)
    if paid_on > now.date():
        raise HTTPException(status_code=422, detail="Payment date cannot be in the future")

    before = _subscription_snapshot(subscription)
    start = max(now, subscription.period_end) if subscription.period_end else now
    end = _next_month(start.astimezone(timezone.utc))
    # The existing period remains usable until the new paid period starts.
    if subscription.period_end is None or subscription.period_end <= now:
        subscription.period_start = start
    subscription.period_end = end
    subscription.state = "paid"
    payment.state = "confirmed"
    payment.confirmed_reference = payment.reference.casefold()
    payment.reviewed_by = actor_id
    payment.reviewed_at = now
    payment.paid_on = paid_on
    payment.period_start = start
    payment.period_end = end
    _audit(db, actor_id, tenant_id, "payment_confirmed", payment.reference, {
        "payment_id": payment.id, "from": before, "to": _subscription_snapshot(subscription),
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


def change_workspace_state(db: Session, tenant_id: int, actor_id: UserId, suspended: bool, reason: str) -> AccessOut:
    tenant, subscription = lock_subscription(db, tenant_id)
    before = tenant.status
    expected, updated = ("active", "suspended") if suspended else ("suspended", "active")
    if before != expected:
        raise HTTPException(status_code=409, detail=f"Workspace must be {expected} to make this change")
    tenant.status = updated
    _audit(db, actor_id, tenant_id, f"workspace_{updated}", reason, {"from": before, "to": updated})
    db.commit()
    return workspace_access(tenant, subscription)
