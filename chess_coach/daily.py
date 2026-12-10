"""Daily goal and streak.

Every puzzle attempt and every opening position practised adds one to today's count. Reaching
the goal marks the day as done, and a streak is the number of days in a row that were done.

A "day" follows the player's own midnight. The browser sends its time zone offset (minutes
ahead of UTC) and it is remembered, so the counting that happens inside the puzzle and
opening endpoints uses the same day boundary as the page.
"""
from datetime import date, datetime, timedelta, timezone
import time
from typing import Optional

from sqlalchemy import text

DEFAULT_GOAL = 10
MIN_GOAL = 1
MAX_GOAL = 100
HISTORY_DAYS = 400
KINDS = ("puzzles", "openings")      # the two counters; also used as column names


class DailyError(Exception):
    """Something the user can be told about."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def clamp_offset(minutes) -> int:
    try:
        return max(-840, min(840, int(minutes)))
    except (TypeError, ValueError):
        return 0


def local_day(now: int, offset_minutes: int) -> str:
    """The calendar day (YYYY-MM-DD) it is for someone whose clock is offset_minutes ahead of UTC."""
    moment = datetime.fromtimestamp(int(now) + offset_minutes * 60, tz=timezone.utc)
    return moment.strftime("%Y-%m-%d")


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine
    return default_engine


def init_daily_tables(engine=None):
    with _engine(engine).connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS daily_activity (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                puzzles INTEGER NOT NULL DEFAULT 0,
                openings INTEGER NOT NULL DEFAULT 0,
                met INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS daily_goal (
                user_id INTEGER PRIMARY KEY,
                goal INTEGER NOT NULL,
                tz_offset INTEGER NOT NULL DEFAULT 0
            )
        """))
        conn.commit()


def _goal_row(conn, user_id):
    row = conn.execute(text(
        "SELECT goal, tz_offset FROM daily_goal WHERE user_id = :u"
    ), {"u": user_id}).fetchone()
    if row is None:
        return DEFAULT_GOAL, 0, False
    return row[0], row[1], True


def _mark_met(conn, user_id, day, goal):
    """A day that has reached the goal stays done, even if the goal is raised later."""
    conn.execute(text("""
        UPDATE daily_activity SET met = 1
        WHERE user_id = :u AND day = :d AND puzzles + openings >= :g
    """), {"u": user_id, "d": day, "g": goal})


def record_activity(user_id: int, kind: str, now: Optional[int] = None, engine=None) -> None:
    """Add one to today's count of puzzles or opening positions."""
    if kind not in KINDS:
        raise ValueError("unknown kind")
    now = int(time.time()) if now is None else int(now)
    with _engine(engine).connect() as conn:
        goal, offset, _ = _goal_row(conn, user_id)
        day = local_day(now, offset)
        where = {"u": user_id, "d": day}
        conn.execute(text("""
            INSERT INTO daily_activity (user_id, day, puzzles, openings, met)
            VALUES (:u, :d, 0, 0, 0)
            ON CONFLICT (user_id, day) DO NOTHING
        """), where)
        conn.execute(text(
            "UPDATE daily_activity SET " + kind + " = " + kind + " + 1 WHERE user_id = :u AND day = :d"
        ), where)
        _mark_met(conn, user_id, day, goal)
        conn.commit()


def set_goal(user_id: int, goal, tz_offset=None, now: Optional[int] = None, engine=None) -> dict:
    if isinstance(goal, bool) or not isinstance(goal, int) or not (MIN_GOAL <= goal <= MAX_GOAL):
        raise DailyError(400, "Pick a goal between %d and %d." % (MIN_GOAL, MAX_GOAL))
    now = int(time.time()) if now is None else int(now)
    with _engine(engine).connect() as conn:
        _, stored_offset, _ = _goal_row(conn, user_id)
        offset = stored_offset if tz_offset is None else clamp_offset(tz_offset)
        conn.execute(text("""
            INSERT INTO daily_goal (user_id, goal, tz_offset) VALUES (:u, :g, :tz)
            ON CONFLICT (user_id) DO UPDATE SET goal = :g, tz_offset = :tz
        """), {"u": user_id, "g": goal, "tz": offset})
        _mark_met(conn, user_id, local_day(now, offset), goal)    # lowering the goal can finish today
        conn.commit()
    return get_status(user_id, offset, now=now, engine=engine)


def _streaks(met_days: set, today: str):
    """(current streak, best streak). Today not being done yet does not break the current streak."""
    day = date.fromisoformat(today)
    if today not in met_days:
        day -= timedelta(days=1)
    current = 0
    while day.isoformat() in met_days:
        current += 1
        day -= timedelta(days=1)

    best = run = 0
    previous = None
    for d in sorted(met_days):
        this = date.fromisoformat(d)
        run = run + 1 if previous is not None and this - previous == timedelta(days=1) else 1
        best = max(best, run)
        previous = this
    return current, best


def get_status(user_id: int, tz_offset=None, now: Optional[int] = None, engine=None) -> dict:
    now = int(time.time()) if now is None else int(now)
    with _engine(engine).connect() as conn:
        goal, stored_offset, has_row = _goal_row(conn, user_id)
        offset = stored_offset if tz_offset is None else clamp_offset(tz_offset)
        if tz_offset is not None and (not has_row or offset != stored_offset):
            conn.execute(text("""
                INSERT INTO daily_goal (user_id, goal, tz_offset) VALUES (:u, :g, :tz)
                ON CONFLICT (user_id) DO UPDATE SET tz_offset = :tz
            """), {"u": user_id, "g": goal, "tz": offset})
            conn.commit()

        today = local_day(now, offset)
        start = (date.fromisoformat(today) - timedelta(days=HISTORY_DAYS)).isoformat()
        rows = conn.execute(text("""
            SELECT day, puzzles, openings, met FROM daily_activity
            WHERE user_id = :u AND day >= :start ORDER BY day
        """), {"u": user_id, "start": start}).fetchall()

    by_day = {r[0]: {"puzzles": r[1], "openings": r[2], "met": bool(r[3])} for r in rows}
    met_days = {d for d, v in by_day.items() if v["met"]}
    streak, best = _streaks(met_days, today)

    mine = by_day.get(today, {"puzzles": 0, "openings": 0, "met": False})
    last7 = []
    for back in range(6, -1, -1):
        d = (date.fromisoformat(today) - timedelta(days=back)).isoformat()
        v = by_day.get(d, {"puzzles": 0, "openings": 0, "met": False})
        last7.append({"day": d, "total": v["puzzles"] + v["openings"], "met": v["met"]})

    return {
        "goal": goal,
        "tz_offset": offset,
        "today": {"day": today, "puzzles": mine["puzzles"], "openings": mine["openings"],
                  "total": mine["puzzles"] + mine["openings"]},
        "done": mine["met"],
        "streak": streak,
        "best_streak": best,
        "last7": last7,
    }
