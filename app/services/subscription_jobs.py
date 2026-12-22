import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import Enum, and_, delete, inspect, or_, select
from sqlalchemy.dialects.postgresql import ENUM, DropEnumType
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.schema import DropSchema, DropTable

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.workspaces import workspace_schema_map, workspace_tables
from app.models.subscription import SaasSubscription, SubscriptionDeletion, SubscriptionLifecycleEvent
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User
from app.services.subscriptions import lock_subscription, record_lifecycle, schedule_deletion, workspace_access


logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def reconcile() -> int:
    """Catch up from stored due dates, processing each tenant in its own transaction."""
    cursor = 0
    failures = 0
    while True:
        with SessionLocal() as db:
            ids = list(db.scalars(select(SaasSubscription.tenant_id).join(Tenant).outerjoin(
                SubscriptionDeletion, SubscriptionDeletion.tenant_id == SaasSubscription.tenant_id,
            ).where(
                SaasSubscription.tenant_id > cursor,
                or_(and_(Tenant.status != "active", Tenant.status_since.is_not(None)), and_(
                    SaasSubscription.state == "paid", SaasSubscription.lifecycle_enabled.is_(True),
                    SaasSubscription.period_end <= utc_now(),
                )),
                SubscriptionDeletion.tenant_id.is_(None),
            ).order_by(SaasSubscription.tenant_id).limit(100)))
        if not ids:
            return failures
        for tenant_id in ids:
            try:
                with SessionLocal() as db:
                    reconcile_tenant(db, tenant_id)
            except Exception as error:
                failures += 1
                logger.error("Subscription reconciliation failed for tenant %s (%s)", tenant_id, type(error).__name__)
        cursor = ids[-1]


def reconcile_tenant(db: Session, tenant_id: int) -> None:
    tenant, subscription = lock_subscription(db, tenant_id)
    now = utc_now()
    access = workspace_access(tenant, subscription, now)
    record_lifecycle(db, tenant, access, now)
    schedule_deletion(db, tenant.id, access)
    if access.state == "past_due" and settings.SAAS_SMTP_HOST and settings.SAAS_SMTP_FROM and settings.SAAS_BILLING_URL:
        overdue_day = (now - access.overdue_at).days + 1
        day = max((int(day) for day in settings.SAAS_REMINDER_DAYS.split(",") if day and int(day) <= overdue_day), default=0)
        if day:
            reserve_reminder(db, tenant_id, access.overdue_at, day, now)
    db.commit()


def reserve_reminder(db: Session, tenant_id: int, overdue_at: datetime, day: int, now: datetime) -> None:
    kind = f"reminder_day_{day}"
    reminder = db.scalar(select(SubscriptionLifecycleEvent).filter_by(
        tenant_id=tenant_id, overdue_at=overdue_at, kind=kind,
    ))
    if reminder is not None:
        if reminder.detail["outcome"] == "sending" and datetime.fromisoformat(reminder.detail["claimed_at"]) < now - timedelta(minutes=5):
            reminder.detail = {"outcome": "uncertain", "attempts": reminder.detail["attempts"]}
        if reminder.detail["outcome"] != "retry" or datetime.fromisoformat(reminder.detail["retry_at"]) > now:
            return
    else:
        reminder = SubscriptionLifecycleEvent(
            tenant_id=tenant_id, overdue_at=overdue_at, kind=kind,
            effective_at=overdue_at + timedelta(days=day - 1), detail={"attempts": 0},
        )
        db.add(reminder)
    attempts = reminder.detail["attempts"] + 1
    reminder.detail = {"outcome": "sending", "attempts": attempts, "claimed_at": now.isoformat()}
    db.flush()
    reminder_id, tenant_id = reminder.id, reminder.tenant_id
    # A crash after SMTP accepted the message must never trigger an automatic duplicate.
    db.commit()
    tenant, subscription = lock_subscription(db, tenant_id)
    reminder = db.get(SubscriptionLifecycleEvent, reminder_id)
    now = utc_now()
    access = workspace_access(tenant, subscription, now)
    if reminder.detail["outcome"] != "sending":
        return
    if access.state != "past_due" or access.overdue_at != reminder.overdue_at:
        reminder.detail = {"outcome": "suppressed", "attempts": attempts}
        return
    owner = db.get(User, tenant.owner_id)
    if owner is None or not owner.is_active:
        reminder.detail = {"outcome": "suppressed", "attempts": attempts}
        return
    outcome = send_reminder(owner.email, access.suspension_at, reminder.id)
    reminder.detail = {"outcome": outcome, "attempts": attempts}
    if outcome == "retry":
        if attempts >= 5:
            reminder.detail = {"outcome": "failed", "attempts": attempts}
        else:
            reminder.detail = {
                "outcome": "retry", "attempts": attempts,
                "retry_at": (now + timedelta(minutes=5 * 2 ** (attempts - 1))).isoformat(),
            }


