from decimal import Decimal

from pydantic import AnyHttpUrl, EmailStr, Field, SecretStr, StringConstraints, field_validator, model_validator
from pydantic_settings import BaseSettings
from typing import Annotated


class Settings(BaseSettings):
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    SMS_OTP_REQUIRED: bool = False
    TWILIO_ACCOUNT_SID: str | None = None
    TWILIO_AUTH_TOKEN: SecretStr | None = None
    TWILIO_VERIFY_SERVICE_SID: Annotated[str, StringConstraints(pattern=r"^VA[0-9a-fA-F]{32}$")] | None = None

    DATABASE_URL: str
    ADDITIONAL_FRONTEND_ORIGINS: str = ""
    WIDGET_ALLOWED_ORIGINS: str = ""
    SAAS_MONTHLY_PLAN_NAME: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = "Monthly"
    SAAS_MONTHLY_AMOUNT: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    SAAS_CURRENCY: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "PHP"
    SAAS_PAYMENT_INSTRUCTIONS: str = ""
    SAAS_SUPPORT_EMAIL: EmailStr | None = None
    SAAS_BILLING_URL: AnyHttpUrl | None = None
    SAAS_REMINDER_DAYS: str = "1,4,7"
    SAAS_SMTP_HOST: str | None = None
    SAAS_SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SAAS_SMTP_FROM: EmailStr | None = None
    SAAS_SMTP_USERNAME: str | None = None
    SAAS_SMTP_PASSWORD: str | None = None
    SAAS_DELETION_RETENTION_DAYS: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_sms_settings(self):
        if self.SMS_OTP_REQUIRED and not all((self.TWILIO_ACCOUNT_SID, self.TWILIO_AUTH_TOKEN, self.TWILIO_VERIFY_SERVICE_SID)):
            raise ValueError("SMS_OTP_REQUIRED needs Twilio Verify credentials")
        return self

    @field_validator("SAAS_REMINDER_DAYS")
    @classmethod
    def validate_reminder_days(cls, value: str) -> str:
        if not value:
            return value
        days = sorted(set(map(int, value.split(","))))
        if days[0] < 1 or days[-1] > 7:
            raise ValueError("Reminder days must be between 1 and 7")
        return ",".join(map(str, days))

    class Config:
        env_file = ".env"
        extra = "ignore"  # Prevents crashes if extra env variables are present


settings = Settings()
