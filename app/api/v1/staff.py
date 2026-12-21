from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import String
from sqlalchemy.orm import Session
from app.api.deps import get_workspace_db, get_current_user, get_current_owner, get_current_tenant
from app.schemas.staff import StaffCreate, StaffUpdate, StaffOut
from app.crud import staff as staff_crud
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User, UserId

router = APIRouter()


@router.post("/staff", response_model=StaffOut, status_code=201)
def create_staff(
    staff_in: StaffCreate,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_owner),
    tenant: Tenant = Depends(get_current_tenant),
):
    if staff_in.user_id is not None:
        staff_in = staff_in.model_copy(update={"user_id": validate_staff_account(db, tenant, staff_in.user_id)})
    return staff_crud.create_staff(db, staff_in)


@router.get("/staff/{staff_id}", response_model=StaffOut)
def read_staff(staff_id: int, db: Session = Depends(get_workspace_db), current_user=Depends(get_current_user)):
    staff = staff_crud.get_staff(db, staff_id)
    if staff is None:
        raise HTTPException(status_code=404, detail="Staff not found")
    return staff


@router.get("/staff", response_model=list[StaffOut])
def list_staff(skip: int = 0, limit: int = 100, db: Session = Depends(get_workspace_db), current_user=Depends(get_current_user)):
    return staff_crud.get_all_staff(db, skip, limit)


@router.patch("/staff/{staff_id}", response_model=StaffOut)
def update_staff(
    staff_id: int,
    staff_in: StaffUpdate,
    db: Session = Depends(get_workspace_db),
    current_user=Depends(get_current_owner),
    tenant: Tenant = Depends(get_current_tenant),
):
    if staff_in.user_id is not None:
        staff_in = staff_in.model_copy(update={"user_id": validate_staff_account(db, tenant, staff_in.user_id)})
    staff = staff_crud.update_staff(db, staff_id, staff_in)
    if staff is None:
        raise HTTPException(status_code=404, detail="Staff not found")
    return staff


def validate_staff_account(db: Session, tenant: Tenant, user_id: UserId) -> UserId:
    try:
        account_id = str(user_id) if isinstance(User.__table__.c.id.type, String) else int(user_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid staff account ID") from None
    membership = db.get(TenantMembership, account_id)
    if membership is None or membership.tenant_id != tenant.id:
        raise HTTPException(status_code=422, detail="Staff account must belong to this workspace")
    return membership.user_id
