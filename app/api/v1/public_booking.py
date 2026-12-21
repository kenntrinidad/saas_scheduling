from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from app.api.deps import get_db
from app.core.workspaces import workspace_session
from app.models.tenant import Tenant
from app.schemas.booking_request import BookingRequestCreate, BookingRequestOut
from app.schemas.user import WorkspaceOut
from app.crud import booking_request as booking_request_crud
from app.services.subscriptions import access_for

router = APIRouter()

def get_public_tenant(slug: str, db: Session = Depends(get_db)) -> Tenant:
    tenant = db.query(Tenant).filter_by(slug=slug).first()
    if tenant is None or not access_for(db, tenant).allowed:
        raise HTTPException(status_code=404, detail="Booking workspace not found", headers={"Cache-Control": "no-store"})
    return tenant


@router.get("/public/{slug}/booking", response_model=WorkspaceOut)
def read_booking_workspace(response: Response, tenant: Tenant = Depends(get_public_tenant)) -> Tenant:
    response.headers["Cache-Control"] = "no-store"
    return tenant


@router.post("/public/{slug}/booking-requests", response_model=BookingRequestOut, status_code=201)
def submit_booking_request(
    payload: BookingRequestCreate,
    tenant: Tenant = Depends(get_public_tenant),
    db: Session = Depends(get_db),
):
    with workspace_session(db, tenant) as workspace_db:
        request = booking_request_crud.create_booking_request(workspace_db, payload)
        return BookingRequestOut.model_validate(request)