def send_reminder(recipient: str, deadline: datetime, reminder_id: int) -> str:
    sender = str(settings.SAAS_SMTP_FROM)
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Message-ID"] = f"<subscription-reminder-{reminder_id}@{sender.rsplit('@', 1)[1]}>"
    message["Subject"] = "Your subscription payment is overdue"
    message.set_content(
        f"Pay before {deadline:%Y-%m-%d %H:%M UTC} to avoid suspension.\n\n"
        f"Manage your subscription at {settings.SAAS_BILLING_URL}\n"
    )
    sending = False
    try:
        with smtplib.SMTP(settings.SAAS_SMTP_HOST, settings.SAAS_SMTP_PORT, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.SAAS_SMTP_USERNAME:
                smtp.login(settings.SAAS_SMTP_USERNAME, settings.SAAS_SMTP_PASSWORD or "")
            sending = True
            smtp.send_message(message)
            return "sent"
    except smtplib.SMTPRecipientsRefused as error:
        return "retry" if 400 <= error.recipients[recipient][0] < 500 else "failed"
    except smtplib.SMTPResponseException as error:
        if sending and not isinstance(error, (smtplib.SMTPDataError, smtplib.SMTPSenderRefused)):
            return "uncertain"
        return "retry" if 400 <= error.smtp_code < 500 else "failed"
    except (OSError, smtplib.SMTPException):
        return "uncertain" if sending else "retry"


def deletion_plan(db: Session, tenant_id: int, *, execute: bool = False) -> dict:
    tenant, subscription = lock_subscription(db, tenant_id)
    now = utc_now()
    access = workspace_access(tenant, subscription, now)
    deletion = db.get(SubscriptionDeletion, tenant_id)
    if access.state != "terminated" or deletion is None or deletion.terminated_at != access.termination_at:
        return {"tenant_id": tenant_id, "outcome": "not_scheduled"}
    if deletion.completed_at is not None:
        return {"tenant_id": tenant_id, "outcome": "completed"}

    inspector = inspect(db.connection())
    schema = tenant.schema_name
    # The tenant registry is authoritative because legacy schemas may predate the public slug.
    owned_schema = schema.startswith("tenant_") and schema not in {"tenant_", "tenant_workspace"}
    exists = owned_schema and inspector.has_schema(schema)
    tables = inspector.get_table_names(schema=schema) if exists else []
    types = [item["name"] for item in inspector.get_enums(schema=schema)] if exists else []
    sequences = inspector.get_sequence_names(schema=schema) if exists else []
    views = (
        inspector.get_view_names(schema=schema) + inspector.get_materialized_view_names(schema=schema)
        if exists else []
    )
    managed = workspace_tables()
    managed_types = {column.type.name for table in managed for column in table.columns
                     if isinstance(column.type, Enum) and column.type.native_enum}
    days = settings.SAAS_DELETION_RETENTION_DAYS
    eligible_at = max(deletion.eligible_at, access.termination_at + timedelta(days=days or 0))
    if deletion.hold_reason:
        result = "held"
    elif days is None:
        result = "policy_required"
    elif eligible_at > now:
        result = "waiting"
    elif (not owned_schema or views or set(tables) - {table.name for table in managed}
          or set(types) - managed_types):
        result = "inventory_mismatch"
    else:
        result = "ready"

    if execute:
        deletion.eligible_at = eligible_at
        deletion.outcome = result
        if result == "ready":
            try:
                with db.begin_nested():
                    connection = db.connection().execution_options(schema_translate_map=workspace_schema_map(schema))
                    if exists:
                        for table in reversed(managed):
                            if table.name in tables:
                                connection.execute(DropTable(table))
                        for name in types:
                            connection.execute(DropEnumType(ENUM(name=name, schema=schema)))
                        connection.execute(DropSchema(schema))
                    db.execute(delete(TenantMembership).where(
                        TenantMembership.tenant_id == tenant_id, TenantMembership.user_id != tenant.owner_id,
                    ))
            except SQLAlchemyError as error:
                logger.error("Deletion rolled back for tenant %s (%s)", tenant_id, type(error).__name__)
                deletion.outcome = result = "failed"
            else:
                deletion.completed_at = now
                deletion.outcome = result = "completed"
        db.commit()
    return {
        "tenant_id": tenant_id, "outcome": result, "eligible_at": eligible_at.isoformat(),
        "workspace_schema": schema, "tables": tables, "enum_types": types, "sequences": sequences, "views": views,
        "shared_cleanup": "non-owner memberships",
    }
