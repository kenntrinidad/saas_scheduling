"""Keep shared account references compatible with existing PostgreSQL databases."""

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


def match_existing_user_layout(connection: Connection) -> None:
    inspector = inspect(connection)
    if connection.dialect.name != "postgresql" or not inspector.has_table("users", schema="public"):
        return

    columns = {column["name"]: column for column in inspector.get_columns("users", schema="public")}
    user_table = User.__table__
    id_column = user_table.c.id
    id_type = columns["id"]["type"]
    if not isinstance(id_type, (Integer, String)):
        raise RuntimeError(f"Unsupported public.users.id type: {id_type}")

    id_column.type = id_type
    if isinstance(id_type, String) and id_column.default is None:
        id_column.default = ColumnDefault(lambda: _text_id(id_type.length))
    for table in Base.metadata.tables.values():
        for key in table.foreign_keys:
            if key.target_fullname == "users.id":
                key.parent.type = id_type

    if "hashed_password" not in columns and "password_hash" in columns:
        user_table.c.hashed_password.name = "password_hash"

    # Older account tables may require a username even though sign-in uses email.
    # These columns are needed for INSERT defaults, so they need no ORM properties.
    defaults = {
        "username": lambda: _text_id(getattr(columns["username"]["type"], "length", None)),
        "role": "user",
        "status": "active",
        "must_change_password": False,
    }
    for name, default in defaults.items():
        column = columns.get(name)
        if (
            column and not column["nullable"] and column["default"] is None
            and not column.get("identity") and not column.get("computed") and name not in user_table.c
        ):
            user_table.append_column(Column(name, column["type"], default=default))
