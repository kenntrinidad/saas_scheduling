from datetime import datetime, timedelta, timezone

import pytest

from app.models.subscription import SaasSubscription
from app.models.tenant import Tenant
from app.services.subscriptions import workspace_access


DUE = datetime(2026, 7, 1, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize(("offset", "state", "allowed", "can_read"), [
    (timedelta(microseconds=-1), "paid", True, False),
    (timedelta(), "past_due", True, False),
    (timedelta(days=7, microseconds=-1), "past_due", True, False),
    (timedelta(days=7), "suspended", False, True),
    (timedelta(days=37, microseconds=-1), "suspended", False, True),
    (timedelta(days=37), "archived", False, False),
    (timedelta(days=67, microseconds=-1), "archived", False, False),
    (timedelta(days=67), "terminated", False, False),
])
def test_access_boundaries(offset, state, allowed, can_read):
    tenant = Tenant(status="active")
    subscription = SaasSubscription(
        state="paid", lifecycle_enabled=True, period_start=DUE - timedelta(days=30), period_end=DUE,
    )
    access = workspace_access(tenant, subscription, DUE + offset)
    assert (access.state, access.allowed, access.can_read) == (state, allowed, can_read)
    assert access.can_export == can_read
    assert access.can_renew == (state not in {"archived", "terminated"})
    assert access.can_request_support == (state == "archived")


def test_trial_rollout_and_manual_hold():
    tenant = Tenant(status="active")
    trial = SaasSubscription(state="trial", lifecycle_enabled=True, period_start=DUE - timedelta(days=1), period_end=DUE)
    assert workspace_access(tenant, trial, DUE).state == "expired"
    trial.state = "paid"
    trial.lifecycle_enabled = False
    assert workspace_access(tenant, trial, DUE + timedelta(days=100)).state == "expired"
    trial.lifecycle_enabled = True
    tenant.status = "suspended"
    access = workspace_access(tenant, trial, DUE + timedelta(days=7))
    assert access.state == "suspended" and access.reason == "workspace_suspended"
    assert access.can_export and access.can_read and not access.allowed


@pytest.mark.parametrize(("selected", "days", "state"), [
    ("past_due", 0, "past_due"), ("past_due", 7, "suspended"),
    ("suspended", 0, "suspended"), ("suspended", 30, "archived"),
    ("archived", 0, "archived"), ("archived", 30, "terminated"),
    ("terminated", 0, "terminated"),
])
def test_manual_transition_clock(selected, days, state):
    tenant = Tenant(status=selected, status_since=DUE)
    subscription = SaasSubscription(state="pending")
    assert workspace_access(tenant, subscription, DUE + timedelta(days=days)).state == state
