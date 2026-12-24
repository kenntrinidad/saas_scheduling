import re

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, StringConstraints
from typing import Annotated
from typing import Optional
from datetime import datetime
from app.models.user import UserId
from app.schemas.subscription import AccessOut


def normalize_mobile(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Enter a mobile number with its country code")
    value = re.sub(r"[ ()-]", "", value.strip())
    if re.fullmatch(r"09[0-9]{9}", value):
        value = "+63" + value[1:]
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", value):
        raise ValueError("Enter a mobile number with its country code, such as +639171234567")
    return value


MobileNumber = Annotated[str, BeforeValidator(normalize_mobile)]
BusinessName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def check_password_bytes(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes")
    return password


NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=72), AfterValidator(check_password_bytes)]

class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None

class UserCreate(UserBase):
    password: str

class OwnerRegistration(UserCreate):
    business_name: BusinessName | None = None
    mobile_number: MobileNumber
    password: NewPassword

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class PasswordResetRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)

class UserOut(UserBase):
    id: UserId
    is_active: bool
    is_owner: bool
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

class BookingContact(BaseModel):
    booking_contact_phone: MobileNumber | None = None
    booking_contact_email: Annotated[EmailStr, Field(max_length=254)] | None = None


class WorkspaceOut(BookingContact):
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


class SmsChallenge(BaseModel):
    challenge: str
    mobile_ending: str


class SmsCode(BaseModel):
    challenge: str = Field(max_length=2048)
    code: str = Field(pattern=r"^[0-9]{4,10}$")


class ProfileOut(BookingContact):
    business_name: str | None
    email: EmailStr
    mobile_number: str | None


class ProfileUpdate(BookingContact):
    business_name: BusinessName | None = None
    email: EmailStr
    mobile_number: MobileNumber
    current_password: str = Field(min_length=1, max_length=72)
    verification: SmsCode | None = None
