"""Which openings you play, how they go, and where you slip.

Built from games the site has already analyzed: the first moves of each game decide the
opening, the result gives your score, and the move ratings show early mistakes.
"""
import statistics
from typing import Optional

from sqlalchemy import text

MAX_FULL_MOVES = 10          # only the first 10 moves of each game are looked at
WEAK_MIN_GAMES = 3
WEAK_SCORE = 40              # below this score (%) with enough games, an opening is flagged
SLIP_RATINGS = ("mistake", "blunder")
MAX_ROWS = 60

# Opening names by their first moves. The longest line that matches the start of a game wins.
_LINES = """
Ruy Lopez | e4 e5 Nf3 Nc6 Bb5
Italian Game | e4 e5 Nf3 Nc6 Bc4
Scotch Game | e4 e5 Nf3 Nc6 d4
Four Knights Game | e4 e5 Nf3 Nc6 Nc3 Nf6
Petrov's Defence | e4 e5 Nf3 Nf6
Philidor Defence | e4 e5 Nf3 d6
King's Gambit | e4 e5 f4
Vienna Game | e4 e5 Nc3
Bishop's Opening | e4 e5 Bc4
Open Game (1.e4 e5) | e4 e5
Sicilian: Najdorf | e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6
Sicilian: Dragon | e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6
Sicilian: Open (...d6) | e4 c5 Nf3 d6
Sicilian: Open (...Nc6) | e4 c5 Nf3 Nc6
Sicilian: Open (...e6) | e4 c5 Nf3 e6
Sicilian: Closed | e4 c5 Nc3
Sicilian: Alapin | e4 c5 c3
Sicilian Defence | e4 c5
French: Advance | e4 e6 d4 d5 e5
French: Exchange | e4 e6 d4 d5 exd5
French Defence | e4 e6
Caro-Kann: Advance | e4 c6 d4 d5 e5
Caro-Kann Defence | e4 c6
Scandinavian Defence | e4 d5
Pirc Defence | e4 d6 d4 Nf6 Nc3 g6
Alekhine's Defence | e4 Nf6
Modern Defence | e4 g6
Nimzowitsch Defence | e4 Nc6
Queen's Gambit Declined | d4 d5 c4 e6
Queen's Gambit Accepted | d4 d5 c4 dxc4
Slav Defence | d4 d5 c4 c6
Queen's Gambit | d4 d5 c4
London System | d4 d5 Bf4
London System | d4 Nf6 Bf4
London System | d4 d5 Nf3 Nf6 Bf4
Colle System | d4 d5 Nf3 Nf6 e3
Queen's Pawn Game (1...d5) | d4 d5
King's Indian Defence | d4 Nf6 c4 g6 Nc3 Bg7
Grunfeld Defence | d4 Nf6 c4 g6 Nc3 d5
Nimzo-Indian Defence | d4 Nf6 c4 e6 Nc3 Bb4
Queen's Indian Defence | d4 Nf6 c4 e6 Nf3 b6
Catalan Opening | d4 Nf6 c4 e6 g3
Indian Defence (1.d4 Nf6) | d4 Nf6
Trompowsky Attack | d4 Nf6 Bg5
Dutch Defence | d4 f5
English: Reversed Sicilian | c4 e5
English Opening | c4
Reti Opening | Nf3 d5 c4
Reti / Zukertort (1.Nf3) | Nf3
Bird's Opening | f4
"""


def _clean(san: str) -> str:
    return san.replace("+", "").replace("#", "").replace("!", "").replace("?", "")


def _parse_lines():
    out = []
    for raw in _LINES.strip().splitlines():
        name, moves = raw.split("|")
        out.append((name.strip(), tuple(moves.split())))
    out.sort(key=lambda item: len(item[1]), reverse=True)     # longest first
    return out


LINES = _parse_lines()


