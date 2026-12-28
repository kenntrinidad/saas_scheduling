"""Versioned updates for the shared platform schema."""

from sqlalchemy import Column, MetaData, String, Table, insert, inspect, literal, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.workspaces import create_shared_tables
from app.models.subscription import (
    PlatformAdmin, PlatformAudit, SaasPayment, SaasPlan, SaasSubscription,
    SubscriptionDeletion, SubscriptionLifecycleEvent, SubscriptionSupportRequest,
)
from app.models.tenant import Tenant


revisions = Table("platform_schema_revisions", MetaData(), Column("revision", String(80), primary_key=True))


def init_platform_billing(connection: Connection) -> None:
    for model in (PlatformAdmin, SaasPlan, SaasSubscription, SaasPayment, PlatformAudit):
        model.__table__.create(connection)
    connection.execute(insert(SaasPlan.__table__).values(
        id=1,
        name=settings.SAAS_MONTHLY_PLAN_NAME,
        monthly_amount=settings.SAAS_MONTHLY_AMOUNT,
        currency=settings.SAAS_CURRENCY,
        payment_instructions=settings.SAAS_PAYMENT_INSTRUCTIONS,
    ))

    # Only businesses present during this revision receive rollout access.
    connection.execute(insert(SaasSubscription.__table__).from_select(
        ["tenant_id", "plan_id", "state"], select(Tenant.id, literal(1), literal("legacy")),
    ))


def add_legacy_account_fields(connection: Connection) -> None:
    columns = {column["name"] for column in inspect(connection).get_columns("users", schema="saas_sched")}
    if "is_active" not in columns:
        connection.exec_driver_sql("ALTER TABLE saas_sched.users ADD COLUMN is_active BOOLEAN")
        # Accounts with an unknown legacy status require explicit activation.
        if "status" in columns:
            connection.exec_driver_sql(
                "UPDATE saas_sched.users SET is_active = COALESCE(lower(btrim(status::text)) = 'active', false)"
            )
        else:
            connection.exec_driver_sql("UPDATE saas_sched.users SET is_active = false")
        connection.exec_driver_sql(
            "ALTER TABLE saas_sched.users ALTER COLUMN is_active SET DEFAULT true, ALTER COLUMN is_active SET NOT NULL"
        )

    if "is_owner" not in columns:
        connection.exec_driver_sql("ALTER TABLE saas_sched.users ADD COLUMN is_owner BOOLEAN")
        connection.exec_driver_sql("""
            UPDATE saas_sched.users AS account SET is_owner = EXISTS (
                SELECT 1 FROM saas_sched.tenants AS tenant WHERE tenant.owner_id = account.id
            )
        """)
        if "role" in columns:
            connection.exec_driver_sql("""
                UPDATE saas_sched.users SET is_owner = true
                WHERE lower(btrim(role::text)) IN ('owner', 'business_owner')
            """)
        connection.exec_driver_sql(
            "ALTER TABLE saas_sched.users ALTER COLUMN is_owner SET DEFAULT false, ALTER COLUMN is_owner SET NOT NULL"
        )

    if "full_name" not in columns:
        connection.exec_driver_sql("ALTER TABLE saas_sched.users ADD COLUMN full_name VARCHAR")
    if "created_at" not in columns:
        connection.exec_driver_sql("ALTER TABLE saas_sched.users ADD COLUMN created_at TIMESTAMPTZ")
        connection.exec_driver_sql("ALTER TABLE saas_sched.users ALTER COLUMN created_at SET DEFAULT now()")


def add_subscription_lifecycle(connection: Connection) -> None:
    connection.exec_driver_sql(
        "ALTER TABLE saas_sched.saas_subscriptions "
        "ADD COLUMN IF NOT EXISTS lifecycle_enabled BOOLEAN NOT NULL DEFAULT true"
    )
    connection.exec_driver_sql(
        "UPDATE saas_sched.saas_subscriptions SET lifecycle_enabled = false "
        "WHERE state = 'paid' AND period_end <= CURRENT_TIMESTAMP"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_saas_subscriptions_lifecycle_due "
        "ON saas_sched.saas_subscriptions (period_end, tenant_id) WHERE state = 'paid' AND lifecycle_enabled"
    )
    for model in (SubscriptionLifecycleEvent, SubscriptionSupportRequest, SubscriptionDeletion):
        model.__table__.create(connection, checkfirst=True)


