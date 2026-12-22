from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.crud.user import get_user_by_email
from app.core.security import verify_password, create_access_token, get_password_hash, hash_password
from app.core.workspaces import provision_workspace
from app.schemas.user import OwnerRegistration, SessionUserOut, UserOut, WorkspaceUserOut, Token, PasswordResetRequest
from app.models.subscription import PlatformAdmin
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User
from app.services.subscriptions import access_for

router = APIRouter()
login_email = TypeAdapter(EmailStr)


def workspace_user(user: User, tenant: Tenant) -> WorkspaceUserOut:
    fields = UserOut.model_validate(user).model_dump(exclude={"is_owner"})
    return WorkspaceUserOut(**fields, is_owner=tenant.owner_id == user.id, workspace=tenant)


@router.post("/register", response_model=WorkspaceUserOut, status_code=status.HTTP_201_CREATED)
def register_owner(user_in: OwnerRegistration, db: Session = Depends(get_db)):
    if get_user_by_email(db, user_in.email):
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=hash_password(user_in.password),
        is_owner=True,
    )
    try:
        db.add(user)
        db.flush()
        tenant = provision_workspace(db, user, user_in.business_name or "My business")
        result = workspace_user(user, tenant)
        db.commit()
    except IntegrityError:
        db.rollback()
        if get_user_by_email(db, user_in.email):
            raise HTTPException(status_code=409, detail="Email already registered")
        raise
    return result


@router.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    try:
        email = login_email.validate_python(form_data.username)
    except ValidationError:
        email = None
    user = get_user_by_email(db, email) if email else None
    if not user or not user.is_active or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if db.get(TenantMembership, user.id) is None and db.get(PlatformAdmin, user.id) is None:
        raise HTTPException(status_code=403, detail="No business workspace")
    access_token = create_access_token(subject=user.email)
    return {
        "access_token": access_token,
        "token_type": "bearer",
    }


@router.get("/me", response_model=SessionUserOut)
def read_current_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = db.get(TenantMembership, current_user.id)
    tenant = membership.tenant if membership else None
    is_owner = tenant is not None and tenant.owner_id == current_user.id
    access = access_for(db, tenant) if tenant is not None else None
    if access is not None and not is_owner:
        access = access.model_copy(update={
            "can_read": False, "can_export": False, "can_renew": False, "can_request_support": False,
        })
    fields = UserOut.model_validate(current_user).model_dump(exclude={"is_owner"})
    return SessionUserOut(
        **fields,
        is_owner=is_owner,
        workspace=tenant,
        workspace_access=access,
        is_platform_admin=db.get(PlatformAdmin, current_user.id) is not None,
    )


@router.post("/reset-password")
def reset_password(
    password_in: PasswordResetRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(password_in.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.hashed_password = get_password_hash(password_in.new_password)
    db.commit()
    return {"message": "Password reset successfully"}
