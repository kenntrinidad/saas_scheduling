from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user, requires_sms
from app.crud.user import get_user_by_email
from app.core.config import settings
from app.core.security import verify_password, read_token, sign_token, get_password_hash, hash_password
from app.core.workspaces import provision_workspace
from app.schemas.user import (
    OwnerRegistration, SessionUserOut, UserOut, WorkspaceUserOut, Token, PasswordResetRequest,
    ProfileOut, ProfileUpdate, SmsChallenge, SmsCode,
)
from app.models.subscription import PlatformAdmin
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User
from app.services import sms_verification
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
        mobile_number=user_in.mobile_number,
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


def _token(user: User, sms: bool = False) -> Token:
    return Token(access_token=sign_token({
        "uid": user.id, "purpose": "session", "version": user.session_version, "sms": sms,
    }, settings.ACCESS_TOKEN_EXPIRE_MINUTES), token_type="bearer")


@router.post("/login", response_model=Token | SmsChallenge)
def login(response: Response, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    try:
        email = login_email.validate_python(form_data.username)
    except ValidationError:
        email = None
    user = db.scalar(select(User).where(User.email == email).with_for_update()) if email else None
    if not user or not user.is_active or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if db.get(TenantMembership, user.id) is None and db.get(PlatformAdmin, user.id) is None:
        raise HTTPException(status_code=403, detail="No business workspace")
    if requires_sms(db, user):
        if not user.mobile_number:
            raise HTTPException(403, "Contact support to register a mobile number for sign-in.")
        return sms_verification.start(db, user, user.mobile_number, "login_sms")
    return _token(user)


@router.post("/login/verify", response_model=Token)
def verify_login(attempt: SmsCode, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    claims = read_token(attempt.challenge)
    if claims.get("purpose") != "login_sms":
        raise HTTPException(400, "This verification expired. Sign in again.")
    user = db.get(User, claims["uid"], with_for_update=True)
    if user is None or not user.is_active or not user.mobile_number or not requires_sms(db, user):
        raise HTTPException(400, "This verification expired. Sign in again.")
    sms_verification.verify(user, user.mobile_number, "login_sms", attempt)
    return _token(user, sms=True)


def _profile_workspace(db: Session, user: User) -> Tenant | None:
    membership = db.get(TenantMembership, user.id)
    if membership is not None and membership.tenant.owner_id == user.id:
        return membership.tenant
    if db.get(PlatformAdmin, user.id) is not None:
        return None
    raise HTTPException(403, "Owner or platform administrator access required")


def _profile_response(user: User, tenant: Tenant | None) -> ProfileOut:
    return ProfileOut(
        business_name=tenant.name if tenant else None,
        email=user.email,
        mobile_number=user.mobile_number,
        booking_contact_phone=tenant.booking_contact_phone if tenant else None,
        booking_contact_email=tenant.booking_contact_email if tenant else None,
    )


@router.get("/profile", response_model=ProfileOut)
def read_profile(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    tenant = _profile_workspace(db, user)
    return _profile_response(user, tenant)


def _lock_account(db: Session, user: User) -> None:
    version = user.session_version
    db.refresh(user, with_for_update=True)
    if not user.is_active or user.session_version != version:
        raise HTTPException(401, "Sign in again to continue.")


@router.patch("/profile", response_model=ProfileOut | SmsChallenge)
def update_profile(profile: ProfileUpdate, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    _lock_account(db, user)
    tenant = _profile_workspace(db, user)
    if not verify_password(profile.current_password, user.hashed_password):
        raise HTTPException(400, "Current password is incorrect")
    if tenant is not None and not profile.business_name:
        raise HTTPException(422, "Enter a business name")

    email_changed = profile.email != user.email
    mobile_changed = profile.mobile_number != user.mobile_number
    if email_changed and get_user_by_email(db, profile.email):
        raise HTTPException(409, "Email already registered")
    if mobile_changed and requires_sms(db, user):
        if profile.verification is None:
            return sms_verification.start(db, user, profile.mobile_number, "profile_sms")
        sms_verification.verify(user, profile.mobile_number, "profile_sms", profile.verification)

    if tenant is not None:
        tenant.name = profile.business_name
        if "booking_contact_phone" in profile.model_fields_set:
            tenant.booking_contact_phone = profile.booking_contact_phone
        if "booking_contact_email" in profile.model_fields_set:
            tenant.booking_contact_email = profile.booking_contact_email
    user.email = profile.email
    user.mobile_number = profile.mobile_number
    if email_changed or mobile_changed:
        user.session_version += 1
    result = _profile_response(user, tenant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if get_user_by_email(db, profile.email):
            raise HTTPException(409, "Email already registered")
        raise
    return result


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
    _lock_account(db, current_user)
    if not verify_password(password_in.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.hashed_password = get_password_hash(password_in.new_password)
    current_user.session_version += 1
    db.commit()
    return {"message": "Password reset successfully"}
