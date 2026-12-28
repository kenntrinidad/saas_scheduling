"""API and migration acceptance checks against an explicitly selected empty PostgreSQL database."""

import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from urllib.parse import urlencode
from xml.etree import ElementTree
from zipfile import ZipFile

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
        headers = dict(messages[0]["headers"])
        payload = b"".join(item.get("body", b"") for item in messages[1:])
        if headers.get(b"content-type") == b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
            assert headers[b"content-disposition"] == b'attachment; filename="workspace-records.xlsx"'
            return messages[0]["status"], payload
        return messages[0]["status"], json.loads(payload)

    return asyncio.run(run())


def call(app, method, path, status, **kwargs):
    received, result = api(app, method, path, **kwargs)
    assert received == status, (method, path, received, result)
    return result


def workbook_sheet(payload, name):
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(BytesIO(payload)) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        sheet = workbook.find(f".//s:sheet[@name='{name}']", ns)
        assert sheet is not None
        return ElementTree.fromstring(archive.read(f"xl/worksheets/sheet{sheet.attrib['sheetId']}.xml"))


def login(app, email):
    return call(app, "POST", "/auth/login", 200, form=True, body={
        "username": email, "password": PASSWORD,
    })["access_token"]


def enroll(app, name):
    email = f"{name.lower()}@example.com"
    account = call(app, "POST", "/auth/register", 201, body={
        "email": email, "business_name": name, "password": PASSWORD, "mobile_number": "09171234567",
    })
    return account["workspace"], login(app, email)


