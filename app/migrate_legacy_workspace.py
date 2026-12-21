"""Move the original single-business tables into a workspace selected by an operator."""

import argparse
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from app.core.database import engine
from app.core.platform_migrations import initialize_platform
from app.core.workspaces import workspace_tables
from app.crud.user import get_user_by_email
from app.models.tenant import Tenant, TenantMembership
from app.models.subscription import SaasSubscription


def migrate(owner_email: str, name: str, staff_emails: list[str]) -> str:
    if engine.dialect.name != "postgresql":
        raise ValueError("The legacy migration requires PostgreSQL")

    with Session(engine) as db, db.begin():
        connection = db.connection()
        inspector = inspect(connection)
        tables = workspace_tables()
        missing = [table.name for table in tables if not inspector.has_table(table.name, schema="public")]
        if missing:
            raise ValueError(f"Expected original tables in public. Missing tables: {', '.join(missing)}")

        initialize_platform(connection)
        owner = get_user_by_email(db, owner_email)
        if owner is None or not owner.is_active or not owner.is_owner:
            raise ValueError("Choose an active existing owner account")

        members = {owner.id: owner}
        for email in staff_emails:
            user = get_user_by_email(db, email)
            if user is None or not user.is_active:
                raise ValueError(f"Active staff account not found: {email}")
            members[user.id] = user
        for user in members.values():
            if db.get(TenantMembership, user.id) is not None:
                raise ValueError(f"Account already belongs to a workspace: {user.email}")

        slug = uuid4().hex
        tenant = Tenant(name=name, slug=slug, schema_name=f"tenant_{slug}", owner_id=owner.id)
        connection.execute(CreateSchema(tenant.schema_name))
        quote = connection.dialect.identifier_preparer.quote_identifier
        for table in tables:
            connection.exec_driver_sql(
                f"ALTER TABLE public.{quote(table.name)} SET SCHEMA {quote(tenant.schema_name)}"
            )

        db.add(tenant)
        db.flush()
        db.add(SaasSubscription(tenant_id=tenant.id, state="legacy"))
        db.add_all(TenantMembership(user_id=user_id, tenant_id=tenant.id) for user_id in members)
    return slug


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-email", required=True)
    parser.add_argument("--business-name", required=True)
    parser.add_argument("--staff-email", action="append", default=[])
    args = parser.parse_args()
    name = args.business_name.strip()
    if not 1 <= len(name) <= 200:
        parser.error("--business-name must contain 1 to 200 characters")
    try:
        slug = migrate(args.owner_email, name, args.staff_email)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(f"Legacy workspace booking path: /book/{slug}")


if __name__ == "__main__":
    main()
