from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator
from typing import Annotated
from typing import Optional
from datetime import datetime
from app.schemas.subscription import AccessOut

class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None

class UserCreate(UserBase):
    password: str

class OwnerRegistration(UserCreate):
    business_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def check_password_bytes(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        return password

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class PasswordResetRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)

class UserOut(UserBase):
    id: int                          # ← change from str to int
    is_active: bool
    is_owner: bool
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str

class WorkspaceUserOut(UserOut):
    workspace: WorkspaceOut

class SessionUserOut(UserOut):
    workspace: WorkspaceOut | None
    workspace_access: AccessOut | None
    is_platform_admin: bool

class Token(BaseModel):
    access_token: str
    token_type: str
