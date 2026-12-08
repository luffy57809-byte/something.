"""Spaced repetition for the opening trainer.

Every position where the player had to choose a move is saved with a review date.
Getting it right on the first try pushes the date further away (1 day, 3 days, then
longer and longer). A wrong first try brings it back the next day. The Review button
shows the positions whose date has come.

The database functions take an optional `engine` so tests can use a throwaway SQLite
file. In the app they use the site's normal engine.
"""
import re
import time
from typing import Optional

from sqlalchemy import text

from chess_coach.openings import valid_fen

DAY = 86400
INITIAL_EASE = 2.5
MIN_EASE = 1.3
MAX_EASE = 3.0
MAX_INTERVAL_DAYS = 180
LEARNED_DAYS = 21            # a position is "learned" once its gap is at least this long
MAX_CARDS_PER_USER = 3000
MAX_BATCH = 50
MAX_LINE_CHARS = 200


class ReviewError(Exception):
    """Something the user can be told about."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


# ---------- positions ----------

def fen_key(fen: str) -> str:
    """Board, side to move, castling and en passant. The move counters are dropped so the
    same position always has the same key, whatever move order reached it."""
    return " ".join(fen.split(" ")[:4])


def full_fen(key: str) -> str:
    return key + " 0 1"


def color_of(key: str) -> str:
    return "white" if key.split(" ")[1] == "w" else "black"


def clean_line(line: Optional[str]) -> str:
    """The move list shown with a position, such as "1. e4 e5 2. Nf3". Keep only the
    characters a move list can contain."""
    s = " ".join((line or "").split())            # tabs and newlines become single spaces first
    s = re.sub(r"[^0-9A-Za-z.+#=\- ]", "", s)
    return s[:MAX_LINE_CHARS]


# ---------- the schedule ----------

def next_state(state: Optional[dict], correct: bool, now: int) -> dict:
    """The new schedule after an answer. `state` is None for a position seen for the first time."""
    s = state or {"ease": INITIAL_EASE, "interval_days": 0, "reps": 0, "lapses": 0}
    ease, interval, reps, lapses = s["ease"], s["interval_days"], s["reps"], s["lapses"]
    if correct:
        reps += 1
        if reps == 1:
            interval = 1
        elif reps == 2:
            interval = 3
        else:
            interval = min(MAX_INTERVAL_DAYS, max(interval + 1, round(interval * ease)))
        ease = min(MAX_EASE, ease + 0.05)
    else:
        lapses += 1
        reps = 0
        interval = 1
        ease = max(MIN_EASE, ease - 0.2)
    return {
        "ease": round(ease, 2),
        "interval_days": int(interval),
        "reps": reps,
        "lapses": lapses,
        "due_at": int(now + interval * DAY),
    }


# ---------- database ----------

def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine   # imported late so tests do not need it
    return default_engine


def init_reviews_table(engine=None):
    with _engine(engine).connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS opening_reviews (
                user_id INTEGER NOT NULL,
                fen_key TEXT NOT NULL,
                line TEXT,
                ease REAL NOT NULL,
                interval_days INTEGER NOT NULL,
                reps INTEGER NOT NULL,
                lapses INTEGER NOT NULL,
                due_at BIGINT NOT NULL,
                last_reviewed_at BIGINT NOT NULL,
                PRIMARY KEY (user_id, fen_key)
            )
        """))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_opening_reviews_due ON opening_reviews (user_id, due_at)"
        ))
        conn.commit()


def record_review(user_id: int, fen: str, correct: bool, line: str = "",
                  now: Optional[int] = None, engine=None) -> dict:
    """Save the result of the player's FIRST try at a position and update its schedule."""
    if not valid_fen(fen):
        raise ReviewError(400, "That is not a valid position.")
    key = fen_key(fen)
    now = int(time.time()) if now is None else int(now)
    line = clean_line(line)
    where = {"u": user_id, "k": key}

    with _engine(engine).connect() as conn:
        row = conn.execute(text(
            "SELECT ease, interval_days, reps, lapses, due_at, line "
            "FROM opening_reviews WHERE user_id = :u AND fen_key = :k"
        ), where).fetchone()

        if row is None:
            count = conn.execute(text(
                "SELECT COUNT(*) FROM opening_reviews WHERE user_id = :u"
            ), {"u": user_id}).fetchone()[0]
            if count >= MAX_CARDS_PER_USER:
                raise ReviewError(400, "You have reached the limit of saved positions.")
            new = next_state(None, correct, now)
            conn.execute(text("""
                INSERT INTO opening_reviews
                (user_id, fen_key, line, ease, interval_days, reps, lapses, due_at, last_reviewed_at)
                VALUES (:u, :k, :line, :ease, :interval, :reps, :lapses, :due, :now)
                ON CONFLICT (user_id, fen_key) DO NOTHING
            """), {**where, "line": line, "ease": new["ease"], "interval": new["interval_days"],
                   "reps": new["reps"], "lapses": new["lapses"], "due": new["due_at"], "now": now})
            conn.commit()
            return {"stored": True, "early": False,
                    "interval_days": new["interval_days"], "due_at": new["due_at"]}

        state = {"ease": row[0], "interval_days": row[1], "reps": row[2], "lapses": row[3]}
        due_at = row[4]
        if correct and now < due_at:
            # Practising a position before it is due is fine, but it does not move the date
            return {"stored": True, "early": True,
                    "interval_days": state["interval_days"], "due_at": due_at}

        new = next_state(state, correct, now)
        conn.execute(text("""
            UPDATE opening_reviews
            SET ease = :ease, interval_days = :interval, reps = :reps, lapses = :lapses,
                due_at = :due, last_reviewed_at = :now, line = :line
            WHERE user_id = :u AND fen_key = :k
        """), {**where, "line": line or row[5] or "", "ease": new["ease"], "interval": new["interval_days"],
               "reps": new["reps"], "lapses": new["lapses"], "due": new["due_at"], "now": now})
        conn.commit()
        return {"stored": True, "early": False,
                "interval_days": new["interval_days"], "due_at": new["due_at"]}


def get_due(user_id: int, limit: int = 10, now: Optional[int] = None, engine=None) -> dict:
    """The positions whose review date has come (oldest first), with counts for the page."""
    limit = max(0, min(int(limit), MAX_BATCH))
    now = int(time.time()) if now is None else int(now)

    with _engine(engine).connect() as conn:
        counts = conn.execute(text("""
            SELECT COUNT(*),
                   SUM(CASE WHEN due_at <= :now THEN 1 ELSE 0 END),
                   SUM(CASE WHEN interval_days >= :learned THEN 1 ELSE 0 END),
                   MIN(CASE WHEN due_at > :now THEN due_at END)
            FROM opening_reviews WHERE user_id = :u
        """), {"u": user_id, "now": now, "learned": LEARNED_DAYS}).fetchone()
        rows = []
        if limit:
            rows = conn.execute(text("""
                SELECT fen_key, line, interval_days, lapses
                FROM opening_reviews
                WHERE user_id = :u AND due_at <= :now
                ORDER BY due_at ASC
                LIMIT :lim
            """), {"u": user_id, "now": now, "lim": limit}).fetchall()

    return {
        "total": int(counts[0] or 0),
        "due": int(counts[1] or 0),
        "learned": int(counts[2] or 0),
        "next_due_at": int(counts[3]) if counts[3] is not None else None,
        "cards": [{
            "fen": full_fen(r[0]),
            "color": color_of(r[0]),
            "line": r[1] or "",
            "interval_days": r[2],
            "lapses": r[3],
        } for r in rows],
    }
