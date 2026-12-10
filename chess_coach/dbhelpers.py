"""Small database helpers that need no database connection."""
from typing import Optional


def sqlite_friendly(statement: str) -> str:
    """Postgres numbers new rows with SERIAL. SQLite needs this spelling to do the same,
    otherwise every new row gets an empty id."""
    return statement.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")


def which_field_clashed(error: Exception, fields=("username", "email")) -> Optional[str]:
    """Which unique column a failed insert ran into, or None if it was some other error.

    Only the database's own message is read. The wrapper SQLAlchemy raises also contains the
    whole SQL statement, which mentions every column and so tells nothing.
    """
    message = str(getattr(error, "orig", error)).lower()
    for field in fields:
        if ("users.%s" % field in message            # SQLite: UNIQUE constraint failed: users.email
                or "users_%s_key" % field in message     # Postgres: constraint "users_email_key"
                or "(%s)=" % field in message):          # Postgres: Key (email)=(a@b.c) already exists
            return field
    return None
