"""Grant platform administrator access to an existing, active account."""

import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import engine
from app.core.platform_migrations import initialize_platform
from app.core.security import hash_password, verify_password
from app.core.user_layout import match_existing_user_layout
from app.crud.user import get_user_by_email
from app.models.subscription import PlatformAdmin
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.user import MobileNumber, NewPassword


def grant_admin(email: str, new_password: str | None = None, mobile_number: str | None = None) -> bool:
    with Session(engine) as db, db.begin():
        user = get_user_by_email(db, email)
        if new_password is not None:
            if user is not None:
                raise ValueError("Account already exists. Grant access without --create-account.")
            user = User(email=email, hashed_password=hash_password(new_password), mobile_number=mobile_number)
            db.add(user)
            db.flush()
        if user is None or not user.is_active:
            raise ValueError("No active account matches that email")
        result = db.execute(insert(PlatformAdmin.__table__).values(user_id=user.id).on_conflict_do_nothing())
        return result.rowcount == 1


def enroll_mobile(email: str, mobile_number: str) -> None:
    with Session(engine) as db, db.begin():
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if not user or not user.is_active:
            raise ValueError("No active account matches that email")
        if db.get(PlatformAdmin, user.id) is None and not db.scalar(select(Tenant.id).where(Tenant.owner_id == user.id)):
            raise ValueError("The account is not a workspace owner or platform administrator")
        user.mobile_number = mobile_number
        user.session_version += 1
        user.sms_sent_at = None


def check_admin_account(email: str) -> None:
    with Session(engine) as db:
        user = get_user_by_email(db, email)
        if user is None:
            raise ValueError("No account with this email exists in the selected database.")
        if not user.is_active:
            raise ValueError("The account exists but is inactive.")
        if db.get(PlatformAdmin, user.id) is None:
            raise ValueError("The active account has no Platform Admin grant. Run the setup script with -GrantExisting.")
        password_hash = user.hashed_password

    password = getpass("Admin sign-in password to check: ")
    try:
        matches = verify_password(password, password_hash)
    except ValueError:
        raise ValueError("The account uses a password hash that the scheduler cannot verify.") from None
    if not matches:
        raise ValueError("The active Platform Admin account exists, but the password does not match.")
    print("Active Platform Admin account and password verified in the selected database.")


def integrity_failure_message(error: IntegrityError) -> str:
    original = error.orig
    diag = getattr(original, "diag", None)
    sqlstate = getattr(original, "pgcode", None)
    details = ", ".join(
        f"{name.replace('_name', '')}={value}"
        for name in ("table_name", "column_name", "constraint_name")
        if (value := getattr(diag, name, None))
    )
    cause = {
        "23502": "A required database column was not filled in",
        "23503": "A database reference check failed",
        "23505": "A database uniqueness check failed",
        "23514": "A database check constraint failed",
    }.get(sqlstate, "A database integrity check failed")
    if sqlstate:
        cause += f" (PostgreSQL {sqlstate})"
    if details:
        cause += f". {details}"
    return f"{cause}. No account or admin grant was committed."


