"""Share links for analyzed games.

A signed-in player can turn a game report into a link that anyone can open without an account.
The link holds a long random token, so it cannot be guessed, and the player can switch it off
again at any time. Sharing the same game twice gives the same link back.
"""
import re
import secrets
import time
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

MAX_LINKS_PER_USER = 200
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class ShareError(Exception):
    """Something the user can be told about."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine
    return default_engine


def init_share_table(engine=None):
    with _engine(engine).connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS shared_games (
                token TEXT PRIMARY KEY,
                game_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
        """))
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS shared_games_user_game ON shared_games (user_id, game_id)"
        ))
        conn.commit()


def looks_like_token(token) -> bool:
    return isinstance(token, str) and bool(TOKEN_PATTERN.match(token))


def _existing(conn, user_id, game_id) -> Optional[str]:
    row = conn.execute(text(
        "SELECT token FROM shared_games WHERE user_id = :u AND game_id = :g"
    ), {"u": user_id, "g": game_id}).fetchone()
    return row[0] if row else None


def get_share(user_id: int, game_id: str, engine=None) -> Optional[str]:
    """The link this player already made for the game, or None."""
    with _engine(engine).connect() as conn:
        return _existing(conn, user_id, game_id)


def create_share(user_id: int, game_id: str, now: Optional[int] = None, engine=None,
                 make_token=None) -> str:
    """Make (or fetch) the share link for a game and return its token."""
    game_id = (game_id or "").strip()
    if not game_id or len(game_id) > 300:
        raise ShareError(400, "That game could not be shared.")
    make_token = make_token or (lambda: secrets.token_urlsafe(16))
    now = int(time.time()) if now is None else int(now)
    with _engine(engine).connect() as conn:
        found = _existing(conn, user_id, game_id)
        if found:
            return found
        count = conn.execute(text(
            "SELECT COUNT(*) FROM shared_games WHERE user_id = :u"
        ), {"u": user_id}).fetchone()[0]
        if count >= MAX_LINKS_PER_USER:
            raise ShareError(400, "You have reached the limit of %d shared games. "
                                  "Stop sharing one to make room." % MAX_LINKS_PER_USER)
        token = make_token()
        try:
            conn.execute(text("""
                INSERT INTO shared_games (token, game_id, user_id, created_at)
                VALUES (:t, :g, :u, :n)
            """), {"t": token, "g": game_id, "u": user_id, "n": now})
            conn.commit()
        except IntegrityError:
            conn.rollback()                      # two clicks at once: use the link that won
            found = _existing(conn, user_id, game_id)
            if found:
                return found
            raise
        return token


def game_for_token(token: str, engine=None) -> Optional[str]:
    """The game a link points at, or None when the link is unknown or switched off."""
    if not looks_like_token(token):
        return None
    with _engine(engine).connect() as conn:
        row = conn.execute(text(
            "SELECT game_id FROM shared_games WHERE token = :t"
        ), {"t": token}).fetchone()
    return row[0] if row else None


def revoke_share(user_id: int, token: str, engine=None) -> bool:
    """Switch a link off. Only the player who made it can do that."""
    if not looks_like_token(token):
        return False
    with _engine(engine).connect() as conn:
        result = conn.execute(text(
            "DELETE FROM shared_games WHERE token = :t AND user_id = :u"
        ), {"t": token, "u": user_id})
        conn.commit()
        return result.rowcount > 0
