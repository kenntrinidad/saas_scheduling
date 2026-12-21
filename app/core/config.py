from decimal import Decimal

from pydantic import EmailStr, Field, StringConstraints
from pydantic_settings import BaseSettings
from typing import Annotated


class Settings(BaseSettings):
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    DATABASE_URL: str
    ADDITIONAL_FRONTEND_ORIGINS: str = ""
    WIDGET_ALLOWED_ORIGINS: str = ""
    SAAS_MONTHLY_PLAN_NAME: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = "Monthly"
    SAAS_MONTHLY_AMOUNT: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    SAAS_CURRENCY: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "PHP"
    SAAS_PAYMENT_INSTRUCTIONS: str = ""
    SAAS_SUPPORT_EMAIL: EmailStr | None = None

    class Config:
        env_file = ".env"
        extra = "ignore"  # Prevents crashes if extra env variables are present


settings = Settings()