def name_opening(sans: list, color: str):
    """(name, moves of the matching line) for a game's first moves. Games that match no
    known line are grouped by their first move."""
    plain = tuple(_clean(s) for s in sans)
    for name, moves in LINES:
        if plain[:len(moves)] == moves:
            return name, list(moves)
    first = plain[0]
    label = ("1." + first + " (other lines)") if color == "white" else ("Against 1." + first + " (other lines)")
    return label, [first]


def training_moves(moves: list, color: str) -> list:
    """Trim a line so it ends right before the player's own turn, which is what the trainer needs
    (White: an even number of moves, Black: an odd number)."""
    moves = list(moves)
    if color == "white" and len(moves) % 2 == 1:
        moves = moves[:-1]
    if color == "black" and len(moves) % 2 == 0 and moves:
        moves = moves[:-1]
    return moves


def _score_for(color: str, result: str) -> Optional[float]:
    if result == "1/2-1/2":
        return 0.5
    if result == "1-0":
        return 1.0 if color == "white" else 0.0
    if result == "0-1":
        return 1.0 if color == "black" else 0.0
    return None                                   # unfinished or unknown


def summarize(games: list) -> list:
    """games: [{"color", "result", "sans": [...], "first_slip_move": int | None}, ...]
    Returns one row per (colour, opening), the most played first."""
    groups = {}
    for g in games:
        if not g["sans"]:
            continue
        score = _score_for(g["color"], g["result"])
        if score is None:
            continue
        name, line = name_opening(g["sans"], g["color"])
        grp = groups.setdefault((g["color"], name), {
            "color": g["color"], "name": name, "line": line,
            "games": 0, "wins": 0, "draws": 0, "losses": 0, "points": 0.0, "slips": [],
        })
        grp["games"] += 1
        grp["points"] += score
        grp["wins" if score == 1.0 else "draws" if score == 0.5 else "losses"] += 1
        if g.get("first_slip_move") is not None:
            grp["slips"].append(g["first_slip_move"])

    rows = []
    for grp in groups.values():
        n = grp["games"]
        pct = int(round(100 * grp["points"] / n))
        slips = grp["slips"]
        rows.append({
            "color": grp["color"],
            "name": grp["name"],
            "games": n,
            "wins": grp["wins"],
            "draws": grp["draws"],
            "losses": grp["losses"],
            "score": pct,
            "slip_games": len(slips),
            "typical_slip_move": int(round(statistics.median(slips))) if slips else None,
            "weak": n >= WEAK_MIN_GAMES and pct < WEAK_SCORE,
            "train_moves": training_moves(grp["line"], grp["color"]),
        })
    rows.sort(key=lambda r: (-r["games"], r["name"]))
    return rows[:MAX_ROWS]


def _engine(engine):
    if engine is not None:
        return engine
    from chess_coach.database import engine as default_engine
    return default_engine


def get_opening_report(username: str, engine=None) -> dict:
    with _engine(engine).connect() as conn:
        rows = conn.execute(text("""
            SELECT m.game_id, m.move_number, m.color, m.move_san, m.classification,
                   g.white, g.black, g.result
            FROM moves m JOIN games g ON m.game_id = g.game_id
            WHERE lower(g.username) = lower(:u) AND m.move_number <= :maxm
            ORDER BY m.game_id, m.id
        """), {"u": username, "maxm": MAX_FULL_MOVES}).fetchall()

    me = username.lower()
    by_game = {}
    for game_id, move_number, color, san, rating, white, black, result in rows:
        g = by_game.get(game_id)
        if g is None:
            if (white or "").lower() == me:
                mine = "white"
            elif (black or "").lower() == me:
                mine = "black"
            else:
                continue
            g = by_game[game_id] = {"color": mine, "result": result, "sans": [], "first_slip_move": None}
        g["sans"].append(san)
        if color == g["color"] and rating in SLIP_RATINGS and g["first_slip_move"] is None:
            g["first_slip_move"] = move_number

    games = list(by_game.values())
    return {"games": len(games), "openings": summarize(games)}