def add_manual_lifecycle(connection: Connection) -> None:
    connection.exec_driver_sql("ALTER TABLE saas_sched.tenants ADD COLUMN IF NOT EXISTS status_since TIMESTAMPTZ")


def restore_manual_active_selection(connection: Connection) -> None:
    connection.exec_driver_sql("""
        UPDATE saas_sched.tenants AS tenant
        SET status_since = recent.created_at
        FROM (
            SELECT DISTINCT ON (tenant_id) tenant_id, created_at, changes
            FROM saas_sched.platform_audit
            WHERE action IN (
                'workspace_active', 'workspace_past_due', 'workspace_suspended',
                'workspace_archived', 'workspace_terminated'
            )
            ORDER BY tenant_id, id DESC
        ) AS recent
        WHERE tenant.id = recent.tenant_id AND tenant.status = 'active'
          AND tenant.status_since IS NULL AND recent.changes ->> 'selection' = 'active'
    """)


def add_account_mobile(connection: Connection) -> None:
    connection.exec_driver_sql("""
        ALTER TABLE saas_sched.users
        ADD COLUMN IF NOT EXISTS mobile_number VARCHAR(16),
        ADD COLUMN IF NOT EXISTS session_version INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS sms_sent_at TIMESTAMPTZ
    """)


def add_booking_contact(connection: Connection) -> None:
    connection.exec_driver_sql("""
        ALTER TABLE saas_sched.tenants
        ADD COLUMN IF NOT EXISTS booking_contact_phone VARCHAR(16),
        ADD COLUMN IF NOT EXISTS booking_contact_email VARCHAR(254)
    """)


def relocate_platform_tables(connection: Connection) -> None:
    connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS saas_sched")
    inspector = inspect(connection)
    legacy_tables = set(inspector.get_table_names(schema="public"))
    destination_tables = set(inspector.get_table_names(schema="saas_sched"))
    platform_tables = (
        "users", "tenants", "tenant_memberships", "platform_admins",
        "platform_audit", "platform_schema_revisions", "saas_payments",
        "saas_plans", "saas_subscriptions", "subscription_deletions",
        "subscription_lifecycle_events", "subscription_support_requests",
    )
    for table in platform_tables:
        if table not in legacy_tables:
            continue
        if table in destination_tables:
            raise RuntimeError(f"Cannot move public.{table}: saas_sched.{table} already exists")
        connection.exec_driver_sql(f"ALTER TABLE public.{table} SET SCHEMA saas_sched")


def initialize_platform(connection: Connection) -> None:
    connection.execute(text("SELECT pg_advisory_xact_lock(845773112)"))
    relocate_platform_tables(connection)
    create_shared_tables(connection)
    revisions.create(connection, checkfirst=True)

    for revision, apply in (
        ("0001_platform_subscriptions", init_platform_billing),
        ("0002_legacy_account_fields", add_legacy_account_fields),
        ("0003_subscription_lifecycle", add_subscription_lifecycle),
        ("0004_manual_lifecycle", add_manual_lifecycle),
        ("0005_manual_active_selection", restore_manual_active_selection),
        ("0006_account_mobile", add_account_mobile),
        ("0007_booking_contact", add_booking_contact),
    ):
        if connection.scalar(select(revisions.c.revision).where(revisions.c.revision == revision)) is None:
            apply(connection)
            connection.execute(revisions.insert().values(revision=revision))

    if settings.SAAS_MONTHLY_AMOUNT is not None:
        values = {
            "name": settings.SAAS_MONTHLY_PLAN_NAME,
            "monthly_amount": settings.SAAS_MONTHLY_AMOUNT,
            "currency": settings.SAAS_CURRENCY,
            "payment_instructions": settings.SAAS_PAYMENT_INSTRUCTIONS,
        }
        connection.execute(pg_insert(SaasPlan.__table__).values(id=1, **values).on_conflict_do_update(
            index_elements=[SaasPlan.id], set_=values,
        ))
