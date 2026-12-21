"""Versioned updates for the shared platform schema."""

from sqlalchemy import Column, MetaData, String, Table, insert, literal, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.workspaces import create_shared_tables
from app.models.subscription import PlatformAdmin, PlatformAudit, SaasPayment, SaasPlan, SaasSubscription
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


def initialize_platform(connection: Connection) -> None:
    connection.execute(text("SELECT pg_advisory_xact_lock(845773112)"))
    create_shared_tables(connection)
    revisions.create(connection, checkfirst=True)

    revision = "0001_platform_subscriptions"
    if connection.scalar(select(revisions.c.revision).where(revisions.c.revision == revision)) is None:
        init_platform_billing(connection)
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
