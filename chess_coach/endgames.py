"""Which endgame lessons a player has finished.

The lessons themselves live on the page. The server only remembers, for each lesson id, how many
times the player finished it and the fewest mistakes in a finished run.
"""
import re
import time
from typing import Optional

from sqlalchemy import text

MAX_LESSONS_PER_USER = 200
MAX_MISTAKES = 999
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class EndgameError(Exception):
    """Something the user can be told about."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def valid_lesson_id(lesson) -> bool:
    return isinstance(lesson, str) and bool(_ID_RE.match(lesson))


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine   # imported late so tests do not need it
    return default_engine


def init_endgame_table(engine=None):
    with _engine(engine).connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS endgame_progress (
                user_id INTEGER NOT NULL,
                lesson TEXT NOT NULL,
                completions INTEGER NOT NULL,
                best_mistakes INTEGER NOT NULL,
                last_completed_at BIGINT NOT NULL,
                PRIMARY KEY (user_id, lesson)
            )
        """))
        conn.commit()


def record_result(user_id: int, lesson: str, mistakes: int,
                  now: Optional[int] = None, engine=None) -> dict:
    """Save a finished run of a lesson."""
    if not valid_lesson_id(lesson):
        raise EndgameError(400, "That is not a valid lesson.")
    try:
        mistakes = int(mistakes)
    except (TypeError, ValueError):
        raise EndgameError(400, "That is not a valid number of mistakes.")
    mistakes = max(0, min(mistakes, MAX_MISTAKES))
    now = int(time.time()) if now is None else int(now)
    where = {"u": user_id, "l": lesson}

    with _engine(engine).connect() as conn:
        row = conn.execute(text(
            "SELECT completions, best_mistakes FROM endgame_progress WHERE user_id = :u AND lesson = :l"
        ), where).fetchone()
        if row is None:
            count = conn.execute(text(
                "SELECT COUNT(*) FROM endgame_progress WHERE user_id = :u"
            ), {"u": user_id}).fetchone()[0]
            if count >= MAX_LESSONS_PER_USER:
                raise EndgameError(400, "You have reached the limit of saved lessons.")
            inserted = conn.execute(text("""
                INSERT INTO endgame_progress (user_id, lesson, completions, best_mistakes, last_completed_at)
                VALUES (:u, :l, 1, :m, :now)
                ON CONFLICT (user_id, lesson) DO NOTHING
            """), {**where, "m": mistakes, "now": now})
            conn.commit()
            if inserted.rowcount == 1:
                return {"completions": 1, "best_mistakes": mistakes}
            # another request saved this lesson a moment ago: count this run on top of it
            row = conn.execute(text(
                "SELECT completions, best_mistakes FROM endgame_progress WHERE user_id = :u AND lesson = :l"
            ), where).fetchone()
        completions = int(row[0]) + 1
        best = min(int(row[1]), mistakes)
        conn.execute(text("""
            UPDATE endgame_progress SET completions = :c, best_mistakes = :b, last_completed_at = :now
            WHERE user_id = :u AND lesson = :l
        """), {**where, "c": completions, "b": best, "now": now})
        conn.commit()
        return {"completions": completions, "best_mistakes": best}


def get_progress(user_id: int, engine=None) -> dict:
    with _engine(engine).connect() as conn:
        rows = conn.execute(text(
            "SELECT lesson, completions, best_mistakes, last_completed_at "
            "FROM endgame_progress WHERE user_id = :u"
        ), {"u": user_id}).fetchall()
    return {"lessons": {r[0]: {"completions": int(r[1]), "best_mistakes": int(r[2]),
                               "last_completed_at": int(r[3])} for r in rows}}
