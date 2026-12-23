"""Send and verify account codes through Twilio Verify."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import read_token, sign_token
from app.models.user import User
from app.schemas.user import SmsChallenge, SmsCode


def _provider_request(resource: str, fields: dict) -> dict:
    credentials = f"{settings.TWILIO_ACCOUNT_SID}:{settings.TWILIO_AUTH_TOKEN.get_secret_value()}"
    request = Request(
        f"https://verify.twilio.com/v2/Services/{settings.TWILIO_VERIFY_SERVICE_SID}/{resource}",
        data=urlencode(fields).encode(),
        headers={"Authorization": "Basic " + b64encode(credentials.encode()).decode()},
    )
    try:
        with urlopen(request, timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404 and resource == "VerificationCheck":
            return {}
        if error.code == 429:
            raise HTTPException(429, "Too many verification attempts. Please try again later.") from None
    except (URLError, OSError, ValueError):
        pass
    raise HTTPException(503, "SMS verification is temporarily unavailable. Please try again.") from None


def start(db: Session, user: User, number: str, purpose: str) -> SmsChallenge:
    now = datetime.now(timezone.utc)
    if user.sms_sent_at is not None and user.sms_sent_at > now - timedelta(seconds=30):
        raise HTTPException(429, "Please wait 30 seconds before requesting another code.")
    claims = {"purpose": purpose, "uid": user.id, "version": user.session_version}
    user.sms_sent_at = now
    db.commit()
    result = _provider_request("Verifications", {"To": number, "Channel": "sms"})
    if result.get("status") != "pending" or not result.get("sid"):
        raise HTTPException(503, "The verification code could not be sent. Please try again.")
    return SmsChallenge(
        challenge=sign_token({**claims, "sid": result["sid"], "number": number}, 10),
        mobile_ending=number[-4:],
    )


def verify(user: User, number: str, purpose: str, attempt: SmsCode) -> None:
    claims = read_token(attempt.challenge)
    if (claims.get("purpose") != purpose or claims.get("uid") != user.id
        or claims.get("version") != user.session_version or claims.get("number") != number):
        raise HTTPException(400, "This verification expired. Request a new code.")
    result = _provider_request("VerificationCheck", {"VerificationSid": claims["sid"], "Code": attempt.code})
    if result.get("status") != "approved" or result.get("to") != number:
        raise HTTPException(400, "The code is incorrect or expired.")
