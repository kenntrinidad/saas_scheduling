from uuid import uuid4

from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from app.core.database import Base
from app.core.user_layout import match_existing_user_layout
from app.models.subscription import SaasSubscription
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User


def workspace_tables():
    return [table for table in Base.metadata.sorted_tables if table.schema == "workspace"]


def create_shared_tables(connection):
    match_existing_user_layout(connection)
    for model in (User, Tenant, TenantMembership):
        model.__table__.create(connection, checkfirst=True)


def workspace_schema_map(schema_name: str) -> dict:
    return {None: "saas_sched", "workspace": schema_name}


def provision_workspace(db: Session, owner: User, name: str) -> Tenant:
    key = uuid4().hex
    tenant = Tenant(name=name, slug=key, schema_name=f"tenant_{key}", owner_id=owner.id)
    connection = db.connection()
    connection.execute(CreateSchema(tenant.schema_name))
    connection.execution_options(schema_translate_map=workspace_schema_map(tenant.schema_name))
    Base.metadata.create_all(connection, tables=workspace_tables(), checkfirst=False)
    db.add(tenant)
    db.flush()
    db.add(TenantMembership(user_id=owner.id, tenant_id=tenant.id))
    db.add(SaasSubscription(tenant_id=tenant.id))
    return tenant


def workspace_session(db: Session, tenant: Tenant, *, session_class: type[Session] = Session) -> Session:
    bind = db.get_bind().execution_options(schema_translate_map=workspace_schema_map(tenant.schema_name))
    # Release the shared connection before checking out a workspace connection.
    # Auth dependencies may still read their already-loaded user and tenant fields.
    db.expunge_all()
    db.rollback()
    return session_class(bind=bind)