def connection_failure_message(error: OperationalError) -> str:
    # Classify the driver's error without printing connection strings or raw messages.
    message = str(error.orig).casefold()
    sqlstate = getattr(error.orig, "pgcode", None)
    if sqlstate == "28P01" or any(fragment in message for fragment in (
        "authentication failed", "not permitted to log in", "no password supplied",
    )) or (
        "role " in message and "does not exist" in message
    ):
        return (
            "PostgreSQL rejected the database login. Copy the current External Database URL "
            "from Render, or use its matching database username and password."
        )
    if sqlstate == "3D000" or ("database " in message and "does not exist" in message):
        return "PostgreSQL could not find the database. Check the database name and external hostname in Render."
    if "no pg_hba.conf entry" in message or "not allowed to connect" in message:
        return "PostgreSQL denied the connection. Check external access and the IP allow list in Render."
    if any(fragment in message for fragment in ("ssl", "tls", "sni", "certificate")):
        return "The TLS connection failed. Use the complete external hostname shown in Render and keep TLS enabled."
    if any(fragment in message for fragment in ("could not translate host name", "getaddrinfo", "name or service not known")):
        return "PostgreSQL could not resolve the hostname. Copy the external hostname from Render."
    if any(fragment in message for fragment in ("timeout", "timed out", "connection refused", "network is unreachable")):
        return "PostgreSQL did not accept a connection. Check that the Render database is available and allows your current IP."
    if "too many connections" in message or "remaining connection slots" in message:
        return "PostgreSQL reached its connection limit. Retry when database connections are available."
    return "PostgreSQL connection failed. Check the Render database's status, external access, and current credentials."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email")
    parser.add_argument("--mobile", help="Mobile number for a new account or verified support enrollment")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--create-account", action="store_true", help="Create a standalone admin account with a prompted password")
    mode.add_argument("--check-connection", action="store_true", help="Check the deployed database without making changes")
    mode.add_argument("--check-account", action="store_true", help="Check the admin role and password without changing the account")
    mode.add_argument("--enroll-mobile", action="store_true", help="Set the mobile number of an identity-verified owner or admin")
    parser.add_argument("--existing-schema", action="store_true", help="Use a migrated database without running migrations or updating the billing plan")
    args = parser.parse_args()
    email = None
    mobile = None
    if not args.check_connection:
        try:
            email = TypeAdapter(EmailStr).validate_python(args.email)
        except ValidationError:
            parser.error("--email must be a valid email address")
    if args.mobile:
        if not (args.create_account or args.enroll_mobile):
            parser.error("--mobile requires --create-account or --enroll-mobile")
        try:
            mobile = TypeAdapter(MobileNumber).validate_python(args.mobile)
        except ValidationError:
            parser.error("--mobile must be a valid phone number with country code")
    if args.enroll_mobile and not mobile:
        parser.error("--enroll-mobile requires --mobile")

    try:
        if args.existing_schema or args.check_connection or args.check_account:
            with engine.connect() as connection:
                inspector = inspect(connection)
                if not inspector.has_table("platform_admins", schema="saas_sched") or not inspector.has_table("users", schema="saas_sched"):
                    raise ValueError("Connected, but the scheduler's database tables are missing. Apply the deployment migrations first.")
                columns = {column["name"] for column in inspector.get_columns("users", schema="saas_sched")}
                if not {"is_active", "is_owner"} <= columns:
                    raise ValueError("Connected, but the legacy account fields migration is missing. Deploy it first.")
                if not args.check_connection:
                    match_existing_user_layout(connection)
            print("Database connection verified.", flush=True)
            if args.check_connection:
                return
            if args.check_account:
                check_admin_account(email)
                return

        password = None
        if args.create_account:
            password = getpass("New account password: ")
            if password != getpass("Repeat the password: "):
                parser.error("Passwords do not match")
            try:
                TypeAdapter(NewPassword).validate_python(password)
            except ValidationError:
                parser.error("Password must be at least 8 characters and no more than 72 bytes")

        if not args.existing_schema:
            with engine.begin() as connection:
                initialize_platform(connection)

        if args.enroll_mobile:
            enroll_mobile(email, mobile)
            print("Mobile number updated. Existing sessions have been revoked.")
            return
        granted = grant_admin(email, password, mobile)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except IntegrityError as error:
        parser.exit(1, f"{integrity_failure_message(error)}\n")
    except OperationalError as error:
        parser.exit(1, f"{connection_failure_message(error)}\n")
    except SQLAlchemyError as error:
        sqlstate = getattr(getattr(error, "orig", None), "pgcode", None)
        code = f", PostgreSQL {sqlstate}" if sqlstate else ""
        parser.exit(1, f"Database operation failed ({type(error).__name__}{code}). Check the database connection and permissions.\n")
    print("Platform administrator access granted." if granted else "Account already has platform administrator access.")


if __name__ == "__main__":
    main()
