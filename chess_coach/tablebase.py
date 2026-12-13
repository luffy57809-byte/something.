"""Endgame answers from the Lichess tablebase.

The endgame trainer asks our API about a position with 7 pieces or fewer. The tablebase knows
the exact result of every such position (win, draw or loss with best play) and of every legal
move. This module asks Lichess, trims the answer down to what the page needs, and keeps recent
answers in memory. No account or token is needed for this Lichess service.
"""
import threading
from typing import Callable, Dict, Optional

import requests

from chess_coach.openings import TTLCache, valid_fen

TABLEBASE_URL = "https://tablebase.lichess.ovh/standard"
MAX_PIECES = 7
REQUEST_TIMEOUT_SECONDS = 8
CACHE_TTL_SECONDS = 24 * 3600          # tablebase answers never change
CACHE_MAX_ENTRIES = 6000

KNOWN_CATEGORIES = {
    "win", "unknown", "maybe-win", "cursed-win", "draw",
    "blessed-loss", "maybe-loss", "loss",
}


class TablebaseError(Exception):
    """Something went wrong getting endgame data. Safe to show to the user."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def count_pieces(fen: str) -> int:
    board = fen.split(" ")[0]
    return sum(1 for ch in board if ch.isalpha())


def probe_fen(fen: str) -> str:
    """The position without its move counters. Whatever move order reached it, the answer is the
    same, so the cache can share one entry."""
    return " ".join(fen.split(" ")[:4]) + " 0 1"


def _category(value) -> str:
    return value if value in KNOWN_CATEGORIES else "unknown"


def normalize_tablebase(payload: dict) -> dict:
    """Trim a Lichess tablebase answer to what the trainer page needs.

    `category` is from the point of view of the side to move. For each move, `category` is the
    result for the side that moves NEXT (the opponent): a move that leads to "loss" is a winning move.
    """
    payload = payload or {}
    moves = []
    for m in payload.get("moves") or []:
        if not m.get("uci"):
            continue
        moves.append({
            "uci": m["uci"],
            "san": m.get("san") or m["uci"],
            "category": _category(m.get("category")),
            "dtz": m.get("dtz"),
            "dtm": m.get("dtm"),
        })
    return {
        "category": _category(payload.get("category")),
        "dtz": payload.get("dtz"),
        "dtm": payload.get("dtm"),
        "checkmate": bool(payload.get("checkmate")),
        "stalemate": bool(payload.get("stalemate")),
        "insufficient_material": bool(payload.get("insufficient_material")),
        "moves": moves,
    }


_cache = TTLCache(ttl=CACHE_TTL_SECONDS, max_entries=CACHE_MAX_ENTRIES)
# Be gentle with Lichess: never more than two requests in flight
_upstream_slots = threading.Semaphore(2)


def fetch_tablebase(fen: str, http_get: Callable = requests.get,
                    cache: Optional[TTLCache] = None) -> Dict:
    """Return the normalized tablebase answer for a position (cached)."""
    cache = _cache if cache is None else cache
    if not valid_fen(fen):
        raise TablebaseError(400, "That is not a valid position.")
    if count_pieces(fen) > MAX_PIECES:
        raise TablebaseError(400, "Endgame practice works with 7 pieces or fewer.")

    key = probe_fen(fen)
    hit = cache.get(key)
    if hit is not None:
        return hit

    with _upstream_slots:
        try:
            resp = http_get(TABLEBASE_URL, params={"fen": key},
                            headers={"Accept": "application/json"},
                            timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.Timeout:
            raise TablebaseError(504, "Lichess took too long to answer. Please try again.")
        except requests.RequestException:
            raise TablebaseError(502, "Could not reach Lichess. Please try again.")

    if resp.status_code == 429:
        raise TablebaseError(429, "Lichess is limiting requests right now. Wait a minute and try again.")
    if resp.status_code in (400, 404):
        raise TablebaseError(400, "That position is not in the endgame tablebase.")
    if resp.status_code != 200:
        raise TablebaseError(502, "Lichess returned an error. Please try again.")

    try:
        data = normalize_tablebase(resp.json())
    except ValueError:
        raise TablebaseError(502, "Lichess sent an answer we could not read.")

    cache.set(key, data)
    return data
