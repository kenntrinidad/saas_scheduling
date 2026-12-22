"""API and migration acceptance checks against an explicitly selected empty PostgreSQL database."""

import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema


TEST_DATABASE = os.getenv("SAAS_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE, reason="Set SAAS_TEST_DATABASE_URL to an empty PostgreSQL database")
PASSWORD = "local-test-password"


def api(app, method, path, *, body=None, token=None, form=False):
    async def run():
        route, _, query = path.partition("?")
        headers = []
        if token:
            headers.append((b"authorization", f"Bearer {token}".encode()))
        payload = b""
        if body is not None:
            content_type = "application/x-www-form-urlencoded" if form else "application/json"
            headers.append((b"content-type", content_type.encode()))
            payload = (urlencode(body) if form else json.dumps(body)).encode()
        messages = []

        async def receive():
            return {"type": "http.request", "body": payload}

        async def send(message):
            messages.append(message)

        await app({
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
            "method": method, "scheme": "http", "path": f"/api/v1{route}",
            "root_path": "", "query_string": query.encode(), "headers": headers,
            "client": ("local", 10000), "server": ("local", 80),
        }, receive, send)
        return messages[0]["status"], json.loads(b"".join(item.get("body", b"") for item in messages[1:]))

    return asyncio.run(run())


def call(app, method, path, status, **kwargs):
    received, result = api(app, method, path, **kwargs)
    assert received == status, (method, path, received, result)
    return result


def login(app, email):
    return call(app, "POST", "/auth/login", 200, form=True, body={
        "username": email, "password": PASSWORD,
    })["access_token"]


def enroll(app, name):
    email = f"{name.lower()}@example.com"
    account = call(app, "POST", "/auth/register", 201, body={
        "email": email, "business_name": name, "password": PASSWORD,
    })
    return account["workspace"], login(app, email)


def test_platform_billing_lifecycle(monkeypatch):
    from app.core.config import settings
    from app.core.database import Base, engine
    from app.core.security import hash_password
    from app.core.workspaces import create_shared_tables, workspace_schema_map, workspace_tables
    from app.models.client import Client
    from app.models.subscription import SaasSubscription, SubscriptionLifecycleEvent
    from app.models.tenant import Tenant, TenantMembership
    from app.models.user import User

    if engine.url != make_url(TEST_DATABASE) or engine.dialect.name != "postgresql":
        pytest.fail("DATABASE_URL must match SAAS_TEST_DATABASE_URL on a disposable PostgreSQL database")
    if inspect(engine).get_table_names(schema="public"):
        pytest.fail("The selected acceptance-test database must have an empty public schema")

    monkeypatch.setattr(settings, "SAAS_MONTHLY_AMOUNT", Decimal("450.00"))
    monkeypatch.setattr(settings, "SAAS_CURRENCY", "PHP")
    monkeypatch.setattr(settings, "SAAS_PAYMENT_INSTRUCTIONS", "Local test instructions")
    password_hash = hash_password(PASSWORD)

    # Build a workspace from the version before billing was introduced.
    text_user_ids = os.getenv("SAAS_TEST_TEXT_USER_IDS") == "1"
    required_timestamps = text_user_ids and os.getenv("SAAS_TEST_STRICT_USER_TIMESTAMPS") == "1"
    timestamp_columns = ", created_at, updated_at" if required_timestamps else ""
    timestamp_values = ", now(), now()" if required_timestamps else ""
    timestamp_ddl = ", created_at TIMESTAMPTZ NOT NULL, updated_at TIMESTAMPTZ NOT NULL" if required_timestamps else ""
    with engine.begin() as connection:
        if text_user_ids:
            connection.execute(text(f"""
                CREATE TABLE public.users (
                    id VARCHAR(36) PRIMARY KEY,
                    username VARCHAR(36) UNIQUE NOT NULL,
                    email VARCHAR UNIQUE NOT NULL,
                    password_hash VARCHAR NOT NULL,
                    role VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    must_change_password BOOLEAN NOT NULL {timestamp_ddl}
                )
            """))
        create_shared_tables(connection)
        connection.execute(CreateSchema("tenant_existing_check"))
        connection.execution_options(schema_translate_map=workspace_schema_map("tenant_existing_check"))
        Base.metadata.create_all(connection, tables=workspace_tables(), checkfirst=False)
    with Session(engine) as db, db.begin():
        if text_user_ids:
            legacy_user_id = "legacy-active-user"
            db.execute(text(f"""
                INSERT INTO public.users (id, username, email, password_hash, role, status, must_change_password {timestamp_columns})
                VALUES
                    (:id, 'existing', 'existing@example.com', :hash, 'owner', 'active', false {timestamp_values}),
                    ('legacy-disabled-user', 'disabled', 'disabled@example.com', :hash, 'owner', 'suspended', false {timestamp_values})
            """), {"id": legacy_user_id, "hash": password_hash})
        else:
            legacy_account = User(email="existing@example.com", hashed_password=password_hash, is_owner=True)
            db.add(legacy_account)
            db.flush()
            legacy_user_id = legacy_account.id
        legacy = Tenant(name="Existing", slug="existing-link", schema_name="tenant_existing_check", owner_id=legacy_user_id)
        db.add(legacy)
        db.flush()
        db.add(TenantMembership(user_id=legacy_user_id, tenant_id=legacy.id))
    with Session(engine.execution_options(schema_translate_map=workspace_schema_map("tenant_existing_check"))) as db, db.begin():
        db.add(Client(full_name="Existing client"))

    if text_user_ids:
        from app.core.platform_migrations import init_platform_billing, revisions

        # Match the deployed failure where billing tables exist but account fields do not.
        with engine.begin() as connection:
            revisions.create(connection)
            init_platform_billing(connection)
            connection.execute(revisions.insert().values(revision="0001_platform_subscriptions"))

    from app.main import app
    from app.core.platform_migrations import initialize_platform
    from app.platform_admin import check_admin_account, grant_admin

    assert grant_admin("admin@example.com", new_password=PASSWORD)
    assert not grant_admin("admin@example.com")
    with pytest.raises(ValueError, match="No account"):
        check_admin_account("missing@example.com")
    with pytest.raises(ValueError, match="no Platform Admin grant"):
        check_admin_account("existing@example.com")
    monkeypatch.setattr("app.platform_admin.getpass", lambda _: "incorrect-password")
    with pytest.raises(ValueError, match="password does not match"):
        check_admin_account("admin@example.com")
    monkeypatch.setattr("app.platform_admin.getpass", lambda _: PASSWORD)
    check_admin_account("admin@example.com")
    admin = login(app, "admin@example.com")
    me = call(app, "GET", "/auth/me", 200, token=admin)
    assert me["is_platform_admin"] and me["workspace"] is None
    assert isinstance(me["id"], str if text_user_ids else int)
    if required_timestamps:
        with Session(engine) as db:
            created, updated = db.execute(text("SELECT created_at, updated_at FROM public.users WHERE id = :id"),
                                         {"id": me["id"]}).one()
        assert created is not None and updated >= created
    legacy_token = login(app, "existing@example.com")
    legacy_session = call(app, "GET", "/auth/me", 200, token=legacy_token)
    assert legacy_session["workspace_access"]["state"] == "legacy"
    assert legacy_session["is_active"] and legacy_session["is_owner"]
    if text_user_ids:
        assert legacy_session["id"] == legacy_user_id
        call(app, "POST", "/auth/login", 401, form=True, body={"username": "disabled@example.com", "password": PASSWORD})
    assert call(app, "GET", "/clients/1", 200, token=legacy_token)["full_name"] == "Existing client"
    call(app, "GET", "/public/existing-link/booking", 200)

    first, owner = enroll(app, "First")
    second, other = enroll(app, "Second")
    p1 = f"/admin/workspaces/{first['id']}"
    p2 = f"/admin/workspaces/{second['id']}"
    public = f"/public/{first['slug']}"
    call(app, "GET", "/clients", 403, token=owner)
    call(app, "GET", f"{public}/booking", 404)
    call(app, "GET", "/admin/workspaces", 403, token=owner)
    with Session(engine) as db, db.begin():
        staff_account = User(email="staff@example.com", hashed_password=password_hash)
        db.add(staff_account)
        db.flush()
        db.add(TenantMembership(user_id=staff_account.id, tenant_id=first["id"]))
    staff = login(app, "staff@example.com")
    call(app, "GET", "/admin/workspaces", 403, token=staff)
    call(app, "GET", "/billing", 403, token=staff)
    call(app, "GET", "/clients", 403, token=staff)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["state"] == "pending"
    call(app, "GET", "/admin/workspaces", 200, token=admin)
    # Re-running the migration must preserve the new signups' pending access.
    with engine.begin() as connection:
        initialize_platform(connection)
    call(app, "GET", "/clients", 403, token=owner)

    payment = call(app, "POST", "/billing/payments", 201, token=owner, body={"reference": "FIRST-001"})
    assert payment["amount"] == "450.00" and payment["state"] == "pending"
    assert call(app, "GET", "/billing", 200, token=other)["payments"] == []
    call(app, "POST", "/billing/payments", 409, token=owner, body={"reference": "FIRST-002"})
    call(app, "GET", f"{public}/booking", 404)
    confirm_path = f"{p1}/payments/{payment['id']}/confirm"
    paid_date = {"paid_on": datetime.now(timezone.utc).date().isoformat()}
    call(app, "POST", confirm_path, 403, token=owner, body=paid_date)
    call(app, "POST", f"{p2}/payments/{payment['id']}/confirm", 404, token=admin, body=paid_date)

    # Repeat the confirmation concurrently to exercise the workspace lock.
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(call, app, "POST", confirm_path, 200, token=admin, body=paid_date) for _ in range(2)]
        approved, repeat = [job.result() for job in jobs]
    assert repeat["period_end"] == approved["period_end"]
    assert len(call(app, "GET", f"{p1}/audit", 200, token=admin)) == 1
    call(app, "GET", f"{public}/booking", 200)
    call(app, "POST", f"{public}/booking-requests", 201, body={
        "full_name": "Booking for First", "phone": "1234", "preferred_time": "2030-01-01T09:00:00+08:00",
    })
    call(app, "GET", "/clients", 200, token=staff)
    staff_info = call(app, "GET", "/auth/me", 200, token=staff)
    profile = call(app, "POST", "/staff", 201, token=owner, body={"full_name": "Same workspace", "user_id": str(staff_info["id"])})
    assert profile["user_id"] == staff_info["id"]
    call(app, "GET", "/clients", 403, token=other)
    assert call(app, "GET", "/payments", 200, token=owner) == []

    renewal = call(app, "POST", "/billing/payments", 201, token=owner, body={"reference": "FIRST-002"})
    renewed = call(app, "POST", f"{p1}/payments/{renewal['id']}/confirm", 200, token=admin, body=paid_date)
    assert renewed["period_start"] == approved["period_end"]
    assert renewed["period_end"] > renewed["period_start"]

    call(app, "PATCH", f"{p1}/status", 200, token=admin, body={"suspended": True, "reason": "Test suspension"})
    call(app, "GET", f"{public}/booking", 404)
    call(app, "GET", "/booking-requests", 403, token=owner)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["reason"] == "workspace_suspended"
    assert call(app, "GET", "/billing/records/booking_requests", 200, token=owner)["items"]
    assert call(app, "POST", "/billing/export", 200, token=owner)["records"]["booking_requests"]
    call(app, "GET", "/billing/records/booking_requests", 403, token=staff)
    def set_age(days: int):
        with Session(engine) as db, db.begin():
            subscription = db.get(SaasSubscription, first["id"])
            subscription.period_end = datetime.now(timezone.utc) - timedelta(days=days, seconds=1)
            subscription.period_start = subscription.period_end - timedelta(days=30)

    set_age(0)
    call(app, "GET", f"{public}/booking", 404)
    restored = call(app, "PATCH", f"{p1}/status", 200, token=admin, body={"suspended": False, "reason": "Test restore"})
    assert restored["state"] == "past_due" and restored["allowed"]
    call(app, "GET", f"{public}/booking", 200)
    call(app, "GET", "/clients", 200, token=staff)

    from app.services import subscription_jobs
    from app.models.subscription import SubscriptionDeletion
    from app.subscription_lifecycle import verify_restore
    from pydantic import AnyHttpUrl

    sent = []
    monkeypatch.setattr(settings, "SAAS_SMTP_HOST", "unit.test")
    monkeypatch.setattr(settings, "SAAS_SMTP_FROM", "billing@example.com")
    monkeypatch.setattr(settings, "SAAS_BILLING_URL", AnyHttpUrl("https://example.com/billing"))
    def send_reminder(recipient, deadline, reminder_id):
        sent.append((recipient, deadline, reminder_id))
        return "sent"

    monkeypatch.setattr(subscription_jobs, "send_reminder", send_reminder)
    assert subscription_jobs.reconcile() == subscription_jobs.reconcile() == 0
    assert len(sent) == 1 and sent[0][0] == "first@example.com"

    set_age(7)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["state"] == "suspended"
    assert not call(app, "GET", "/auth/me", 200, token=staff)["workspace_access"]["can_read"]
    call(app, "GET", "/clients", 403, token=owner)
    call(app, "GET", "/clients", 403, token=staff)
    call(app, "POST", "/clients", 403, token=owner, body={"full_name": "Denied", "phone": "1234"})
    call(app, "GET", f"{public}/booking", 404)
    call(app, "POST", f"{public}/booking-requests", 404, body={
        "full_name": "Denied", "phone": "1234", "preferred_time": "2030-01-01T09:00:00+08:00",
    })
    assert call(app, "GET", "/billing/records/booking_requests", 200, token=owner)["items"][0]["full_name"] == "Booking for First"
    call(app, "GET", "/billing/records/booking_requests", 403, token=staff)
    call(app, "GET", "/billing/records/booking_requests", 403, token=other)
    export = call(app, "POST", "/billing/export", 200, token=owner)
    assert export["records"]["booking_requests"][0]["full_name"] == "Booking for First"
    assert "user_id" not in export["records"]["staff"][0]

    renewal = call(app, "POST", "/billing/payments", 201, token=owner, body={"reference": "FIRST-003"})
    call(app, "POST", f"{p1}/payments/{renewal['id']}/confirm", 200, token=admin, body=paid_date)
    requests = call(app, "GET", "/booking-requests", 200, token=owner)
    assert [item["full_name"] for item in requests] == ["Booking for First"]
    call(app, "GET", f"{public}/booking", 200)

    duplicate = call(app, "POST", "/billing/payments", 201, token=other, body={"reference": "first-003"})
    call(app, "POST", f"{p2}/payments/{duplicate['id']}/confirm", 409, token=admin, body=paid_date)
    call(app, "POST", f"{p2}/payments/{duplicate['id']}/reject", 200, token=admin, body={"reason": "Reference already used"})
    trial = call(app, "POST", f"{p2}/trial", 200, token=admin, body={
        "reason": "Pilot access", "period_end": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
    })
    assert trial["allowed"] and trial["state"] == "trial"
    assert call(app, "GET", "/booking-requests", 200, token=other) == []
    assert call(app, "GET", "/clients/1", 200, token=legacy_token)["full_name"] == "Existing client"

    pending = call(app, "POST", "/billing/payments", 201, token=owner, body={"reference": "FIRST-004"})
    pending_path = f"{p1}/payments/{pending['id']}/confirm"
    set_age(37)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["state"] == "archived"
    call(app, "POST", "/billing/export", 403, token=owner)
    call(app, "POST", pending_path, 409, token=admin, body=paid_date)
    export_request = call(app, "POST", "/billing/support", 200, token=owner, body={"kind": "export"})
    export_path = f"{p1}/support/{export_request['id']}"
    call(app, "PATCH", export_path, 403, token=owner, body={"approve": True, "reason": "Unverified"})
    call(app, "PATCH", export_path, 200, token=admin, body={"approve": True, "reason": "Verified owner"})
    # An approved export can be downloaded once by its verified requester.
    export_url = f"/billing/export?request_id={export_request['id']}"
    call(app, "POST", export_url, 403, token=other)
    call(app, "POST", export_url, 200, token=owner)
    call(app, "POST", export_url, 409, token=owner)
    recovery = call(app, "POST", "/billing/support", 200, token=owner, body={"kind": "recovery"})
    call(app, "PATCH", f"{p1}/support/{recovery['id']}", 200, token=admin, body={"approve": True, "reason": "Verified owner"})
    call(app, "POST", pending_path, 200, token=admin, body={**paid_date, "support_request_id": recovery["id"]})
    call(app, "GET", f"{public}/booking", 200)

    set_age(67)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["state"] == "terminated"

    manual, manual_owner = enroll(app, "Manual")
    manual_admin = f"/admin/workspaces/{manual['id']}"
    manual_booking = f"/public/{manual['slug']}/booking"

    def change_manual(status, expected=200, token=admin):
        return call(app, "PATCH", f"{manual_admin}/status", expected, token=token,
                    body={"status": status, "reason": "Manual lifecycle test"})

    change_manual("past_due", 403, manual_owner)
    change_manual("active", 409)
    assert change_manual("past_due")["allowed"]
    call(app, "GET", manual_booking, 200)
    assert subscription_jobs.reconcile() == 0
    assert any(item[0] == "manual@example.com" for item in sent)
    assert change_manual("suspended")["can_export"]
    assert call(app, "GET", "/billing/records/clients", 200, token=manual_owner)["items"] == []
    call(app, "POST", "/billing/export", 200, token=manual_owner)
    call(app, "GET", manual_booking, 404)
    assert change_manual("archived")["can_request_support"]
    call(app, "GET", "/billing/records/clients", 403, token=manual_owner)
    call(app, "POST", "/billing/export", 403, token=manual_owner)
    manual_recovery = call(app, "POST", "/billing/support", 200, token=manual_owner, body={"kind": "recovery"})
    call(app, "PATCH", f"{manual_admin}/support/{manual_recovery['id']}", 200, token=admin,
         body={"approve": True, "reason": "Verified manual workspace owner"})
    recovery_data = {"support_request_id": manual_recovery["id"]}
    manual_payment = call(app, "POST", "/billing/payments", 201, token=manual_owner,
                          body={"reference": "MANUAL-001", **recovery_data})
    call(app, "POST", f"{manual_admin}/payments/{manual_payment['id']}/confirm", 200, token=admin,
         body={**paid_date, **recovery_data})
    assert change_manual("active")["allowed"]
    assert not change_manual("terminated")["can_renew"]
    change_manual("automatic", 409)
    assert subscription_jobs.reconcile() == 0
    assert call(app, "GET", f"{manual_admin}/deletion", 200, token=admin)["outcome"] == "policy_required"
    call(app, "POST", "/billing/support", 409, token=owner, body={"kind": "recovery"})
    call(app, "GET", f"{public}/booking", 404)
    assert subscription_jobs.reconcile() == subscription_jobs.reconcile() == 0
    with Session(engine) as db:
        events = db.query(SubscriptionLifecycleEvent).filter_by(tenant_id=first["id"], kind="terminated").all()
        assert len(events) == 1
        assert subscription_jobs.deletion_plan(db, first["id"])["outcome"] == "policy_required"
    monkeypatch.setattr(settings, "SAAS_DELETION_RETENTION_DAYS", 0)
    hold = {"held": True, "reason": "Retention hold"}
    call(app, "PATCH", f"{p1}/deletion", 200, token=admin, body=hold)
    with Session(engine) as db:
        assert subscription_jobs.deletion_plan(db, first["id"], execute=True)["outcome"] == "held"
    call(app, "PATCH", f"{p1}/deletion", 200, token=admin, body={**hold, "held": False})
    first_schema, second_schema = f"tenant_{first['slug']}", f"tenant_{second['slug']}"
    quote = engine.dialect.identifier_preparer.quote_schema
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE VIEW {quote(second_schema)}.deletion_test_dependency AS SELECT id FROM {quote(first_schema)}.clients"
        )
    with Session(engine) as db:
        assert subscription_jobs.deletion_plan(db, first["id"], execute=True)["outcome"] == "failed"
        assert inspect(db.connection()).has_table("appointments", schema=first_schema)
    with engine.begin() as connection:
        connection.exec_driver_sql(f"DROP VIEW {quote(second_schema)}.deletion_test_dependency")
    with Session(engine) as db:
        assert subscription_jobs.deletion_plan(db, first["id"])["outcome"] == "ready"
        assert subscription_jobs.deletion_plan(db, first["id"], execute=True)["outcome"] == "completed"
        assert subscription_jobs.deletion_plan(db, first["id"], execute=True)["outcome"] == "completed"
        deletion = db.get(SubscriptionDeletion, first["id"])
        entry = {"tenant_id": first["id"], "schema": first_schema, "completed_at": deletion.completed_at.isoformat()}
        assert verify_restore(db, [entry]) == []
        assert verify_restore(db, [{**entry, "tenant_id": second["id"], "schema": second_schema}]) == [second["id"]]
    assert not inspect(engine).has_schema(first_schema)
    assert inspect(engine).has_schema(second_schema)
    assert call(app, "GET", "/billing", 200, token=owner)["access"]["state"] == "terminated"
