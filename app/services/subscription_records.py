import json
from decimal import Decimal
from tempfile import SpooledTemporaryFile

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from app.core.workspaces import workspace_schema_map
from app.models.appointment import Appointment, AppointmentService
from app.models.booking_request import BookingRequest
from app.models.client import Client
from app.models.payment import Payment
from app.models.service import Service
from app.models.staff import Staff
from app.models.staff_schedule import StaffSchedule, StaffTimeOff
from app.models.subscription import PlatformAudit, SaasSubscription, SubscriptionSupportRequest
from app.models.tenant import Tenant
from app.models.user import UserId
from app.services.subscriptions import get_support_request, lock_subscription, workspace_access


RECORD_TABLES = {
    model.__tablename__: model.__table__
    for model in (Appointment, AppointmentService, BookingRequest, Client, Payment,
                  Service, Staff, StaffSchedule, StaffTimeOff)
}


def _records_query(category: str):
    table = RECORD_TABLES.get(category)
    if table is None:
        raise HTTPException(status_code=404, detail="Record category not found")
    columns = [column for column in table.columns if column.name != "user_id"]
    return select(*columns).order_by(*table.primary_key.columns)


def _connection(db: Session, tenant: Tenant):
    return db.connection().execution_options(schema_translate_map=workspace_schema_map(tenant.schema_name))


def page_records(db: Session, tenant_id: int, category: str, offset: int, limit: int) -> dict:
    tenant, subscription = lock_subscription(db, tenant_id)
    if not workspace_access(tenant, subscription).can_read:
        raise HTTPException(status_code=403, detail="Restricted records are unavailable")
    query = _records_query(category).offset(offset).limit(limit + 1)
    rows = _connection(db, tenant).execute(query).mappings().all()
    return {"items": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}


def list_requests(db: Session, tenant: Tenant, subscription: SaasSubscription | None) -> list[SubscriptionSupportRequest]:
    return list(db.scalars(select(SubscriptionSupportRequest).filter_by(
        tenant_id=tenant.id, overdue_at=workspace_access(tenant, subscription).overdue_at,
    ).order_by(SubscriptionSupportRequest.id.desc()).limit(50)))


def create_request(db: Session, tenant_id: int, requester: UserId, kind: str) -> SubscriptionSupportRequest:
    tenant, subscription = lock_subscription(db, tenant_id)
    access = workspace_access(tenant, subscription)
    if not access.can_request_support:
        raise HTTPException(status_code=409, detail="Archived workspace support is unavailable")
    previous = db.scalar(select(SubscriptionSupportRequest).filter_by(
        tenant_id=tenant_id, overdue_at=access.overdue_at, kind=kind,
    ).where(SubscriptionSupportRequest.status.in_(("open", "approved"))))
    if previous is not None:
        return previous
    request = SubscriptionSupportRequest(
        tenant_id=tenant_id, requester_id=requester, overdue_at=access.overdue_at, kind=kind,
    )
    db.add(request)
    db.flush()
    db.add(PlatformAudit(actor_id=requester, tenant_id=tenant_id, action="support_requested",
                         reason=kind, changes={"request_id": request.id}))
    db.commit()
    return request


def review_request(db: Session, tenant_id: int, request_id: int, actor: UserId,
                   approve: bool, reason: str) -> SubscriptionSupportRequest:
    tenant, subscription = lock_subscription(db, tenant_id)
    access = workspace_access(tenant, subscription)
    request = db.scalar(select(SubscriptionSupportRequest).filter_by(
        id=request_id, tenant_id=tenant_id, overdue_at=access.overdue_at, status="open",
    ))
    if request is None or not access.can_request_support:
        raise HTTPException(status_code=409, detail="This support request is no longer eligible for review")
    if request.requester_id != tenant.owner_id:
        raise HTTPException(status_code=409, detail="The requester no longer owns this workspace")
    request.status = "approved" if approve else "rejected"
    request.review_reason = reason
    db.add(PlatformAudit(actor_id=actor, tenant_id=tenant_id, action="support_reviewed",
                         reason=reason, changes={"request_id": request.id, "status": request.status}))
    db.commit()
    return request


def export_records(db: Session, tenant_id: int, owner_id: UserId, request_id: int | None) -> StreamingResponse:
    tenant, subscription = lock_subscription(db, tenant_id)
    access = workspace_access(tenant, subscription)
    request = None
    if access.can_request_support and request_id is not None:
        request = get_support_request(db, tenant_id, access.overdue_at, request_id, "export", "approved")
        if request.requester_id != owner_id:
            raise HTTPException(status_code=403, detail="This export belongs to another requester")
    elif not access.can_export:
        raise HTTPException(status_code=403, detail="Data export is unavailable")

    # Serialize in batches to an ephemeral file and issue no reusable download URL.
    output = SpooledTemporaryFile(max_size=1024 * 1024)
    try:
        connection = _connection(db, tenant)
        output.write(b'{"version":1,"records":{')
        for index, category in enumerate(RECORD_TABLES):
            if index:
                output.write(b",")
            output.write(json.dumps(category).encode() + b":[")
            with connection.execution_options(yield_per=500).execute(_records_query(category)) as result:
                for row_index, row in enumerate(result.mappings()):
                    if row_index:
                        output.write(b",")
                    output.write(json.dumps(jsonable_encoder(dict(row), custom_encoder={Decimal: str})).encode())
            connection.execution_options(yield_per=None, stream_results=False)
            output.write(b"]")
        output.write(b"}}")
        latest = workspace_access(tenant, subscription)
        if (request is None and not latest.can_export) or (request is not None and latest.state != "archived"):
            raise HTTPException(status_code=403, detail="The export window has ended")
        if request is not None:
            request.status = "completed"
        db.add(PlatformAudit(actor_id=owner_id, tenant_id=tenant_id, action="records_exported",
                             reason="Owner download", changes={"request_id": request.id if request else None}))
        db.commit()
        output.seek(0)
    except BaseException:
        output.close()
        raise

    return StreamingResponse(
        iter(lambda: output.read(65536), b""), media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="workspace-records.json"', "Cache-Control": "no-store"},
        background=BackgroundTask(output.close),
    )
