"""Operator entry point for subscription reconciliation and tenant deletion."""

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.subscription import SubscriptionDeletion
from app.models.tenant import Tenant
from app.services import subscription_jobs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("reconcile", help="Record transitions, send due reminders, and schedule deletion")
    deletion = commands.add_parser("deletion", help="Inspect one tenant's deletion inventory")
    deletion.add_argument("tenant_id", type=int)
    deletion.add_argument("--execute", action="store_true", help="Perform an approved deletion")
    commands.add_parser("deletion-manifest", help="Print the completed deletion ledger for backup restore checks")
    verify = commands.add_parser("verify-restore", help="Check a restored database before putting it online")
    verify.add_argument("manifest", type=Path)
    args = parser.parse_args()
    if args.command == "reconcile":
        return int(subscription_jobs.reconcile() > 0)

    with SessionLocal() as db:
        try:
            if args.command == "deletion-manifest":
                rows = db.execute(select(Tenant.id, Tenant.schema_name, SubscriptionDeletion.completed_at).join(
                    SubscriptionDeletion, SubscriptionDeletion.tenant_id == Tenant.id,
                ).where(SubscriptionDeletion.completed_at.is_not(None)).order_by(Tenant.id))
                print(json.dumps([
                    {"tenant_id": tenant_id, "schema": schema, "completed_at": completed_at.isoformat()}
                    for tenant_id, schema, completed_at in rows
                ]))
                return 0
            if args.command == "verify-restore":
                with args.manifest.open(encoding="utf-8-sig") as manifest:
                    entries = json.load(manifest)
                conflicts = verify_restore(db, entries)
                print(json.dumps({"conflicts": conflicts}))
                return int(bool(conflicts))
            result = subscription_jobs.deletion_plan(db, args.tenant_id, execute=args.execute)
        except Exception as error:
            logging.error("Lifecycle command %s failed (%s).", args.command, type(error).__name__)
            return 1
    print(json.dumps(result))
    return int(args.execute and result["outcome"] != "completed")


def verify_restore(db: Session, entries: list[dict]) -> list[int]:
    inspector = inspect(db.connection())
    conflicts = []
    for entry in entries:
        tenant_id = entry["tenant_id"]
        deletion = db.get(SubscriptionDeletion, tenant_id)
        tenant = db.get(Tenant, tenant_id)
        if (deletion is None or deletion.completed_at is None
                or deletion.completed_at < datetime.fromisoformat(entry["completed_at"]) or tenant is None
                or tenant.schema_name != entry["schema"] or inspector.has_schema(tenant.schema_name)):
            conflicts.append(tenant_id)
    return conflicts


if __name__ == "__main__":
    raise SystemExit(main())
