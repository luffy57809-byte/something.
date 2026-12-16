"""Engine evaluation of one position, for the eval bar on the puzzle page.

The number is always from White's point of view and already fits the bar: pawns x 100, held
inside +-899, and a forced mate is shown as 1000 minus 10 per move (so M3 is 970, 1000 means the
game is over). Answers are kept in memory, and only one Stockfish runs at a time so a small
server is never swamped.
"""
import threading
from typing import Callable, Optional, Tuple

from chess_coach.openings import TTLCache

BAR_LIMIT = 1000
MATE_STEP = 10
MAX_NON_MATE = 899
MAX_MATE_MOVES = 10
DEPTH = 10
TIME_LIMIT_SECONDS = 1.5
WAIT_FOR_ENGINE_SECONDS = 6.0
CACHE_TTL_SECONDS = 6 * 3600
CACHE_MAX_ENTRIES = 3000

_cache = TTLCache(ttl=CACHE_TTL_SECONDS, max_entries=CACHE_MAX_ENTRIES)
_engine_slot = threading.Semaphore(1)


class PositionEvalError(Exception):
    """Something the user can be told about."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def to_bar(cp_white: Optional[int] = None, mate_white: Optional[int] = None) -> int:
    """Turn an engine score (White's view) into the number the bar draws.

    mate_white is the number of moves to mate: positive when White mates, negative when Black does.
    """
    if mate_white is not None:
        moves = min(max(abs(mate_white), 1), MAX_MATE_MOVES)
        value = BAR_LIMIT - MATE_STEP * moves
        return value if mate_white > 0 else -value
    if cp_white is None:
        return 0
    return max(-MAX_NON_MATE, min(MAX_NON_MATE, int(cp_white)))


def cache_key(fen: str) -> str:
    # the move counters do not change the position
    return " ".join(fen.split(" ")[:4])


def stockfish_eval(fen: str) -> Tuple[int, Optional[str]]:
    """Run Stockfish on the position. Returns (bar value, best move in SAN)."""
    import chess
    import chess.engine
    from chess_coach.analysis.engine import find_stockfish

    try:
        board = chess.Board(fen)
    except ValueError:
        raise PositionEvalError(400, "That is not a valid position.")
    if not board.is_valid():
        raise PositionEvalError(400, "That is not a valid position.")
    if board.is_checkmate():
        # the side to move has been mated
        return (-BAR_LIMIT if board.turn == chess.WHITE else BAR_LIMIT), None
    if board.is_stalemate() or board.is_insufficient_material():
        return 0, None

    try:
        path = find_stockfish()
        eng = chess.engine.SimpleEngine.popen_uci(path)
    except (OSError, FileNotFoundError, chess.engine.EngineError):
        raise PositionEvalError(503, "The evaluation engine is not available right now.")
    try:
        eng.configure({"Threads": 1, "Hash": 32})
        info = eng.analyse(board, chess.engine.Limit(depth=DEPTH, time=TIME_LIMIT_SECONDS))
    except (chess.engine.EngineError, chess.engine.EngineTerminatedError):
        raise PositionEvalError(503, "The evaluation engine is not available right now.")
    finally:
        try:
            eng.quit()
        except Exception:
            pass

    score = info["score"].white()
    mate = score.mate()
    value = to_bar(mate_white=mate) if mate is not None else to_bar(cp_white=score.score())
    pv = info.get("pv") or []
    best = board.san(pv[0]) if pv else None
    return value, best


def evaluate_position(fen: str, evaluator: Optional[Callable] = None) -> dict:
    """The bar value and best move for a position. `evaluator` is only swapped in by tests."""
    run = evaluator or stockfish_eval
    key = cache_key(fen)
    hit = _cache.get(key)
    if hit is not None:
        return dict(hit)

    if not _engine_slot.acquire(timeout=WAIT_FOR_ENGINE_SECONDS):
        raise PositionEvalError(503, "The evaluation engine is busy. Try again in a moment.")
    try:
        # someone else may have just done this same position while we waited
        hit = _cache.get(key)
        if hit is not None:
            return dict(hit)
        value, best = run(fen)
    finally:
        _engine_slot.release()

    result = {"eval": int(value), "best": best}
    _cache.set(key, result)
    return dict(result)
