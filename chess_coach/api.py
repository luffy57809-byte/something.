import re
import threading
import time
import hashlib
import html as _html
import uuid as _uuid
import os as _os
from fastapi import FastAPI, HTTPException, Depends, Header, BackgroundTasks, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

from chess_coach.pipeline import run_pipeline, get_game_report
from chess_coach.database import init_db, get_user_games
from chess_coach.stats import get_user_stats, get_user_progress
from chess_coach.auth import (
    init_users_table, create_user, authenticate_user,
    create_access_token, decode_token, get_user_by_username,
    create_purpose_token, decode_purpose_token, password_fingerprint, touch_last_seen,
    get_user_by_email, mark_email_verified, set_password,
    get_board_settings, set_board_settings
)
from chess_coach.email_service import send_email, email_enabled
from chess_coach.throttle import LoginThrottle
from chess_coach.board_settings import normalize_settings
from chess_coach.security import cors_settings
from chess_coach.analysis.engine import find_stockfish
from chess_coach.openings import (
    DEFAULT_BAND, ExplorerError, RateWindow, fetch_explorer, valid_fen,
)
from chess_coach.daily import (
    DailyError, get_status as get_daily_status, init_daily_tables,
    record_activity as record_daily_activity, set_goal as set_daily_goal,
)
from chess_coach.monitoring import init_monitoring
from chess_coach.sharing import (
    ShareError, create_share, game_for_token, get_share, init_share_table, revoke_share,
)
from chess_coach.weekly import get_weekly
from chess_coach.tablebase import TablebaseError, fetch_tablebase
from chess_coach.endgames import (
    EndgameError, get_progress as get_endgame_progress, init_endgame_table,
    record_result as record_endgame_result,
)
from chess_coach.ratings import get_rating_history
from chess_coach.position_eval import PositionEvalError, evaluate_position
from chess_coach.opening_report import get_opening_report
from chess_coach.spaced import (
    ReviewError, get_due as get_due_reviews, init_reviews_table,
    record_review as record_opening_review,
)
from chess_coach.puzzles import (
    init_puzzles_table, get_training_puzzles,
    record_attempt, get_puzzle_stats
)

init_monitoring()   # does nothing unless SENTRY_DSN is set
app = FastAPI(title="Chess Coach API")

_cors_origins, _cors_regex = cors_settings(_os.environ)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=_cors_regex,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()
    init_users_table()
    init_puzzles_table()
    init_reviews_table()
    init_daily_tables()
    init_share_table()
    init_endgame_table()


class RegisterRequest(BaseModel):
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class AnalyzeRequest(BaseModel):
    chess_username: str
    max_games: int = 5
    depth: int = 10
    source: str = "chesscom"


class AttemptRequest(BaseModel):
    puzzle_id: str
    puzzle_source: str
    solved: bool