def test_platform_billing_lifecycle(monkeypatch):
    from app.core.config import settings
    from app.core.database import Base, engine
    from app.core.platform_migrations import relocate_platform_tables
    from app.core.security import hash_password
    from app.core.workspaces import create_shared_tables, workspace_schema_map, workspace_tables
    from app.models.client import Client
    from app.models.subscription import SaasSubscription, SubscriptionLifecycleEvent
    from app.models.tenant import Tenant, TenantMembership
    from app.models.user import User

    if engine.url != make_url(TEST_DATABASE) or engine.dialect.name != "postgresql":
        pytest.fail("DATABASE_URL must match SAAS_TEST_DATABASE_URL on a disposable PostgreSQL database")
    if any(inspect(engine).get_table_names(schema=schema) for schema in ("public", "saas_sched")):
        pytest.fail("The selected acceptance-test database must have empty public and saas_sched schemas")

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
        relocate_platform_tables(connection)
        create_shared_tables(connection)
        connection.execute(CreateSchema("tenant_existing_check"))
        connection.execution_options(schema_translate_map=workspace_schema_map("tenant_existing_check"))
        Base.metadata.create_all(connection, tables=workspace_tables(), checkfirst=False)
    with Session(engine) as db, db.begin():
        if text_user_ids:
            legacy_user_id = "legacy-active-user"
            db.execute(text(f"""
                INSERT INTO saas_sched.users (id, username, email, password_hash, role, status, must_change_password {timestamp_columns})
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
    from app.core.platform_migrations import initialize_platform, restore_manual_active_selection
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
            created, updated = db.execute(text("SELECT created_at, updated_at FROM saas_sched.users WHERE id = :id"),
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
    public_workspace = call(app, "GET", f"{public}/booking", 200)
    assert public_workspace["booking_contact_phone"] is None
    assert public_workspace["booking_contact_email"] is None
    owner_profile = call(app, "GET", "/auth/profile", 200, token=owner)
    profile_update = {**owner_profile, "current_password": PASSWORD}
    contact = {"booking_contact_phone": "09181234567", "booking_contact_email": "inquiries@example.com"}
    call(app, "PATCH", "/auth/profile", 403, token=staff, body={**profile_update, **contact})
    call(app, "PATCH", "/auth/profile", 200, token=owner, body={**profile_update, **contact})
    published = call(app, "GET", f"{public}/booking", 200)
    assert published["booking_contact_phone"] == "+639181234567"
    assert published["booking_contact_email"] == "inquiries@example.com"
    assert "email" not in published and "mobile_number" not in published
    assert call(app, "GET", "/auth/me", 200, token=owner)["workspace"] == published
    unchanged = call(app, "PATCH", "/auth/profile", 200, token=owner, body={
        "business_name": owner_profile["business_name"], "email": owner_profile["email"],
        "mobile_number": owner_profile["mobile_number"], "current_password": PASSWORD,
    })
    assert unchanged["booking_contact_email"] == published["booking_contact_email"]
    call(app, "PATCH", "/auth/profile", 200, token=owner, body=profile_update)
    cleared = call(app, "GET", f"{public}/booking", 200)
    assert cleared["booking_contact_phone"] is None and cleared["booking_contact_email"] is None
    booking = call(app, "POST", f"{public}/booking-requests", 201, body={
        "full_name": "Booking for First", "phone": "01234", "preferred_time": "2030-01-01T09:00:00+08:00",
        "notes": "=1+1",
    })
    assert call(app, "GET", "/dashboard/summary", 200, token=owner)["booking_requests"] == {
        "pending": 1, "today": 1, "week": 1, "month": 1,
    }
    assert call(app, "GET", "/dashboard/summary", 200, token=staff)["booking_requests"] is None
    call(app, "GET", "/auth/profile", 403, token=staff)
    with monkeypatch.context() as enabled_sms:
        enabled_sms.setattr(settings, "SMS_OTP_REQUIRED", True)
        assert login(app, "staff@example.com")
    approve = f"/booking-requests/{booking['id']}/approve"
    call(app, "GET", "/clients", 200, token=staff)
    staff_info = call(app, "GET", "/auth/me", 200, token=staff)
    profile = call(app, "POST", "/staff", 201, token=owner, body={"full_name": "Same workspace", "user_id": str(staff_info["id"])})
    assert profile["user_id"] == staff_info["id"]
    service = call(app, "POST", "/services", 201, token=owner, body={
        "name": "Massage", "duration_minutes": 30, "price": 450,
    })
    call(app, "POST", "/staff-schedules", 201, token=owner, body={
        "staff_id": profile["id"], "day_of_week": 1, "start_time": "09:00:00", "end_time": "10:00:00",
    })
    availability = f"/availability?staff_id={profile['id']}&service_id={service['id']}&target_date=2030-01-01"
    all_slots = call(app, "GET", availability, 200, token=owner)
    assert [slot["start"] for slot in all_slots] == ["09:00:00", "09:30:00"]
    approval_payload = {
        "staff_id": profile["id"], "service_id": service["id"], "appointment_date": booking["preferred_time"],
    }
    call(app, "POST", approve, 403, token=staff, body=approval_payload)
    call(app, "POST", approve, 422, token=owner, body={**approval_payload, "client_id": 42})
    call(app, "POST", approve, 409, token=owner, body={
        **approval_payload, "appointment_date": "2030-01-01T11:00:00+08:00",
    })
    assert call(app, "GET", "/clients", 200, token=owner) == []
    assert call(app, "GET", "/appointments", 200, token=owner) == []
    assert call(app, "GET", "/booking-requests?status=pending", 200, token=owner)[0]["id"] == booking["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        reviews = [pool.submit(api, app, "POST", approve, token=owner, body=approval_payload) for _ in range(2)]
        results = [job.result() for job in reviews]
    assert sorted(code for code, _ in results) == [200, 409]
    assert next(body for code, body in results if code == 200)["status"] == "approved"
    assert call(app, "GET", "/dashboard/summary", 200, token=owner)["booking_requests"] == {
        "pending": 0, "today": 1, "week": 1, "month": 1,
    }
    clients = call(app, "GET", "/clients", 200, token=owner)
    assert [client["full_name"] for client in clients] == ["Booking for First"]
    [appointment] = call(app, "GET", "/appointments", 200, token=owner)
    assert appointment["client_id"] == clients[0]["id"]
    assert appointment["staff_id"] == profile["id"]
    assert appointment["status"] == "confirmed"
    assert appointment["services"] == [{"service_id": service["id"]}]
    assert datetime.fromisoformat(appointment["appointment_date"]) == datetime.fromisoformat(booking["preferred_time"])
    booking_payload = {
        "client_id": clients[0]["id"], "staff_id": profile["id"],
        "service_ids": [service["id"]], "appointment_date": "2030-01-01T09:00:00+08:00",
    }
    second_client = call(app, "POST", "/clients", 201, token=owner, body={"full_name": "Second booking client"})
    for equivalent_time in ("2030-01-01T09:00:00+08:00", "2030-01-01T01:00:00Z"):
        rejected = call(app, "POST", "/appointments", 409, token=owner, body={
            **booking_payload, "client_id": second_client["id"], "appointment_date": equivalent_time,
        })
        assert "staff member" in rejected["detail"]
    assert call(app, "GET", availability, 200, token=owner) == all_slots[1:]

    next_slot = {**booking_payload, "appointment_date": "2030-01-01T09:30:00+08:00"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda client_id: api(app, "POST", "/appointments", token=owner,
                                                     body={**next_slot, "client_id": client_id}),
                                (clients[0]["id"], second_client["id"])))
    assert sorted(status_code for status_code, _ in results) == [201, 409]
    assert call(app, "GET", availability, 200, token=owner) == []

    appointment_status = f"/appointments/{appointment['id']}/status"
    call(app, "PATCH", appointment_status, 200, token=owner, body={"status": "cancelled"})
    assert call(app, "GET", availability, 200, token=owner) == all_slots[:1]
    call(app, "POST", "/appointments", 201, token=owner, body={
        **booking_payload, "client_id": second_client["id"],
    })
    call(app, "PATCH", appointment_status, 409, token=owner, body={"status": "confirmed"})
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
    appointments = call(app, "GET", "/billing/records/appointments", 200, token=owner)["items"]
    assert appointments[0]["client_name"] == "Booking for First"
    assert appointments[0]["staff_name"] == "Same workspace"
    lines = call(app, "GET", "/billing/records/appointment_services", 200, token=owner)["items"]
    assert lines[0]["appointment_id"] == appointment["id"]
    assert lines[0]["service_name"] == "Massage"
    assert lines[0]["appointment_date"] == appointments[0]["appointment_date"]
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
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    booking_sheet = workbook_sheet(export, "booking_requests")
    booking_text = [cell.text for cell in booking_sheet.findall(".//s:t", ns)]
    assert {"Booking for First", "01234", "=1+1"}.issubset(booking_text)
    assert booking_sheet.find(".//s:f", ns) is None
    staff_text = [cell.text for cell in workbook_sheet(export, "staff").findall(".//s:t", ns)]
    assert "user_id" not in staff_text
    service_text = [cell.text for cell in workbook_sheet(export, "appointment_services").findall(".//s:t", ns)]
    assert {"service_name", "Massage", "Booking for First", "Same workspace"}.issubset(service_text)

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
    def check_trial_status(status, state, mode):
        updated = call(app, "PATCH", f"{p2}/status", 200, token=admin,
                       body={"status": status, "reason": "Verify trial status display"})
        rows = call(app, "GET", "/admin/workspaces", 200, token=admin)["items"]
        admin_access = next(row["access"] for row in rows if row["id"] == second["id"])
        for access in (
            updated, admin_access,
            call(app, "GET", "/billing", 200, token=other)["access"],
            call(app, "GET", "/auth/me", 200, token=other)["workspace_access"],
        ):
            assert access["state"] == state
            assert access["status_mode"] == mode
            assert access["period_end"] == trial["period_end"]

    check_trial_status("active", "trial", "manual")
    with Session(engine) as db, db.begin():
        db.get(Tenant, second["id"]).status_since = None
    with engine.begin() as connection:
        restore_manual_active_selection(connection)
    assert call(app, "GET", "/billing", 200, token=other)["access"]["status_mode"] == "manual"
    check_trial_status("automatic", "trial", "automatic")
    check_trial_status("past_due", "past_due", "manual")
    check_trial_status("automatic", "trial", "automatic")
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

    # Verify the owner and administrator OTP flows without sending live SMS.
    from app.platform_admin import enroll_mobile
    from app.services import sms_verification

    profile = call(app, "GET", "/auth/profile", 200, token=other)
    assert profile["mobile_number"] == "+639171234567"
    call(app, "PATCH", "/auth/profile", 409, token=other, body={
        **profile, "email": "first@example.com", "current_password": PASSWORD,
    })
    new_profile = {**profile, "email": "updated@example.com", "business_name": "Renamed",
                   "current_password": PASSWORD}
    assert call(app, "PATCH", "/auth/profile", 200, token=other, body=new_profile)["business_name"] == "Renamed"
    call(app, "GET", "/auth/me", 401, token=other)
    other = login(app, "updated@example.com")
    assert call(app, "GET", "/auth/me", 200, token=other)["workspace"]["slug"] == second["slug"]

    sent_codes = {}
    def provider(resource, fields):
        if resource == "Verifications":
            sid = str(len(sent_codes) + 1)
            sent_codes[sid] = fields["To"]
            return {"status": "pending", "sid": sid}
        if fields["Code"] == "123456" and sent_codes.get(fields["VerificationSid"]):
            number = sent_codes.pop(fields["VerificationSid"])
            return {"status": "approved", "to": number}
        return {}

    monkeypatch.setattr(sms_verification, "_provider_request", provider)
    monkeypatch.setattr(settings, "SMS_OTP_REQUIRED", True)
    call(app, "GET", "/auth/me", 401, token=other)
    admin_credentials = {"username": "admin@example.com", "password": PASSWORD}
    owner_credentials = {"username": "updated@example.com", "password": PASSWORD}
    call(app, "POST", "/auth/login", 403, form=True, body=admin_credentials)
    enroll_mobile("admin@example.com", "+639181234567")
    challenge = call(app, "POST", "/auth/login", 200, form=True, body=owner_credentials)
    assert "access_token" not in challenge
    call(app, "GET", "/auth/me", 401, token=challenge["challenge"])
    call(app, "POST", "/auth/login", 429, form=True, body=owner_credentials)
    attempt = {"challenge": challenge["challenge"], "code": "123456"}
    call(app, "POST", "/auth/login/verify", 400, body={**attempt, "code": "000000"})
    other = call(app, "POST", "/auth/login/verify", 200, body=attempt)["access_token"]
    call(app, "POST", "/auth/login/verify", 400, body=attempt)
    call(app, "GET", "/auth/profile", 200, token=other)
    admin_challenge = call(app, "POST", "/auth/login", 200, form=True, body=admin_credentials)
    admin = call(app, "POST", "/auth/login/verify", 200, body={
        "challenge": admin_challenge["challenge"], "code": "123456",
    })["access_token"]
    call(app, "GET", "/admin/workspaces", 200, token=admin)

    with Session(engine) as db, db.begin():
        db.query(User).filter_by(email="updated@example.com").one().sms_sent_at = None
    changed_phone = {**new_profile, "mobile_number": "+639191234567"}
    challenge = call(app, "PATCH", "/auth/profile", 200, token=other, body=changed_phone)
    assert call(app, "GET", "/auth/profile", 200, token=other)["mobile_number"] == "+639171234567"
    attempt = {"challenge": challenge["challenge"], "code": "123456"}
    call(app, "POST", "/auth/login/verify", 400, body=attempt)
    updated = call(app, "PATCH", "/auth/profile", 200, token=other,
                   body={**changed_phone, "verification": attempt})
    assert updated["mobile_number"] == changed_phone["mobile_number"]
    call(app, "GET", "/auth/profile", 401, token=other)
