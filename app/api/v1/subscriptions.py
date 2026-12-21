from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_owner, get_current_tenant, get_db, get_platform_admin
from app.core.config import settings
from app.models.subscription import PlatformAudit, SaasPayment, SaasPlan, SaasSubscription
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.subscription import (
    AccessOut, AdminWorkspaceOut, AdminWorkspacesOut, AuditOut, BillingOut, PaymentConfirmation,
    PaymentOut, PaymentSubmission, ReasonIn, TrialIn, WorkspaceStateIn,
)
from app.services import subscriptions as billing


router = APIRouter(prefix="/billing")
admin = APIRouter(prefix="/admin", dependencies=[Depends(get_platform_admin)])


@router.get("", response_model=BillingOut)
def read_billing(
    offset: int = Query(0, ge=0),
    owner: User = Depends(get_current_owner),
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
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
    return billing.submit_payment(db, tenant.id, owner.id, submission.reference)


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


def _check_workspace(db: Session, tenant_id: int) -> None:
    if db.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=404, detail="Workspace not found")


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
    return billing.confirm_payment(db, tenant_id, payment_id, actor.id, confirmation.paid_on)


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
    return billing.change_workspace_state(db, tenant_id, actor.id, state.suspended, state.reason)
