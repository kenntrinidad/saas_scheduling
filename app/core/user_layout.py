"""Keep shared account references compatible with existing PostgreSQL databases."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Column, ColumnDefault, Integer, String, inspect
from sqlalchemy.engine import Connection

from app.core.database import Base
from app.models.user import User


def _text_id(max_length: int | None) -> str:
    value = uuid4()
    if max_length is None or max_length >= 36:
        return str(value)
    if max_length < 16:
        raise RuntimeError("The legacy account key column is too short for generated identifiers")
    return value.hex[:max_length]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _needs_insert_value(column: dict | None) -> bool:
    return bool(
        column and not column["nullable"] and column["default"] is None
        and not column.get("identity") and not column.get("computed")
    )


def match_existing_user_layout(connection: Connection) -> None:
    inspector = inspect(connection)
    if connection.dialect.name != "postgresql" or not inspector.has_table("users", schema="saas_sched"):
        return

    columns = {column["name"]: column for column in inspector.get_columns("users", schema="saas_sched")}
    user_table = User.__table__
    id_column = user_table.c.id
    id_type = columns["id"]["type"]
    if not isinstance(id_type, (Integer, String)):
        raise RuntimeError(f"Unsupported saas_sched.users.id type: {id_type}")

    id_column.type = id_type
    if isinstance(id_type, String) and id_column.default is None:
        id_column.default = ColumnDefault(lambda: _text_id(id_type.length))
    for table in Base.metadata.tables.values():
        for key in table.foreign_keys:
            if key.target_fullname == "users.id":
                key.parent.type = id_type

    if "hashed_password" not in columns and "password_hash" in columns:
        user_table.c.hashed_password.name = "password_hash"

    # Some older tables filled required values in the ORM and have no SQL defaults.
    if _needs_insert_value(columns.get("created_at")):
        user_table.c.created_at.server_default = None
        user_table.c.created_at.default = ColumnDefault(_utc_now)

    # These legacy columns only need Core defaults, so they need no ORM properties.
    defaults = {
        "username": lambda: _text_id(getattr(columns["username"]["type"], "length", None)),
        "role": "user",
        "status": "active",
        "must_change_password": False,
        "updated_at": _utc_now,
    }
    for name, default in defaults.items():
        column = columns.get(name)
        if _needs_insert_value(column) and name not in user_table.c:
            onupdate = _utc_now if name == "updated_at" else None
            user_table.append_column(Column(name, column["type"], default=default, onupdate=onupdate))
