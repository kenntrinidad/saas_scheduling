from contextlib import contextmanager

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.config import settings
from app.core.security import read_token
from app.core.workspaces import workspace_session
from app.models.subscription import PlatformAdmin
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User
from app.services.subscriptions import lock_subscription, require_workspace_access

oath2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")

def requires_sms(db: Session, user: User) -> bool:
    if not settings.SMS_OTP_REQUIRED:
        return False
    membership = db.get(TenantMembership, user.id)
    return db.get(PlatformAdmin, user.id) is not None or (
        membership is not None and membership.tenant.owner_id == user.id
    )


def get_current_user(
    token: str = Depends(oath2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"}
    )
    claims = read_token(token)
    user_id = claims.get("uid")
    if claims.get("purpose") != "session" or not isinstance(user_id, (str, int)):
        raise credentials_exception
    user = db.get(User, user_id)
    if (user is None or not user.is_active or claims.get("version") != user.session_version
        or (requires_sms(db, user) and claims.get("sms") is not True)):
        raise credentials_exception
    return user

def get_current_tenant(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Tenant:
    membership = db.get(TenantMembership, current_user.id)
    if membership is None:
        raise HTTPException(status_code=403, detail="No business workspace")
    return membership.tenant


class OperationalWriteSession(Session):
    def check_access(self) -> None:
        tenant, _ = lock_subscription(self, self.info["tenant_id"])
        require_workspace_access(self, tenant, public=self.info["public"])

    def commit(self) -> None:
        self.flush()
        self.check_access()
        super().commit()


@contextmanager
def workspace_write_session(db: Session, tenant: Tenant, *, public: bool = False):
    tenant_id = tenant.id
    with workspace_session(db, tenant, session_class=OperationalWriteSession) as workspace_db:
        workspace_db.info.update(tenant_id=tenant_id, public=public)
        workspace_db.check_access()
        yield workspace_db


def get_workspace_db(
    request: Request,
    tenant: Tenant = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    require_workspace_access(db, tenant)
    if request.method in {"GET", "HEAD"}:
        with workspace_session(db, tenant) as workspace_db:
            yield workspace_db
    else:
        with workspace_write_session(db, tenant) as workspace_db:
            yield workspace_db


def get_current_owner(
    current_user: User = Depends(get_current_user),
    tenant: Tenant = Depends(get_current_tenant),
) -> User:
    if tenant.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner privileges required"
        )
    return current_user


def get_platform_admin(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if db.get(PlatformAdmin, current_user.id) is None:
        raise HTTPException(status_code=403, detail="Platform administrator access required")
    return current_user