def get_current_user(authorization: Optional[str] = Header(None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.split(" ")[1]
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = get_user_by_username(payload.get("sub"))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


@app.get("/")
def root():
    return {"message": "Chess Coach API is running"}


# --- Protect the heavy endpoints (Stockfish is slow and the server is small) ---
HEAVY_SLOTS = int(_os.environ.get("HEAVY_SLOTS", "2"))
_HEAVY_SLOT = threading.Semaphore(HEAVY_SLOTS)   # analyses allowed at the same time
_LAST_HEAVY = {}
HEAVY_COOLDOWN_SECONDS = 20


def heavy_job_guard(current_user: dict = Depends(get_current_user)):
    if email_enabled() and not current_user.get("email_verified", True):
        raise HTTPException(status_code=403,
                            detail="Please verify your email first. Check your inbox for the link.")
    now = time.time()
    uid = current_user["id"]
    wait = HEAVY_COOLDOWN_SECONDS - (now - _LAST_HEAVY.get(uid, 0))
    if wait > 0:
        raise HTTPException(status_code=429,
                            detail=f"Please wait {int(wait) + 1} seconds before starting another analysis.")
    if not _HEAVY_SLOT.acquire(blocking=False):
        raise HTTPException(status_code=429,
                            detail="The server is busy with another analysis. Please try again in a minute.")
    _LAST_HEAVY[uid] = now
    try:
        yield
    finally:
        _HEAVY_SLOT.release()


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    """For the uptime monitor: also touches the database so it stays awake."""
    from sqlalchemy import text as _t
    from chess_coach.database import get_connection
    conn = get_connection()
    try:
        conn.execute(_t("SELECT 1"))
    finally:
        conn.close()
    return {"status": "ok"}


@app.post("/auth/register")
def register(req: RegisterRequest, background: BackgroundTasks):
    if len(req.password) < 8 or len(req.password.encode()) > 72:
        raise HTTPException(status_code=400,
                            detail="Password must be between 8 and 72 characters")
    try:
        email = req.email.strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", email):
            raise HTTPException(status_code=400, detail="Enter a valid email address")
        user = create_user(req.username, email, req.password)
        background.add_task(send_verification_email, user)
        token = create_access_token({"sub": user["username"]})
        user["email_verified"] = _verified(user)
        return {"access_token": token, "token_type": "bearer", "user": user}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


_login_throttle = LoginThrottle()


@app.post("/auth/login")
def login(req: LoginRequest, request: Request):
    ip = request.client.host if request.client else "unknown"
    wait = _login_throttle.wait_seconds(req.username, ip)
    if wait:
        minutes = max(1, (wait + 59) // 60)
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed login attempts. Please try again in {minutes} minute(s).")
    user = authenticate_user(req.username, req.password)
    if not user:
        _login_throttle.record_failure(req.username, ip)
        raise HTTPException(status_code=401, detail="Invalid username or password")
    _login_throttle.record_success(req.username)
    _record_visit(user)
    token = create_access_token({"sub": user["username"]})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
            "is_premium": bool(user["is_premium"]),
            "email_verified": _verified(user)
        }
    }


# --- Email verification and password reset ---

FRONTEND_URL = _os.environ.get("FRONTEND_URL", "http://localhost:3000").rstrip("/")
_LAST_MAIL = {}


class TokenRequest(BaseModel):
    token: str


class EmailRequest(BaseModel):
    email: str


class ResetRequest(BaseModel):
    token: str
    password: str


def _mail_throttled(key: str, seconds: int = 60) -> bool:
    now = time.time()
    if now - _LAST_MAIL.get(key, 0) < seconds:
        return True
    _LAST_MAIL[key] = now
    return False


def _verified(user: dict) -> bool:
    return bool(user.get("email_verified", True)) or not email_enabled()


def send_verification_email(user: dict):
    if not email_enabled():
        return
    token = create_purpose_token(user["username"], "verify", 60 * 24)
    link = f"{FRONTEND_URL}/verify?token={token}"
    name = _html.escape(user["username"])
    send_email(
        user["email"], "Verify your Chesslytic email",
        f"<p>Hi {name},</p><p>Confirm your email address to start analyzing games:</p>"
        f'<p><a href="{link}">Verify my email</a></p>'
        "<p>The link works for 24 hours. If you did not create an account, ignore this email.</p>",
    )


def send_reset_email(user: dict):
    if not email_enabled():
        return
    token = create_purpose_token(user["username"], "reset", 60,
                                 {"pwv": password_fingerprint(user["hashed_password"])})
    link = f"{FRONTEND_URL}/reset-password?token={token}"
    name = _html.escape(user["username"])
    send_email(
        user["email"], "Reset your Chesslytic password",
        f"<p>Hi {name},</p><p>Use this link to choose a new password:</p>"
        f'<p><a href="{link}">Reset my password</a></p>'
        "<p>The link works for one hour and only once. If you did not ask for this, ignore this email.</p>",
    )


@app.post("/auth/verify-email")
def verify_email(req: TokenRequest):
    payload = decode_purpose_token(req.token, "verify")
    if not payload:
        raise HTTPException(status_code=400, detail="This verification link is invalid or has expired.")
    mark_email_verified(payload["sub"])
    return {"verified": True}


@app.post("/auth/resend-verification")
def resend_verification(background: BackgroundTasks,
                        current_user: dict = Depends(get_current_user)):
    if _verified(current_user):
        return {"sent": False}
    if _mail_throttled(f"verify:{current_user['id']}"):
        raise HTTPException(status_code=429, detail="Please wait a minute before requesting another email.")
    background.add_task(send_verification_email, current_user)
    return {"sent": True}


@app.post("/auth/forgot-password")
def forgot_password(req: EmailRequest, background: BackgroundTasks):
    email = req.email.strip().lower()
    user = get_user_by_email(email)
    if user and not _mail_throttled(f"reset:{email}"):
        background.add_task(send_reset_email, user)
    return {"sent": True}  # same answer whether or not the account exists


@app.post("/auth/reset-password")
def reset_password(req: ResetRequest):
    payload = decode_purpose_token(req.token, "reset")
    user = get_user_by_username(payload["sub"]) if payload else None
    if not user or payload.get("pwv") != password_fingerprint(user["hashed_password"]):
        raise HTTPException(status_code=400, detail="This reset link is invalid, expired, or already used.")
    if len(req.password) < 8 or len(req.password.encode()) > 72:
        raise HTTPException(status_code=400, detail="Password must be between 8 and 72 characters")
    set_password(user["username"], req.password)
    mark_email_verified(user["username"])  # they proved they control this address
    return {"reset": True}


class SettingsRequest(BaseModel):
    settings: dict


@app.get("/user/settings")
def read_settings(current_user: dict = Depends(get_current_user)):
    raw = get_board_settings(current_user["username"])
    return {"settings": normalize_settings(raw), "saved": bool(raw)}


@app.put("/user/settings")
def write_settings(req: SettingsRequest, current_user: dict = Depends(get_current_user)):
    clean = normalize_settings(req.settings)
    set_board_settings(current_user["username"], clean)
    return {"settings": clean, "saved": True}


_LAST_VISIT = {}


def _record_visit(user: dict):
    # note when someone was last on the site; at most one database write per 30 minutes each
    now = time.time()
    if now - _LAST_VISIT.get(user["id"], 0) < 1800:
        return
    _LAST_VISIT[user["id"]] = now
    try:
        touch_last_seen(user["id"])
    except Exception as e:
        print(f"last_seen update failed: {e}")


@app.get("/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    _record_visit(current_user)
    return {
        "id": current_user["id"],
        "username": current_user["username"],
        "email": current_user["email"],
        "is_premium": bool(current_user["is_premium"]),
        "email_verified": _verified(current_user)
    }


@app.post("/analyze", dependencies=[Depends(heavy_job_guard)])
def analyze(req: AnalyzeRequest, current_user: dict = Depends(get_current_user)):
    if req.source not in ("chesscom", "lichess"):
        raise HTTPException(status_code=400,
                            detail="source must be 'chesscom' or 'lichess'")
    max_games = req.max_games
    if max_games < 1:
        max_games = 1
    if max_games > 20:
        max_games = 20
    try:
        result = run_pipeline(
            username=req.chess_username,
            max_games=max_games,
            depth=req.depth,
            source=req.source,
        )
        return {
            "username": result["username"],
            "source": result["source"],
            "games_analyzed": result["games_analyzed"],
            "puzzles_generated": result.get("puzzles_generated", 0),
            "stats": result["stats"],
            "game_ids": [r.game_id for r in result["records"]],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/user/{username}/stats")
def user_stats(username: str, current_user: dict = Depends(get_current_user)):
    stats = get_user_stats(username.lower())
    if not stats:
        raise HTTPException(status_code=404,
                            detail="No analyzed games found for this user")
    return {"username": username, "stats": stats}


@app.get("/user/{username}/games")
def user_games(username: str, current_user: dict = Depends(get_current_user)):
    games = get_user_games(username.lower())
    if not games:
        raise HTTPException(status_code=404,
                            detail="No games found for this user")
    return {"username": username, "games": games}


@app.get("/game/{game_id:path}")
def game_report(game_id: str, current_user: dict = Depends(get_current_user)):
    report = get_game_report(game_id)
    if not report:
        raise HTTPException(status_code=404,
                            detail="Game not found or not yet analyzed")
    return report


class ShareRequest(BaseModel):
    game_id: str


@app.get("/share")
def share_status(game_id: str, current_user: dict = Depends(get_current_user)):
    """The link this player already made for a game (token is null if there is none)."""
    return {"token": get_share(current_user["id"], game_id)}


@app.post("/share")
def share_game(req: ShareRequest, current_user: dict = Depends(get_current_user)):
    if not get_game_report(req.game_id):
        raise HTTPException(status_code=404, detail="Game not found or not yet analyzed")
    try:
        token = create_share(current_user["id"], req.game_id)
    except ShareError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return {"token": token}


@app.delete("/share/{token}")
def stop_sharing(token: str, current_user: dict = Depends(get_current_user)):
    if not revoke_share(current_user["id"], token):
        raise HTTPException(status_code=404, detail="That link was not found.")
    return {"stopped": True}


@app.get("/shared/{token}")
def shared_game(token: str, response: Response):
    """Open a shared game. No sign-in needed; this is what a friend sees."""
    game_id = game_for_token(token)
    report = get_game_report(game_id) if game_id else None
    if not report:
        raise HTTPException(status_code=404, detail="This shared game is no longer available.")
    response.headers["Cache-Control"] = "no-store"   # so switching a link off takes effect at once
    return report


@app.get("/puzzles/training")
def training_puzzles(chess_username: str,
                     current_user: dict = Depends(get_current_user)):
    puzzles = get_training_puzzles(
        chess_username=chess_username.lower(),
        app_username=current_user["username"],
        limit=5
    )
    return puzzles


@app.post("/puzzles/attempt")
def submit_attempt(req: AttemptRequest,
                   current_user: dict = Depends(get_current_user)):
    record_attempt(
        username=current_user["username"],
        puzzle_id=req.puzzle_id,
        puzzle_source=req.puzzle_source,
        solved=req.solved
    )
    _count_daily(current_user["id"], "puzzles")
    return {"recorded": True}


_puzzle_eval_limit = RateWindow(limit=120, window=60.0)


@app.get("/puzzles/eval")
def puzzles_eval(fen: str, current_user: dict = Depends(get_current_user)):
    """Engine evaluation of a position (White's view, ready for the eval bar)."""
    if not valid_fen(fen):
        raise HTTPException(status_code=400, detail="That is not a valid position.")
    if not _puzzle_eval_limit.allow(str(current_user["id"])):
        raise HTTPException(status_code=429, detail="Slow down a little and try again in a minute.")
    try:
        return evaluate_position(fen)
    except PositionEvalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@app.get("/puzzles/stats")
def puzzle_stats(current_user: dict = Depends(get_current_user)):
    stats = get_puzzle_stats(current_user["username"])
    return {"username": current_user["username"], "puzzle_stats": stats}




_explore_limit = RateWindow(limit=60, window=60.0)


@app.get("/openings/explore")
def openings_explore(fen: str, band: str = DEFAULT_BAND,
                     current_user: dict = Depends(get_current_user)):
    """Moves real players choose in a position, for the opening trainer."""
    if not valid_fen(fen):
        raise HTTPException(status_code=400, detail="That is not a valid position.")
    if not _explore_limit.allow(str(current_user["id"])):
        raise HTTPException(status_code=429, detail="Slow down a little and try again in a minute.")
    try:
        return fetch_explorer(fen, band, _os.environ.get("LICHESS_TOKEN"))
    except ExplorerError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


class ReviewRequest(BaseModel):
    fen: str
    correct: bool
    line: str = ""


_review_limit = RateWindow(limit=120, window=60.0)


@app.get("/openings/review/due")
def openings_review_due(limit: int = 10, current_user: dict = Depends(get_current_user)):
    """Positions due for review, plus counts. limit=0 returns only the counts."""
    return get_due_reviews(current_user["id"], limit)


@app.post("/openings/review")
def openings_review_record(req: ReviewRequest, current_user: dict = Depends(get_current_user)):
    """Save the result of the player's first try at a position."""
    if not _review_limit.allow(str(current_user["id"])):
        raise HTTPException(status_code=429, detail="Slow down a little and try again in a minute.")
    try:
        result = record_opening_review(current_user["id"], req.fen, req.correct, req.line)
    except ReviewError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    _count_daily(current_user["id"], "openings")
    return result


_endgame_limit = RateWindow(limit=150, window=60.0)


@app.get("/endgames/probe")
def endgames_probe(fen: str, current_user: dict = Depends(get_current_user)):
    """The exact result of a position (7 pieces or fewer) and of each legal move, for the endgame trainer."""
    if not valid_fen(fen):
        raise HTTPException(status_code=400, detail="That is not a valid position.")
    if not _endgame_limit.allow(str(current_user["id"])):
        raise HTTPException(status_code=429, detail="Slow down a little and try again in a minute.")
    try:
        return fetch_tablebase(fen)
    except TablebaseError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


_endgame_save_limit = RateWindow(limit=30, window=60.0)


class EndgameResult(BaseModel):
    lesson: str
    mistakes: int = 0


@app.get("/endgames/progress")
def endgames_progress(current_user: dict = Depends(get_current_user)):
    """Which endgame lessons this player has finished."""
    return get_endgame_progress(current_user["id"])


@app.post("/endgames/progress")
def endgames_record(req: EndgameResult, current_user: dict = Depends(get_current_user)):
    """Save a finished run of an endgame lesson."""
    if not _endgame_save_limit.allow(str(current_user["id"])):
        raise HTTPException(status_code=429, detail="Slow down a little and try again in a minute.")
    try:
        return record_endgame_result(current_user["id"], req.lesson, req.mistakes)
    except EndgameError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@app.get("/user/{username}/openings")
def user_openings(username: str, current_user: dict = Depends(get_current_user)):
    """The openings this player uses, with results and early mistakes."""
    report = get_opening_report(username.lower())
    return {"username": username, **report}


def _count_daily(user_id, kind):
    """Add to today's goal count. Counting must never get in the way of practising."""
    try:
        record_daily_activity(user_id, kind)
    except Exception:
        pass


class GoalRequest(BaseModel):
    goal: int
    tz: Optional[int] = None


@app.get("/daily")
def daily_status(tz: Optional[int] = None, current_user: dict = Depends(get_current_user)):
    """Today's progress, the streak and the last 7 days. tz is the browser's offset from UTC in minutes."""
    return get_daily_status(current_user["id"], tz)


@app.post("/daily/goal")
def daily_set_goal(req: GoalRequest, current_user: dict = Depends(get_current_user)):
    try:
        return set_daily_goal(current_user["id"], req.goal, req.tz)
    except DailyError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@app.get("/weekly")
def weekly_summary(tz: Optional[int] = None, current_user: dict = Depends(get_current_user)):
    """The last 7 days compared with the 7 before. tz is the browser's offset from UTC in minutes."""
    weak = []
    try:
        report = get_opening_report(current_user["username"])
        flagged = [r for r in report.get("openings", []) if r.get("weak")]
        flagged.sort(key=lambda r: (r["score"], -r["games"]))
        weak = [{"name": r["name"], "color": r["color"], "games": r["games"], "score": r["score"]}
                for r in flagged[:3]]
    except Exception as e:                          # the summary is still useful without this part
        print(f"weekly summary: weak openings unavailable: {e}")
    return get_weekly(current_user["id"], current_user["username"], tz_offset=tz, weak_openings=weak)


@app.get("/user/{username}/progress")
def user_progress(username: str, current_user: dict = Depends(get_current_user)):
    return get_user_progress(username.lower())


@app.get("/user/{username}/ratings")
def user_ratings(username: str, current_user: dict = Depends(get_current_user)):
    """Rating over time for each time control, read from the games already analyzed."""
    return get_rating_history(username.lower())


@app.delete("/user/{username}/cache")
def clear_cache(username: str, current_user: dict = Depends(get_current_user)):
    """Clear cached games for a chess username so they get re-analyzed."""
    username = username.lower()
    from chess_coach.database import get_connection
    conn = get_connection()
    from sqlalchemy import text as _sql_text
    conn.execute(_sql_text("DELETE FROM moves WHERE game_id IN (SELECT game_id FROM games WHERE username = :u)"), {"u": username})
    conn.execute(_sql_text("DELETE FROM games WHERE username = :u"), {"u": username})
    conn.commit()
    conn.execute(_sql_text("DELETE FROM game_puzzles WHERE chess_username = :u"), {"u": username})
    conn.commit()
    conn.close()
    return {"cleared": True, "username": username}


# --- Cheat Detection ---

class DetectRequest(BaseModel):
    chess_username: str
    max_games: int = 5
    source: str = "chesscom"


# --- Small in-memory caches for cheat detection (cleared on every restart) ---
_CACHE = {}


def _cache_get(key, ttl):
    item = _CACHE.get(key)
    if item and time.time() - item[0] < ttl:
        return item[1]
    return None


def _cache_put(key, value):
    if len(_CACHE) > 300:
        _CACHE.clear()
    _CACHE[key] = (time.time(), value)


def _cached_games(key, loader):
    games = _cache_get(key, 600)  # reuse a downloaded game list for 10 minutes
    if games is None:
        games = loader()
        if games:
            _cache_put(key, games)
    return games


# --- Cheat detection as a queued background job, so the page can show progress ---
import queue as _queue

_JOBS = {}
_JOB_QUEUE = _queue.Queue()
_WORKER = {"thread": None}
_WORKER_LOCK = threading.Lock()
MAX_WAITING_JOBS = 8
JOB_ABANDON_SECONDS = 90   # drop a job if its page stops checking in
MAX_JOB_SECONDS = 900


def _job_abandoned(job):
    return time.time() - job["last_poll"] > JOB_ABANDON_SECONDS


def _run_detect_job(job_id, username, source, max_games):
    job = _JOBS[job_id]
    try:
        import re as _re2
        from chess_detector.fetcher import get_chesscom_games, get_lichess_games
        from chess_detector.core.analyzer import analyze_pgn as detect_analyze_pgn
        from chess_detector.scorer import SuspicionScorer

        if source == "chesscom":
            pgns = _cached_games(("chesscom", username.lower()),
                                 lambda: get_chesscom_games(username, max_games=40))
        else:
            pgns = _cached_games(("lichess", username.lower()),
                                 lambda: get_lichess_games(username, max_games=40))
        if not pgns:
            raise ValueError("No games found for this user")

        def base_seconds(pgn):
            m = _re2.search(r'\[TimeControl "(\d+)', pgn)
            return int(m.group(1)) if m else 0

        pgns = [g for g in pgns if base_seconds(g) >= 180]
        if not pgns:
            raise ValueError("No blitz or longer games found (bullet games are too short to judge)")

        scorer = SuspicionScorer()
        depth = int(_os.environ.get("DETECT_DEPTH", "12"))
        job["total"] = min(max_games, len(pgns))
        last_error = None

        for pgn_text in pgns[:max_games * 2]:
            if len(job["reports"]) >= max_games:
                break
            if _job_abandoned(job):
                raise ValueError("Stopped because the page stopped checking in.")
            if time.time() - job["started"] > MAX_JOB_SECONDS:
                break
            try:
                cache_key = ("detect", hashlib.sha1(pgn_text.encode()).hexdigest(), username.lower())
                entry = _cache_get(cache_key, 24 * 3600)
                if entry is None:
                    analysis = detect_analyze_pgn(pgn_text, depth=depth)
                    if analysis is None:
                        continue
                    me = username.lower()
                    color = ("white" if analysis.white_username.lower() == me
                             else "black" if analysis.black_username.lower() == me else None)
                    if color is None:
                        continue
                    report = scorer.score(analysis, username, color, pgn_text=pgn_text)
                    if report.features and report.features[0].name == "Sample size":
                        continue  # too few analyzable moves to judge this game
                    entry = {
                        "game_id": report.game_id,
                        "color": report.color,
                        "overall_score": report.overall_score,
                        "verdict": report.verdict,
                        "features": [{"name": f.name, "score": f.score, "note": f.note,
                                      "weight": f.weight} for f in report.features],
                        "flagged_moves": report.flagged_moves,
                    }
                    _cache_put(cache_key, entry)
                job["reports"].append(entry)
            except Exception as e:
                print(f"Skipping game: {e}")
                last_error = str(e)
                continue

        if not job["reports"]:
            raise ValueError(f"Analysis failed: {last_error[:200]}" if last_error else
                             "Not enough analyzable moves to judge fairly (the games may be too short or decided early)")

        reports = job["reports"]
        avg = round(sum(r["overall_score"] for r in reports) / len(reports), 1)
        verdict = "clean" if avg < 30 else "suspicious" if avg < 60 else "likely cheating"
        if len(reports) < 3 and verdict == "likely cheating":
            verdict = "suspicious"  # too few games for the strongest verdict
        job.update(state="done", average_score=avg, overall_verdict=verdict,
                   games_analyzed=len(reports))
    except Exception as e:
        job.update(state="error", error=str(e)[:300])


def _worker_loop():
    while True:
        job_id = _JOB_QUEUE.get()
        job = _JOBS.get(job_id)
        if job is None or job["state"] != "queued":
            continue
        if _job_abandoned(job):
            job.update(state="error", error="Stopped because the page stopped checking in.")
            continue
        try:
            with _HEAVY_SLOT:
                job["state"] = "running"
                job["started"] = time.time()
                _run_detect_job(job_id, job["username"], job["source"], job["max_games"])
        except Exception as e:
            job.update(state="error", error=str(e)[:300])


def _ensure_worker():
    with _WORKER_LOCK:
        t = _WORKER["thread"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_worker_loop, daemon=True)
            t.start()
            _WORKER["thread"] = t


@app.post("/detect/start")
def detect_start(req: DetectRequest, current_user: dict = Depends(get_current_user)):
    if email_enabled() and not current_user.get("email_verified", True):
        raise HTTPException(status_code=403,
                            detail="Please verify your email first. Check your inbox for the link.")
    max_games = max(1, min(req.max_games, 10))
    now = time.time()
    for jid in [j for j, v in _JOBS.items() if now - v["created"] > 3600]:
        _JOBS.pop(jid, None)

    # Already have a job going? Reconnect to it instead of starting another
    for jid, v in _JOBS.items():
        if v["user"] == current_user["id"] and v["state"] in ("queued", "running"):
            v["last_poll"] = now
            return {"job_id": jid, "resumed": True}

    waiting = sum(1 for v in _JOBS.values() if v["state"] == "queued")
    if waiting >= MAX_WAITING_JOBS:
        raise HTTPException(status_code=429,
                            detail="Lots of people are using this right now. Please try again in a few minutes.")

    job_id = _uuid.uuid4().hex
    _JOBS[job_id] = {"user": current_user["id"], "created": now, "last_poll": now,
                     "state": "queued", "username": req.chess_username, "source": req.source,
                     "max_games": max_games, "total": max_games, "reports": []}
    _JOB_QUEUE.put(job_id)
    _ensure_worker()
    return {"job_id": job_id}


@app.get("/detect/status/{job_id}")
def detect_status(job_id: str, current_user: dict = Depends(get_current_user)):
    job = _JOBS.get(job_id)
    if not job or job["user"] != current_user["id"]:
        raise HTTPException(status_code=404,
                            detail="This analysis is no longer available. Please run it again.")
    job["last_poll"] = time.time()
    position = 0
    if job["state"] == "queued":
        position = sum(1 for v in _JOBS.values()
                       if v["state"] in ("queued", "running") and v["created"] < job["created"])
    return {
        "state": job["state"], "username": job["username"], "total": job["total"],
        "reports": list(job["reports"]), "error": job.get("error"),
        "position": position,
        "average_score": job.get("average_score"),
        "overall_verdict": job.get("overall_verdict"),
        "games_analyzed": job.get("games_analyzed"),
    }


@app.post("/detect", dependencies=[Depends(heavy_job_guard)])
def detect_cheating(req: DetectRequest, current_user: dict = Depends(get_current_user)):
    """Run cheat detection on a player's recent games."""
    req.max_games = max(1, min(req.max_games, 10))
    try:
        import sys
        sys.path.insert(0, '/opt/render/project/src')

        from chess_detector.fetcher import get_chesscom_games
        from chess_detector.core.analyzer import analyze_pgn as detect_analyze_pgn
        from chess_detector.scorer import SuspicionScorer

        scorer = SuspicionScorer()
        reports = []

        if req.source == "chesscom":
            pgns = _cached_games(("chesscom", req.chess_username.lower()),
                                 lambda: get_chesscom_games(req.chess_username, max_games=40))
        else:
            from chess_detector.fetcher import get_lichess_games
            pgns = _cached_games(("lichess", req.chess_username.lower()),
                                 lambda: get_lichess_games(req.chess_username, max_games=40))

        if not pgns:
            raise HTTPException(status_code=404, detail="No games found for this user")

        # bullet games are too short and premove-heavy to judge fairly
        import re as _re

        def _base_seconds(pgn):
            m = _re.search(r'\[TimeControl "(\d+)', pgn)
            return int(m.group(1)) if m else 0

        pgns = [g for g in pgns if _base_seconds(g) >= 180]
        if not pgns:
            raise HTTPException(status_code=404,
                                detail="No blitz or longer games found (bullet games are too short to judge)")

        last_error = None
        for pgn_text in pgns[:req.max_games * 2]:
            if len(reports) >= req.max_games:
                break
            try:
                cache_key = ("detect", hashlib.sha1(pgn_text.encode()).hexdigest(),
                             req.chess_username.lower())
                hit = _cache_get(cache_key, 24 * 3600)
                if hit is not None:
                    reports.append(hit)
                    continue
                analysis = detect_analyze_pgn(pgn_text, depth=int(_os.environ.get("DETECT_DEPTH", "12")))
                if analysis is None:
                    continue
                color = ('white' if analysis.white_username.lower() == req.chess_username.lower()
                         else 'black' if analysis.black_username.lower() == req.chess_username.lower()
                         else None)
                if color is None:
                    continue  # username not found in this game
                report = scorer.score(
                    analysis,
                    req.chess_username,
                    color,
                    pgn_text=pgn_text
                )
                if report.features and report.features[0].name == "Sample size":
                    continue  # too few analyzable moves to judge this game
                entry = {
                    "game_id": report.game_id,
                    "color": report.color,
                    "overall_score": report.overall_score,
                    "verdict": report.verdict,
                    "features": [
                        {
                            "name": f.name,
                            "score": f.score,
                            "note": f.note,
                            "weight": f.weight,
                        }
                        for f in report.features
                    ],
                    "flagged_moves": report.flagged_moves,
                }
                _cache_put(cache_key, entry)
                reports.append(entry)
            except Exception as e:
                print(f"Skipping game: {e}")
                last_error = str(e)
                continue

        if not reports:
            raise HTTPException(status_code=400, detail=(f"Analysis failed: {last_error[:200]}" if last_error else "Not enough analyzable moves to judge fairly (the games may be too short or decided early)"))

        avg_score = round(sum(r["overall_score"] for r in reports) / len(reports), 1)
        if avg_score < 30:
            overall_verdict = "clean"
        elif avg_score < 60:
            overall_verdict = "suspicious"
        else:
            overall_verdict = "likely cheating"

        if len(reports) < 3 and overall_verdict == "likely cheating":
            overall_verdict = "suspicious"  # too few games for the strongest verdict

        return {
            "username": req.chess_username,
            "games_analyzed": len(reports),
            "average_score": avg_score,
            "overall_verdict": overall_verdict,
            "reports": reports,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
