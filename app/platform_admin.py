"""Grant platform administrator access to an existing, active account."""

import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import engine
from app.core.platform_migrations import initialize_platform
from app.core.security import hash_password
from app.core.user_layout import match_existing_user_layout
from app.crud.user import get_user_by_email
from app.models.subscription import PlatformAdmin
from app.models.user import User
from app.schemas.user import OwnerRegistration


def grant_admin(email: str, new_password: str | None = None) -> bool:
    with Session(engine) as db, db.begin():
        user = get_user_by_email(db, email)
        if new_password is not None:
            if user is not None:
                raise ValueError("Account already exists. Grant access without --create-account.")
            user = User(email=email, hashed_password=hash_password(new_password))
            db.add(user)
            db.flush()
        if user is None or not user.is_active:
            raise ValueError("No active account matches that email")
        result = db.execute(insert(PlatformAdmin.__table__).values(user_id=user.id).on_conflict_do_nothing())
        return result.rowcount == 1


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--create-account", action="store_true", help="Create a standalone admin account with a prompted password")
    parser.add_argument("--existing-schema", action="store_true", help="Use a migrated database without running migrations or updating the billing plan")
    args = parser.parse_args()
    try:
        email = TypeAdapter(EmailStr).validate_python(args.email)
    except ValidationError:
        parser.error("--email must be a valid email address")

    password = None
    if args.create_account:
        password = getpass("New account password: ")
        if password != getpass("Repeat the password: "):
            parser.error("Passwords do not match")
        try:
            OwnerRegistration(email=email, password=password)
        except ValidationError:
            parser.error("Password must be at least 8 characters and no more than 72 bytes")

    try:
        with engine.begin() as connection:
            if args.existing_schema:
                inspector = inspect(connection)
                if not inspector.has_table("platform_admins", schema="public") or not inspector.has_table("users", schema="public"):
                    raise ValueError("Apply the scheduler's database migrations before creating a platform admin.")
                columns = {column["name"] for column in inspector.get_columns("users", schema="public")}
                if not {"is_active", "is_owner"} <= columns:
                    raise ValueError("Deploy the legacy account fields migration before creating a platform admin.")
                match_existing_user_layout(connection)
            else:
                initialize_platform(connection)
        granted = grant_admin(email, password)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except IntegrityError as error:
        parser.exit(1, f"{integrity_failure_message(error)}\n")
    except SQLAlchemyError as error:
        sqlstate = getattr(getattr(error, "orig", None), "pgcode", None)
        code = f", PostgreSQL {sqlstate}" if sqlstate else ""
        parser.exit(1, f"Database operation failed ({type(error).__name__}{code}). Check the database connection and permissions.\n")
    print("Platform administrator access granted." if granted else "Account already has platform administrator access.")


if __name__ == "__main__":
    main()
