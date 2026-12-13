"""Weekly progress summary.

Looks at the last 7 days (today and the 6 days before it, by the player's own midnight) and
compares them with the 7 days before that. It reads numbers the site already keeps: the daily
practice counts, puzzle results and opening review schedule. Nothing new is stored.
"""
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import text

from chess_coach import daily, spaced

WINDOW_DAYS = 7


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine
    return default_engine


def _utc_text(day_iso: str, offset_minutes: int) -> str:
    """The moment a local day starts, as 'YYYY-MM-DD HH:MM:SS' in UTC (how puzzle times are stored)."""
    d = date.fromisoformat(day_iso)
    start = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) - timedelta(minutes=offset_minutes)
    return start.strftime("%Y-%m-%d %H:%M:%S")


def _totals(days: list) -> dict:
    puzzles = sum(d["puzzles"] for d in days)
    openings = sum(d["openings"] for d in days)
    return {
        "puzzles": puzzles,
        "openings": openings,
        "total": puzzles + openings,
        "active_days": sum(1 for d in days if d["total"] > 0),
        "goal_days": sum(1 for d in days if d["met"]),
    }


def _solve_numbers(conn, username: str, start_text: str, end_text: Optional[str]) -> dict:
    sql = ("SELECT COUNT(*), SUM(solved) FROM puzzle_attempts "
           "WHERE lower(username) = lower(:u) AND attempted_at >= :s")
    params = {"u": username, "s": start_text}
    if end_text:
        sql += " AND attempted_at < :e"
        params["e"] = end_text
    row = conn.execute(text(sql), params).fetchone()
    attempts = int(row[0] or 0)
    solved = int(row[1] or 0)
    return {"attempts": attempts, "solved": solved,
            "pct": int(round(100 * solved / attempts)) if attempts else None}


def get_weekly(user_id: int, username: str, tz_offset=None, now: Optional[int] = None,
               weak_openings: Optional[list] = None, engine=None) -> dict:
    now = int(time.time()) if now is None else int(now)
    status = daily.get_status(user_id, tz_offset, now=now, engine=engine)   # also remembers the time zone
    offset = status["tz_offset"]
    today = status["today"]["day"]
    today_date = date.fromisoformat(today)

    first = (today_date - timedelta(days=2 * WINDOW_DAYS - 1)).isoformat()
    with _engine(engine).connect() as conn:
        rows = conn.execute(text("""
            SELECT day, puzzles, openings, met FROM daily_activity
            WHERE user_id = :u AND day >= :first AND day <= :today
        """), {"u": user_id, "first": first, "today": today}).fetchall()
        by_day = {r[0]: r for r in rows}

        this_start = (today_date - timedelta(days=WINDOW_DAYS - 1)).isoformat()
        prev_start = (today_date - timedelta(days=2 * WINDOW_DAYS - 1)).isoformat()
        this_text = _utc_text(this_start, offset)
        prev_text = _utc_text(prev_start, offset)
        puzzle_this = _solve_numbers(conn, username, this_text, None)
        puzzle_prev = _solve_numbers(conn, username, prev_text, this_text)

    def build(back_from: int, count: int) -> list:
        out = []
        for back in range(back_from + count - 1, back_from - 1, -1):
            d = (today_date - timedelta(days=back)).isoformat()
            r = by_day.get(d)
            puzzles, openings, met = (r[1], r[2], bool(r[3])) if r else (0, 0, False)
            out.append({"day": d, "puzzles": puzzles, "openings": openings,
                        "total": puzzles + openings, "met": met})
        return out

    this_days = build(0, WINDOW_DAYS)
    prev_days = build(WINDOW_DAYS, WINDOW_DAYS)

    reviews = spaced.get_due(user_id, 0, now=now, engine=engine)
    this_week = _totals(this_days)
    last_week = _totals(prev_days)
    this_week["solve_pct"] = puzzle_this["pct"]
    this_week["puzzle_attempts"] = puzzle_this["attempts"]
    this_week["puzzles_solved"] = puzzle_this["solved"]
    last_week["solve_pct"] = puzzle_prev["pct"]
    last_week["puzzle_attempts"] = puzzle_prev["attempts"]
    last_week["puzzles_solved"] = puzzle_prev["solved"]

    return {
        "tz_offset": offset,
        "start": this_days[0]["day"],
        "end": today,
        "goal": status["goal"],
        "streak": status["streak"],
        "best_streak": status["best_streak"],
        "days": this_days,
        "this_week": this_week,
        "last_week": last_week,
        "openings": {"total": reviews["total"], "due": reviews["due"], "learned": reviews["learned"]},
        "weak_openings": list(weak_openings or [])[:3],
    }
