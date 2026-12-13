"""Rating history, built from the games a player has already analyzed.

Nothing new is stored. Every saved game keeps its original PGN, and the PGN's header lines hold
both players' ratings (WhiteElo and BlackElo) and the time control. Ratings are kept apart by time
control (bullet, blitz, rapid), because a blitz rating and a rapid rating are different numbers.
"""
import re
from typing import Optional

from sqlalchemy import text

MAX_GAMES_READ = 600          # most recent games looked at
MAX_POINTS_PER_CATEGORY = 100  # most recent points sent to the page

CATEGORY_ORDER = ("bullet", "blitz", "rapid", "daily")
CATEGORY_LABELS = {"bullet": "Bullet", "blitz": "Blitz", "rapid": "Rapid", "daily": "Daily"}

_HEADER_RE = re.compile(r'\[(\w+)\s+"([^"]*)"\]')


def pgn_headers(pgn: Optional[str]) -> dict:
    """The [Name "value"] lines at the top of a PGN."""
    if not pgn:
        return {}
    head = pgn.replace("\r\n", "\n").split("\n\n", 1)[0][:6000]
    return {name: value for name, value in _HEADER_RE.findall(head)}


def time_category(time_control: Optional[str]) -> Optional[str]:
    """bullet, blitz, rapid or daily from a TimeControl header such as "300+3", "600" or "1/86400".
    Uses the usual estimate: starting time plus 40 times the increment."""
    tc = (time_control or "").strip()
    if not tc or tc in ("-", "?"):
        return None
    if "/" in tc:
        return "daily"
    match = re.match(r"^(\d+)(?:\+(\d+))?$", tc)
    if not match:
        return None
    estimate = int(match.group(1)) + 40 * int(match.group(2) or 0)
    if estimate < 180:
        return "bullet"
    if estimate < 600:
        return "blitz"
    return "rapid"


def _rating(value) -> Optional[int]:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if 100 <= number <= 4000 else None


def _day(value: Optional[str]) -> Optional[str]:
    """2026.12.12 -> 2026-12-12 (None when the date is missing or unfinished like 2026.??.??)."""
    if not value:
        return None
    day = value.strip().replace(".", "-")
    return day if re.match(r"^\d{4}-\d{2}-\d{2}$", day) else None


def _outcome(result: Optional[str], color: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    if (result == "1-0" and color == "white") or (result == "0-1" and color == "black"):
        return "win"
    if result in ("1-0", "0-1"):
        return "loss"
    return "unknown"


def build_history(rows: list, username: str) -> dict:
    """rows: (game_id, white, black, result, pgn) for one player's games, in any order."""
    me = (username or "").lower()
    by_category = {}
    for game_id, white, black, result, pgn in rows:
        if (white or "").lower() == me:
            color = "white"
        elif (black or "").lower() == me:
            color = "black"
        else:
            continue
        headers = pgn_headers(pgn)
        category = time_category(headers.get("TimeControl"))
        mine = _rating(headers.get("WhiteElo" if color == "white" else "BlackElo"))
        if category is None or mine is None:
            continue
        theirs = _rating(headers.get("BlackElo" if color == "white" else "WhiteElo"))
        day = _day(headers.get("UTCDate")) or _day(headers.get("Date"))
        clock = (headers.get("UTCTime") or "").strip()
        by_category.setdefault(category, []).append(((day or "", clock, str(game_id)), {
            "game_id": game_id,
            "date": day,
            "rating": mine,
            "opponent_rating": theirs,
            "opponent": black if color == "white" else white,
            "outcome": _outcome(result, color),
        }))

    categories = []
    for key in CATEGORY_ORDER:
        entries = by_category.get(key)
        if not entries:
            continue
        entries.sort(key=lambda e: e[0])
        points = [e[1] for e in entries][-MAX_POINTS_PER_CATEGORY:]
        categories.append({"key": key, "label": CATEGORY_LABELS[key], "games": len(points), "points": points})

    default = None
    if categories:
        # the time control played most; the most recent one wins a tie
        default = max(categories, key=lambda c: (c["games"], c["points"][-1]["date"] or ""))["key"]
    return {"categories": categories, "default": default}


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine   # imported late so tests do not need it
    return default_engine


def get_rating_history(username: str, engine=None) -> dict:
    with _engine(engine).connect() as conn:
        rows = conn.execute(text("""
            SELECT game_id, white, black, result, pgn FROM games
            WHERE lower(username) = lower(:u)
            ORDER BY date DESC, game_id DESC
            LIMIT :n
        """), {"u": username, "n": MAX_GAMES_READ}).fetchall()
    return build_history([tuple(r) for r in rows], username)
