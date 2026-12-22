from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_owner, get_current_tenant, get_db, get_platform_admin
from app.core.config import settings
from app.models.subscription import (
    PlatformAudit, SaasPayment, SaasPlan, SaasSubscription, SubscriptionDeletion, SubscriptionLifecycleEvent,
)
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.subscription import (
    AccessOut, AdminWorkspaceOut, AdminWorkspacesOut, AuditOut, BillingOut, DeletionHoldIn, DeletionOut,
    LifecycleEventOut, PaymentConfirmation, PaymentOut, PaymentSubmission, ReasonIn, SupportRequestIn, SupportRequestOut,
    SupportReviewIn, TrialIn, WorkspaceStateIn,
)
from app.services import subscriptions as billing
from app.services import subscription_records as records


router = APIRouter(prefix="/billing")
admin = APIRouter(prefix="/admin", dependencies=[Depends(get_platform_admin)])


@router.get("", response_model=BillingOut)
def read_billing(
    response: Response,
    offset: int = Query(0, ge=0),
    owner: User = Depends(get_current_owner),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    subscription = db.get(SaasSubscription, tenant.id)
    plan = db.get(SaasPlan, subscription.plan_id if subscription else 1)
    if plan is None:
        raise HTTPException(status_code=503, detail="Billing is unavailable")
    return BillingOut(
        access=billing.workspace_access(tenant, subscription),
        plan=plan,
        support_email=settings.SAAS_SUPPORT_EMAIL,
        payments=billing.payments_for(db, tenant.id, offset),
    )


@router.post("/payments", response_model=PaymentOut, status_code=201)
def submit_payment(
    submission: PaymentSubmission,
    owner: User = Depends(get_current_owner),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    return billing.submit_payment(db, tenant.id, owner.id, submission.reference, submission.support_request_id)


@router.get("/records/{category}")
def page_records(
    category: str, response: Response, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
    _owner: User = Depends(get_current_owner), tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    return records.page_records(db, tenant.id, category, offset, limit)


@router.post("/export")
def export_records(
    request_id: int | None = Query(None, gt=0),
    owner: User = Depends(get_current_owner), tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    return records.export_records(db, tenant.id, owner.id, request_id)


@router.get("/support", response_model=list[SupportRequestOut])
def owner_support_requests(
    _owner: User = Depends(get_current_owner), tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    subscription = db.get(SaasSubscription, tenant.id)
    return records.list_requests(db, tenant, subscription)


@router.post("/support", response_model=SupportRequestOut)
def request_support(
    payload: SupportRequestIn,
    owner: User = Depends(get_current_owner), tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    return records.create_request(db, tenant.id, owner.id, payload.kind)


@admin.get("/workspaces", response_model=AdminWorkspacesOut)
def list_workspaces(
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    pending_count = select(func.count(SaasPayment.id)).where(
        SaasPayment.tenant_id == Tenant.id, SaasPayment.state == "pending",
    ).scalar_subquery()
    query = select(Tenant, User.email, SaasSubscription, pending_count).join(
        User, User.id == Tenant.owner_id,
    ).outerjoin(SaasSubscription, SaasSubscription.tenant_id == Tenant.id)
    if q.strip():
        query = query.where(or_(Tenant.name.icontains(q.strip(), autoescape=True),
                                User.email.icontains(q.strip(), autoescape=True)))
    rows = db.execute(query.order_by(Tenant.id.desc()).offset(offset).limit(limit + 1)).all()
    return AdminWorkspacesOut(
        items=[
            AdminWorkspaceOut(id=tenant.id, name=tenant.name, owner_email=email, status=tenant.status,
                              access=billing.workspace_access(tenant, subscription), pending_payments=pending)
            for tenant, email, subscription, pending in rows[:limit]
        ],
        has_more=len(rows) > limit,
    )


def _check_workspace(db: Session, tenant_id: int) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return tenant


@admin.get("/workspaces/{tenant_id}/payments", response_model=list[PaymentOut])
def list_payments(tenant_id: int, offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    _check_workspace(db, tenant_id)
    return billing.payments_for(db, tenant_id, offset)


@admin.get("/workspaces/{tenant_id}/audit", response_model=list[AuditOut])
def list_audit(tenant_id: int, offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    _check_workspace(db, tenant_id)
    return db.scalars(select(PlatformAudit).where(PlatformAudit.tenant_id == tenant_id)
                      .order_by(PlatformAudit.id.desc()).offset(offset).limit(20)).all()


@admin.post("/workspaces/{tenant_id}/payments/{payment_id}/confirm", response_model=PaymentOut)
def confirm_payment(
    tenant_id: int, payment_id: int, confirmation: PaymentConfirmation,
    actor: User = Depends(get_platform_admin), db: Session = Depends(get_db),
):
    return billing.confirm_payment(
        db, tenant_id, payment_id, actor.id, confirmation.paid_on, confirmation.support_request_id,
    )


@admin.get("/workspaces/{tenant_id}/support", response_model=list[SupportRequestOut])
def admin_support_requests(tenant_id: int, db: Session = Depends(get_db)):
    tenant = _check_workspace(db, tenant_id)
    subscription = db.get(SaasSubscription, tenant_id)
    return records.list_requests(db, tenant, subscription)


@admin.patch("/workspaces/{tenant_id}/support/{request_id}", response_model=SupportRequestOut)
def review_support_request(
    tenant_id: int, request_id: int, payload: SupportReviewIn,
    actor: User = Depends(get_platform_admin), db: Session = Depends(get_db),
):
    return records.review_request(db, tenant_id, request_id, actor.id, payload.approve, payload.reason)


@admin.get("/workspaces/{tenant_id}/deletion", response_model=DeletionOut | None)
def read_deletion(tenant_id: int, db: Session = Depends(get_db)):
    _check_workspace(db, tenant_id)
    return db.get(SubscriptionDeletion, tenant_id)


@admin.get("/workspaces/{tenant_id}/lifecycle", response_model=list[LifecycleEventOut])
def list_lifecycle_events(tenant_id: int, db: Session = Depends(get_db)):
    _check_workspace(db, tenant_id)
    return db.scalars(select(SubscriptionLifecycleEvent).filter_by(tenant_id=tenant_id).order_by(
        SubscriptionLifecycleEvent.effective_at.desc(), SubscriptionLifecycleEvent.id.desc(),
    ).limit(30)).all()


@admin.patch("/workspaces/{tenant_id}/deletion", response_model=DeletionOut)
def change_deletion_hold(
    tenant_id: int, payload: DeletionHoldIn, actor: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
):
    billing.lock_subscription(db, tenant_id)
    deletion = db.get(SubscriptionDeletion, tenant_id)
    if deletion is None or deletion.completed_at is not None:
        raise HTTPException(status_code=409, detail="There is no pending deletion")
    deletion.hold_reason = payload.reason if payload.held else None
    deletion.outcome = "held" if payload.held else "scheduled"
    db.add(PlatformAudit(actor_id=actor.id, tenant_id=tenant_id, action="deletion_hold_updated",
                         reason=payload.reason, changes={"held": payload.held}))
    db.commit()
    return deletion


@admin.post("/workspaces/{tenant_id}/payments/{payment_id}/reject", response_model=PaymentOut)
def reject_payment(
    tenant_id: int, payment_id: int, rejection: ReasonIn,
    actor: User = Depends(get_platform_admin), db: Session = Depends(get_db),
):
    return billing.reject_payment(db, tenant_id, payment_id, actor.id, rejection.reason)


@admin.post("/workspaces/{tenant_id}/trial", response_model=AccessOut)
def grant_trial(
    tenant_id: int, trial: TrialIn,
    actor: User = Depends(get_platform_admin), db: Session = Depends(get_db),
):
    return billing.grant_trial(db, tenant_id, actor.id, trial.period_end, trial.reason)


@admin.patch("/workspaces/{tenant_id}/status", response_model=AccessOut)
def change_workspace_state(
    tenant_id: int, state: WorkspaceStateIn,
    actor: User = Depends(get_platform_admin), db: Session = Depends(get_db),
):
    return billing.change_workspace_state(db, tenant_id, actor.id, state.reason,
                                          status=state.status, suspended=state.suspended)
