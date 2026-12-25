# app/api/v1/booking_requests.py

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.api.deps import get_workspace_db, get_current_owner
from app.schemas.booking_request import BookingRequestApprove, BookingRequestOut
from app.models.booking_request import BookingRequestStatus
from app.crud import booking_request as booking_request_crud

router = APIRouter()


@router.get("/booking-requests", response_model=list[BookingRequestOut])
def list_requests(
    status: BookingRequestStatus | None = None,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_owner),
):
    return booking_request_crud.get_booking_requests(db, status)


@router.get("/booking-requests/pending-count")
def pending_count(db: Session = Depends(get_workspace_db), current_user=Depends(get_current_owner)):
    return {"count": booking_request_crud.count_pending_booking_requests(db)}


@router.post("/booking-requests/{request_id}/approve", response_model=BookingRequestOut)
def approve_booking_request(
    request_id: int,
    approval: BookingRequestApprove,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_owner),
):
    req = booking_request_crud.get_booking_request(db, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Booking request not found")
    if req.status != BookingRequestStatus.pending:
        raise HTTPException(status_code=409, detail="This request has already been reviewed")

    try:
        return booking_request_crud.approve_booking_request(db, req, current_user.id, approval)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/booking-requests/{request_id}/reject", response_model=BookingRequestOut)
def reject_booking_request(
    request_id: int,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_owner),
):
    req = booking_request_crud.get_booking_request(db, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Booking request not found")
    if req.status != BookingRequestStatus.pending:
        raise HTTPException(status_code=409, detail="This request has already been reviewed")

    return booking_request_crud.reject_booking_request(db, req, reviewed_by=current_user.id)
