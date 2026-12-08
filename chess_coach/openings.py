"""Opening statistics from the Lichess opening explorer.

The trainer page asks our API for the moves real players choose in a position.
This module asks Lichess, trims the answer down to what the page needs, and keeps
recent answers in memory so the same position is not requested twice.

Lichess asks for a free API token on the explorer. Put it in the LICHESS_TOKEN
environment variable (create one at https://lichess.org/account/oauth/token).
"""
import re
import threading
import time
from collections import OrderedDict, deque
from typing import Callable, Dict, Optional

import requests

EXPLORER_URL = "https://explorer.lichess.ovh/lichess"
SPEEDS = "blitz,rapid,classical"

# Friendly name -> Lichess rating buckets
RATING_BANDS = {
    "beginner": "1000,1200,1400",
    "club": "1600,1800",
    "strong": "2000,2200",
    "expert": "2500",
}
DEFAULT_BAND = "club"

MAX_MOVES = 12             # moves returned per position
CACHE_TTL_SECONDS = 6 * 3600
CACHE_MAX_ENTRIES = 4000
REQUEST_TIMEOUT_SECONDS = 8

# board / side to move / castling / en passant square / optional move counters
_FEN_RE = re.compile(
    r"^[pnbrqkPNBRQK1-8/]{15,90} [wb] (?:-|[KQkq]{1,4}) (?:-|[a-h][36])(?: \d{1,3} \d{1,4})?$"
)


class ExplorerError(Exception):
    """Something went wrong getting opening data. Safe to show to the user."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def valid_fen(fen: str) -> bool:
    """Cheap shape check, so we never forward junk to Lichess."""
    return isinstance(fen, str) and len(fen) <= 100 and bool(_FEN_RE.match(fen))


def cache_key(fen: str, band: str) -> str:
    # The move counters do not change the position, so drop them. Different move
    # orders that reach the same position then share one cache entry.
    return " ".join(fen.split(" ")[:4]) + "|" + band


def normalize_explorer(payload: dict, max_moves: int = MAX_MOVES) -> dict:
    """Trim a Lichess explorer answer to what the trainer page needs."""
    payload = payload or {}
    total = sum(int(payload.get(k) or 0) for k in ("white", "draws", "black"))

    rows = []
    for m in payload.get("moves") or []:
        w, d, b = (int(m.get(k) or 0) for k in ("white", "draws", "black"))
        games = w + d + b
        if games > 0 and m.get("san"):
            rows.append((m, w, d, b, games))

    # Share = how many of the games that continued chose this move
    continued = sum(r[4] for r in rows)
    moves = []
    for m, w, d, b, games in rows[:max_moves]:
        moves.append({
            "san": m["san"],
            "uci": m.get("uci"),
            "games": games,
            "share": round(100.0 * games / continued, 1) if continued else 0.0,
            "white": round(100.0 * w / games, 1),
            "draws": round(100.0 * d / games, 1),
            "black": round(100.0 * b / games, 1),
            "avg_rating": m.get("averageRating"),
        })

    opening = payload.get("opening")
    if isinstance(opening, dict) and opening.get("name"):
        opening = {"eco": opening.get("eco"), "name": opening["name"]}
    else:
        opening = None

    return {"total": total, "opening": opening, "moves": moves}


class TTLCache:
    """A small in-memory cache that forgets old and surplus entries."""

    def __init__(self, ttl: float = CACHE_TTL_SECONDS, max_entries: int = CACHE_MAX_ENTRIES):
        self.ttl = ttl
        self.max_entries = max_entries
        self._data: "OrderedDict[str, tuple]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str, now: Optional[float] = None):
        now = time.time() if now is None else now
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            stored_at, value = item
            if now - stored_at > self.ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: str, value, now: Optional[float] = None):
        now = time.time() if now is None else now
        with self._lock:
            self._data[key] = (now, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def __len__(self):
        return len(self._data)


class RateWindow:
    """Allow at most `limit` requests per `window` seconds for each key."""

    def __init__(self, limit: int = 60, window: float = 60.0, max_keys: int = 5000):
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self._hits: "OrderedDict[str, deque]" = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            self._hits.move_to_end(key)
            while len(self._hits) > self.max_keys:
                self._hits.popitem(last=False)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


_cache = TTLCache()
# Lichess prefers a gentle request rate; never have more than two requests in flight
_upstream_slots = threading.Semaphore(2)


def fetch_explorer(
    fen: str,
    band: str,
    token: Optional[str],
    http_get: Callable = requests.get,
    cache: Optional[TTLCache] = None,
) -> Dict:
    """Return the normalized explorer answer for a position (cached)."""
    cache = _cache if cache is None else cache
    if band not in RATING_BANDS:
        raise ExplorerError(400, "Unknown rating band.")
    if not token:
        raise ExplorerError(
            503, "Opening data is not set up yet. The site owner needs to add a LICHESS_TOKEN.")

    key = cache_key(fen, band)
    hit = cache.get(key)
    if hit is not None:
        return hit

    params = {
        "variant": "standard",
        "fen": fen,
        "speeds": SPEEDS,
        "ratings": RATING_BANDS[band],
        "moves": MAX_MOVES,
        "topGames": 0,
        "recentGames": 0,
    }
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}

    with _upstream_slots:
        try:
            resp = http_get(EXPLORER_URL, params=params, headers=headers,
                            timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.Timeout:
            raise ExplorerError(504, "Lichess took too long to answer. Please try again.")
        except requests.RequestException:
            raise ExplorerError(502, "Could not reach Lichess. Please try again.")

    if resp.status_code == 429:
        raise ExplorerError(429, "Lichess is limiting requests right now. Wait a minute and try again.")
    if resp.status_code in (401, 403):
        raise ExplorerError(502, "Lichess did not accept the site's token. The site owner needs to check LICHESS_TOKEN.")
    if resp.status_code != 200:
        raise ExplorerError(502, "Lichess returned an error. Please try again.")

    try:
        data = normalize_explorer(resp.json())
    except ValueError:
        raise ExplorerError(502, "Lichess sent an answer we could not read.")

    cache.set(key, data)
    return data
