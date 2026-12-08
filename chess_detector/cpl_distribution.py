import math
cd /workspaces/something.
python3 - <<'PYEOF'
import os

files = {}

def load(p):
    if p not in files:
        files[p] = open(p, encoding="utf-8").read()
    return files[p]

def sub(p, old, new):
    n = load(p).count(old)
    assert n == 1, f"{p}: expected exactly one match, found {n}, for: {old[:70]!r}"
    files[p] = files[p].replace(old, new)

AUTH = "chess_coach/auth.py"
API = "chess_coach/api.py"
assert not os.path.exists("chess_coach/board_settings.py"), "already applied"

# ================= backend =================
files["chess_coach/board_settings.py"] = r'''# Keep these lists in sync with frontend/src/utils/boardThemes.js
THEMES = ["walnut", "green", "blue", "brown", "gray", "purple", "slate"]
HIGHLIGHTS = ["gold", "lime", "sky", "rose"]
ANIMATIONS = ["off", "fast", "normal", "slow"]
SIZES = ["small", "medium", "large"]

DEFAULTS = {
    "theme": "walnut",
    "highlight": "gold",
    "coordinates": True,
    "legalMoves": True,
    "animation": "normal",
    "size": "medium",
}


def normalize_settings(raw):
    """Keep only known keys with allowed values; fill everything else with defaults."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    choices = {"theme": THEMES, "highlight": HIGHLIGHTS, "animation": ANIMATIONS, "size": SIZES}
    for key, allowed in choices.items():
        value = raw.get(key)
        if isinstance(value, str) and value in allowed:
            out[key] = value
    for key in ("coordinates", "legalMoves"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    return out
'''

files["tests/test_board_settings.py"] = r'''import unittest

from chess_coach.board_settings import DEFAULTS, normalize_settings


class SettingsTests(unittest.TestCase):
    def test_empty_gives_defaults(self):
        self.assertEqual(normalize_settings({}), DEFAULTS)
        self.assertEqual(normalize_settings(None), DEFAULTS)
        self.assertEqual(normalize_settings("x"), DEFAULTS)

    def test_valid_values_are_kept(self):
        out = normalize_settings({"theme": "slate", "highlight": "rose", "size": "large", "animation": "off"})
        self.assertEqual(out["theme"], "slate")
        self.assertEqual(out["highlight"], "rose")
        self.assertEqual(out["size"], "large")
        self.assertEqual(out["animation"], "off")

    def test_bad_values_fall_back_to_defaults(self):
        self.assertEqual(normalize_settings({"theme": "nope"})["theme"], "walnut")
        self.assertEqual(normalize_settings({"theme": ["green"]})["theme"], "walnut")
        self.assertIs(normalize_settings({"coordinates": "yes"})["coordinates"], True)
        self.assertIs(normalize_settings({"legalMoves": 0})["legalMoves"], True)

    def test_booleans_can_be_turned_off(self):
        out = normalize_settings({"coordinates": False, "legalMoves": False})
        self.assertIs(out["coordinates"], False)
        self.assertIs(out["legalMoves"], False)

    def test_unknown_keys_are_dropped(self):
        self.assertNotIn("junk", normalize_settings({"junk": "x" * 100000}))


if __name__ == "__main__":
    unittest.main()
'''

sub(AUTH, "import os\nimport hashlib\n", "import os\nimport json\nimport hashlib\n")
sub(AUTH, '''            conn.execute(text("UPDATE users SET email_verified = 1"))
            conn.commit()
        except Exception:
            conn.rollback()
''', '''            conn.execute(text("UPDATE users SET email_verified = 1"))
            conn.commit()
        except Exception:
            conn.rollback()

        # Board settings saved per account
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN board_settings TEXT"))
            conn.commit()
        except Exception:
            conn.rollback()
''')
files[AUTH] = load(AUTH).rstrip("\n") + "\n\n\n" + r'''def get_board_settings(username: str) -> dict:
    with engine.connect() as conn:
        row = conn.execute(text("SELECT board_settings FROM users WHERE username = :u"),
                           {"u": username}).fetchone()
    if not row or not row[0]:
        return {}
    try:
        data = json.loads(row[0])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def set_board_settings(username: str, settings: dict) -> None:
    with engine.connect() as conn:
        conn.execute(text("UPDATE users SET board_settings = :s WHERE username = :u"),
                     {"s": json.dumps(settings), "u": username})
        conn.commit()
'''

assert "class SettingsRequest" not in load(API)
sub(API, "    get_user_by_email, mark_email_verified, set_password\n)",
         "    get_user_by_email, mark_email_verified, set_password,\n"
         "    get_board_settings, set_board_settings\n)")
sub(API, "from chess_coach.throttle import LoginThrottle",
         "from chess_coach.throttle import LoginThrottle\n"
         "from chess_coach.board_settings import normalize_settings")
sub(API, '@app.get("/auth/me")', r'''class SettingsRequest(BaseModel):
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


@app.get("/auth/me")''')

# ================= frontend =================
files["frontend/src/utils/boardThemes.js"] = r'''export const BOARD_THEMES = {
  walnut: { label: 'Walnut', light: '#ecdcb8', dark: '#7a4f35' },
  green: { label: 'Green', light: '#eeeed2', dark: '#769656' },
  blue: { label: 'Blue', light: '#dee3e6', dark: '#8ca2ad' },
  brown: { label: 'Classic brown', light: '#f0d9b5', dark: '#b58863' },
  gray: { label: 'Gray', light: '#e6e6e6', dark: '#8a8a8a' },
  purple: { label: 'Purple', light: '#ebe6f2', dark: '#8877b7' },
  slate: { label: 'Slate', light: '#a7b4c2', dark: '#4a5a6a' },
};

export const HIGHLIGHTS = {
  gold: { label: 'Gold', lastLight: '#efd98f', lastDark: '#b89242', selLight: '#f3c969', selDark: '#c99a2e' },
  lime: { label: 'Lime', lastLight: '#f6f669', lastDark: '#baca2b', selLight: '#ffff77', selDark: '#d5d63a' },
  sky: { label: 'Sky', lastLight: '#bfe0f5', lastDark: '#6aa6c9', selLight: '#9fd1f0', selDark: '#4f8fb5' },
  rose: { label: 'Rose', lastLight: '#f4c2c2', lastDark: '#c97a7a', selLight: '#f2a8a8', selDark: '#b95c5c' },
};

export const SIZE_PX = { small: 352, medium: 416, large: 480 };
export const ANIMATION_MS = { off: 0, fast: 100, normal: 180, slow: 350 };

export const DEFAULT_SETTINGS = {
  theme: 'walnut',
  highlight: 'gold',
  coordinates: true,
  legalMoves: true,
  animation: 'normal',
  size: 'medium',
};

// Keep only known keys with allowed values (the server does the same check)
const has = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

export function normalizeSettings(raw) {
  const src = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const out = { ...DEFAULT_SETTINGS };
  if (typeof src.theme === 'string' && has(BOARD_THEMES, src.theme)) out.theme = src.theme;
  if (typeof src.highlight === 'string' && has(HIGHLIGHTS, src.highlight)) out.highlight = src.highlight;
  if (typeof src.animation === 'string' && has(ANIMATION_MS, src.animation)) out.animation = src.animation;
  if (typeof src.size === 'string' && has(SIZE_PX, src.size)) out.size = src.size;
  if (typeof src.coordinates === 'boolean') out.coordinates = src.coordinates;
  if (typeof src.legalMoves === 'boolean') out.legalMoves = src.legalMoves;
  return out;
}
'''

files["frontend/src/context/BoardSettingsContext.js"] = r'''import React, {
  createContext, useCallback, useContext, useEffect, useRef, useState,
} from 'react';
import { useAuth } from './AuthContext';
import { getBoardSettings, saveBoardSettings } from '../api';
import { DEFAULT_SETTINGS, SIZE_PX, normalizeSettings } from '../utils/boardThemes';

const STORAGE_KEY = 'boardSettings';

const BoardSettingsContext = createContext({
  settings: DEFAULT_SETTINGS,
  size: SIZE_PX[DEFAULT_SETTINGS.size],
  update: () => {},
});

function readLocal() {
  try {
    return normalizeSettings(JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}'));
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

function writeLocal(settings) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // storage can be unavailable; the settings still work for this visit
  }
}

export function BoardSettingsProvider({ children }) {
  const { user } = useAuth();
  const userId = user ? user.id : null;
  const [settings, setSettings] = useState(readLocal);
  const current = useRef(settings);
  current.current = settings;

  // After login, load the settings saved on the account
  useEffect(() => {
    if (!userId) return undefined;
    let alive = true;
    getBoardSettings()
      .then((res) => {
        if (!alive) return;
        if (res.data.saved) {
          const next = normalizeSettings(res.data.settings);
          current.current = next;
          setSettings(next);
          writeLocal(next);
        } else {
          // nothing saved yet: keep this device's choices and save them to the account
          const local = readLocal();
          if (JSON.stringify(local) !== JSON.stringify(DEFAULT_SETTINGS)) {
            saveBoardSettings(local).catch(() => {});
          }
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [userId]);

  const update = useCallback((patch) => {
    const next = normalizeSettings({ ...current.current, ...patch });
    current.current = next;
    setSettings(next);
    writeLocal(next);
    if (userId) saveBoardSettings(next).catch(() => {});
  }, [userId]);

  return (
    <BoardSettingsContext.Provider value={{ settings, size: SIZE_PX[settings.size], update }}>
      {children}
    </BoardSettingsContext.Provider>
  );
}

export function useBoardSettings() {
  return useContext(BoardSettingsContext);
}
'''

files["frontend/src/components/ChessBoard.js"] = r'''import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Chessboard } from 'react-chessboard';
import { Chess } from 'chess.js';
import { BOARD_THEMES, HIGHLIGHTS, ANIMATION_MS } from '../utils/boardThemes';
import { useBoardSettings } from '../context/BoardSettingsContext';

const isLight = (sq) => (sq.charCodeAt(0) - 97 + Number(sq[1])) % 2 === 0;

export default function ChessBoard({
  fen, onDrop, draggable = true, orientation = 'white', arrows = null, highlightMove = null,
}) {
  const { settings, size } = useBoardSettings();
  const theme = BOARD_THEMES[settings.theme] || BOARD_THEMES.walnut;
  const hl = HIGHLIGHTS[settings.highlight] || HIGHLIGHTS.gold;

  const position = !fen || fen === 'start' ? new Chess().fen() : fen;
  const [selected, setSelected] = useState(null);
  const [lastMove, setLastMove] = useState(null);
  const pending = useRef(null);

  // When the position changes, highlight the move that caused it (if we made it)
  useEffect(() => {
    setLastMove(pending.current);
    pending.current = null;
    setSelected(null);
  }, [position]);

  const legalMoves = useMemo(() => {
    if (!selected) return [];
    try {
      return new Chess(position).moves({ square: selected, verbose: true });
    } catch {
      return [];
    }
  }, [selected, position]);

  const tryMove = (from, to) => {
    const ok = onDrop ? onDrop(from, to) !== false : false;
    if (ok) pending.current = { from, to };
    setSelected(null);
    return ok;
  };

  const handleSquareClick = (arg) => {
    if (!draggable) return;
    const square = typeof arg === 'string' ? arg : arg && arg.square;
    if (!square) return;

    if (selected && legalMoves.some((m) => m.to === square)) {
      tryMove(selected, square);
      return;
    }
    try {
      const game = new Chess(position);
      const piece = game.get(square);
      if (piece && piece.color === game.turn()) {
        setSelected(square === selected ? null : square);
      } else {
        setSelected(null);
      }
    } catch {
      setSelected(null);
    }
  };

  const squareStyles = useMemo(() => {
    const styles = {};
    const shownLast = highlightMove || lastMove;
    if (shownLast) {
      [shownLast.from, shownLast.to].forEach((sq) => {
        styles[sq] = { backgroundColor: isLight(sq) ? hl.lastLight : hl.lastDark };
      });
    }
    if (selected) {
      styles[selected] = { backgroundColor: isLight(selected) ? hl.selLight : hl.selDark };
    }
    if (settings.legalMoves) {
      legalMoves.forEach((m) => {
        const capture = m.captured || (m.flags || '').includes('e');
        const marker = capture
          ? 'radial-gradient(circle, transparent 62%, rgba(0,0,0,0.28) 64%)'
          : 'radial-gradient(circle, rgba(0,0,0,0.28) 20%, transparent 22%)';
        styles[m.to] = { ...(styles[m.to] || {}), backgroundImage: marker };
      });
    }
    return styles;
  }, [lastMove, highlightMove, selected, legalMoves, hl, settings.legalMoves]);

  const options = {
    id: 'chesslytic-board',
    position,
    boardOrientation: orientation,
    allowDragging: !!draggable,
    onPieceDrop: ({ sourceSquare, targetSquare }) => {
      if (!targetSquare || targetSquare === sourceSquare) return false;
      return tryMove(sourceSquare, targetSquare);
    },
    onSquareClick: handleSquareClick,
    squareStyles,
    lightSquareStyle: { backgroundColor: theme.light },
    darkSquareStyle: { backgroundColor: theme.dark },
    lightSquareNotationStyle: { color: theme.dark },
    darkSquareNotationStyle: { color: theme.light },
    showNotation: settings.coordinates,
    boardStyle: { borderRadius: 4, boxShadow: `0 0 0 3px ${theme.dark}` },
    showAnimations: settings.animation !== 'off',
    animationDurationInMs: ANIMATION_MS[settings.animation],
    ...(arrows ? { arrows } : {}),
  };

  return (
    <div style={{ width: size, maxWidth: '100%', minWidth: 0 }}>
      <Chessboard options={options} />
    </div>
  );
}
'''

sub("frontend/src/components/EvalBar.js", "import React from 'react';\n",
    "import React from 'react';\nimport { useBoardSettings } from '../context/BoardSettingsContext';\n")
sub("frontend/src/components/EvalBar.js",
    "export default function EvalBar({ evalScore, color = 'white', flip = false }) {\n",
    "export default function EvalBar({ evalScore, color = 'white', flip = false }) {\n"
    "  const { size } = useBoardSettings();\n")
sub("frontend/src/components/EvalBar.js", "        height: '416px',\n", "        height: `${size}px`,\n")

files["frontend/src/pages/Settings.js"] = r'''import React, { useState } from 'react';
import { Chess } from 'chess.js';
import ChessBoard from '../components/ChessBoard';
import { useBoardSettings } from '../context/BoardSettingsContext';
import { BOARD_THEMES, HIGHLIGHTS, DEFAULT_SETTINGS } from '../utils/boardThemes';
import './Settings.css';

const START = 'r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4';

const SIZE_LABELS = [['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']];
const ANIMATION_LABELS = [['off', 'Off'], ['fast', 'Fast'], ['normal', 'Normal'], ['slow', 'Slow']];

export default function Settings() {
  const { settings, update } = useBoardSettings();
  const [fen, setFen] = useState(START);

  const onDrop = (from, to) => {
    try {
      const g = new Chess(fen);
      if (!g.move({ from, to, promotion: 'q' })) return false;
      setFen(g.fen());
      return true;
    } catch {
      return false;
    }
  };

  return (
    <div className="settings-page">
      <div className="settings-header">
        <h1>Board settings</h1>
        <p>Your choices are saved to your account and follow you to other devices.</p>
      </div>

      <div className="settings-body">
        <div className="card settings-controls">
          <h3 className="settings-sub">Board colors</h3>
          <div className="swatch-grid">
            {Object.entries(BOARD_THEMES).map(([id, t]) => (
              <button
                key={id}
                type="button"
                className={`swatch-btn ${settings.theme === id ? 'active' : ''}`}
                onClick={() => update({ theme: id })}
              >
                <span className="swatch">
                  <i style={{ background: t.light }} />
                  <i style={{ background: t.dark }} />
                  <i style={{ background: t.dark }} />
                  <i style={{ background: t.light }} />
                </span>
                {t.label}
              </button>
            ))}
          </div>

          <h3 className="settings-sub">Highlight color</h3>
          <div className="swatch-grid">
            {Object.entries(HIGHLIGHTS).map(([id, h]) => (
              <button
                key={id}
                type="button"
                className={`swatch-btn ${settings.highlight === id ? 'active' : ''}`}
                onClick={() => update({ highlight: id })}
              >
                <span className="swatch">
                  <i style={{ background: h.lastLight }} />
                  <i style={{ background: h.lastDark }} />
                  <i style={{ background: h.lastDark }} />
                  <i style={{ background: h.lastLight }} />
                </span>
                {h.label}
              </button>
            ))}
          </div>

          <h3 className="settings-sub">Board size</h3>
          <div className="seg">
            {SIZE_LABELS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`seg-btn ${settings.size === id ? 'active' : ''}`}
                onClick={() => update({ size: id })}
              >
                {label}
              </button>
            ))}
          </div>

          <h3 className="settings-sub">Piece animation</h3>
          <div className="seg">
            {ANIMATION_LABELS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`seg-btn ${settings.animation === id ? 'active' : ''}`}
                onClick={() => update({ animation: id })}
              >
                {label}
              </button>
            ))}
          </div>

          <h3 className="settings-sub">Board options</h3>
          <label className="check-row">
            <input
              type="checkbox"
              checked={settings.coordinates}
              onChange={(e) => update({ coordinates: e.target.checked })}
            />
            Show coordinates on the board
          </label>
          <label className="check-row">
            <input
              type="checkbox"
              checked={settings.legalMoves}
              onChange={(e) => update({ legalMoves: e.target.checked })}
            />
            Show legal moves when you select a piece
          </label>

          <button type="button" className="btn btn-ghost" onClick={() => update(DEFAULT_SETTINGS)}>
            Reset to defaults
          </button>
        </div>

        <div className="settings-preview">
          <h3 className="settings-sub">Preview</h3>
          <p className="hint-text">Drag a piece, or click one, to try your settings.</p>
          <ChessBoard fen={fen} onDrop={onDrop} draggable />
          <button type="button" className="btn btn-ghost" onClick={() => setFen(START)}>
            Reset position
          </button>
        </div>
      </div>
    </div>
  );
}
'''

files["frontend/src/pages/Settings.css"] = r'''.settings-header { margin-bottom: 1.5rem; }
.settings-header p { color: var(--muted); margin-top: 0.3rem; }

.settings-body {
  display: grid;
  grid-template-columns: minmax(260px, 340px) 1fr;
  gap: 1.5rem;
  align-items: start;
}

.settings-sub { margin: 1.25rem 0 0.6rem; }
.settings-controls .settings-sub:first-child { margin-top: 0; }

.swatch-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: 0.5rem; }
.swatch-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.35rem;
  padding: 0.5rem;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--felt);
  color: var(--muted);
  cursor: pointer;
  font-family: var(--font-body);
  font-size: 0.8rem;
}
.swatch-btn:hover { color: var(--maple); }
.swatch-btn.active { border-color: var(--brass); color: var(--text); box-shadow: 0 0 0 1px var(--brass); }

.swatch { display: grid; grid-template-columns: 1fr 1fr; width: 48px; height: 48px; border-radius: 4px; overflow: hidden; }
.swatch i { display: block; }

.seg { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.seg-btn {
  padding: 0.4rem 0.9rem;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--felt);
  color: var(--muted);
  cursor: pointer;
  font-family: var(--font-body);
  font-size: 0.85rem;
}
.seg-btn:hover { color: var(--maple); }
.seg-btn.active { background: var(--brass); color: var(--felt); border-color: var(--brass); font-weight: 600; }

.check-row { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.5rem; color: var(--text); font-size: 0.95rem; }
.settings-controls .btn { margin-top: 1rem; }

.settings-preview { display: flex; flex-direction: column; gap: 0.75rem; align-items: flex-start; }

@media (max-width: 800px) { .settings-body { grid-template-columns: 1fr; } }
'''

sub("frontend/src/api/index.js", "export const getProgress = (username) =>",
    "export const getBoardSettings = () => API.get('/user/settings');\n\n"
    "export const saveBoardSettings = (settings) => API.put('/user/settings', { settings });\n\n"
    "export const getProgress = (username) =>")

sub("frontend/src/App.js", "import { resendVerification } from './api';",
    "import { resendVerification } from './api';\n"
    "import Settings from './pages/Settings';\n"
    "import { BoardSettingsProvider } from './context/BoardSettingsContext';")
sub("frontend/src/App.js", "<AuthProvider>", "<AuthProvider>\n      <BoardSettingsProvider>")
sub("frontend/src/App.js", "</AuthProvider>", "</BoardSettingsProvider>\n    </AuthProvider>")
sub("frontend/src/App.js", '<Route path="/reset-password" element={<ResetPassword />} />',
    '<Route path="/reset-password" element={<ResetPassword />} />\n'
    '            <Route path="/settings" element={\n'
    '              <PrivateRoute><Settings /></PrivateRoute>\n'
    '            } />')
sub("frontend/src/components/Navbar.js", '<Link to="/detect">Cheat Detection</Link>',
    '<Link to="/detect">Cheat Detection</Link>\n            <Link to="/settings">Settings</Link>')
sub("frontend/src/pages/PuzzleTrainer.css", "max-width: 500px;", "max-width: 580px;")

for path, content in files.items():
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
print("patched:", len(files), "files")
PYEOF

python3 -m py_compile chess_coach/auth.py chess_coach/api.py chess_coach/board_settings.py && echo "compile OK"
python -m unittest discover -s tests -t . 2>&1 | tail -3
git status -sbimport statistics
from typing import Optional

def compute_cpl_distribution(moves: list) -> dict:
    """
    Compute detailed CPL distribution stats for one side.
    
    Returns a dict with:
    - mean        : average CPL
    - median      : median CPL  
    - stdev       : standard deviation
    - variance    : variance
    - cv          : coefficient of variation (stdev/mean) — key cheating signal
    - skewness    : are mistakes randomly distributed or suspiciously even?
    - percentiles : 25th, 75th, 90th percentile CPL
    - blunder_pct : % of moves with CPL > 150
    - mistake_pct : % of moves with CPL > 50
    - perfect_pct : % of moves with CPL < 5
    - max_cpl     : worst single move
    - suspicious  : True if distribution looks engine-like
    """
    losses = [m.centipawn_loss for m in moves 
              if m.centipawn_loss is not None and not m.forced]
    
    if len(losses) < 5:
        return {"error": "not enough moves"}
    
    mean = statistics.mean(losses)
    median = statistics.median(losses)
    stdev = statistics.stdev(losses) if len(losses) > 1 else 0
    variance = statistics.variance(losses) if len(losses) > 1 else 0
    cv = stdev / mean if mean > 0 else 0
    
    # Skewness — human play is right-skewed (mostly small losses, occasional big ones)
    # Engine play is more symmetric and tight
    n = len(losses)
    if stdev > 0 and n >= 3:
        skewness = (n / ((n-1) * (n-2))) * sum(
            ((x - mean) / stdev) ** 3 for x in losses
        )
    else:
        skewness = 0
    
    # Percentiles
    sorted_losses = sorted(losses)
    p25 = sorted_losses[int(n * 0.25)]
    p75 = sorted_losses[int(n * 0.75)]
    p90 = sorted_losses[int(n * 0.90)]
    
    blunder_pct = sum(1 for x in losses if x > 150) / n * 100
    mistake_pct = sum(1 for x in losses if x > 50) / n * 100
    perfect_pct = sum(1 for x in losses if x < 5) / n * 100
    
    # Suspicious if:
    # - CV is very low (moves are unnaturally consistent)
    # - perfect_pct is very high (too many engine-perfect moves)
    # - skewness is near 0 (no random human blunders)
    suspicious = (
        cv < 0.8 and
        perfect_pct > 60 and
        blunder_pct < 3
    )
    
    return {
        "mean":        round(mean, 2),
        "median":      round(median, 2),
        "stdev":       round(stdev, 2),
        "variance":    round(variance, 2),
        "cv":          round(cv, 2),
        "skewness":    round(skewness, 2),
        "p25":         round(p25, 2),
        "p75":         round(p75, 2),
        "p90":         round(p90, 2),
        "blunder_pct": round(blunder_pct, 2),
        "mistake_pct": round(mistake_pct, 2),
        "perfect_pct": round(perfect_pct, 2),
        "max_cpl":     round(max(losses), 2),
        "move_count":  n,
        "suspicious":  suspicious,
    }


def cpl_distribution_score(dist: dict, count_blunders: bool = True) -> tuple[float, str]:
    """
    Convert CPL distribution stats into a 0-100 suspicion score.
    Returns (score, explanation).
    """
    if "error" in dist:
        return 0.0, "not enough data"
    
    score = 0.0
    reasons = []
    
    # Low CV = unnaturally consistent mistakes
    cv = dist["cv"]
    if cv < 0.3:
        score += 40
        reasons.append(f"very low variance (CV={cv})")
    elif cv < 0.6:
        score += 20
        reasons.append(f"low variance (CV={cv})")
    elif cv < 0.8:
        score += 10
        reasons.append(f"slightly low variance (CV={cv})")
    
    # High perfect move percentage
    perfect = dist["perfect_pct"]
    if perfect > 80:
        score += 35
        reasons.append(f"{perfect}% perfect moves")
    elif perfect > 65:
        score += 20
        reasons.append(f"{perfect}% perfect moves")
    elif perfect > 50:
        score += 10
        reasons.append(f"{perfect}% perfect moves")
    
    # No blunders
    blunders = dist["blunder_pct"]
    if not count_blunders:
        pass  # scored separately, adjusted for rating
    elif blunders == 0:
        score += 15
        reasons.append("zero blunders")
    elif blunders < 2:
        score += 8
        reasons.append(f"very few blunders ({blunders}%)")
    
    # Low skewness (humans should have right-skewed CPL distribution)
    skew = dist["skewness"]
    if abs(skew) < 0.5 and dist["mean"] < 20:
        score += 10
        reasons.append(f"unnaturally symmetric mistake distribution")
    
    score = min(score, 100.0)
    explanation = ", ".join(reasons) if reasons else "normal distribution"
    
    return round(score, 1), explanation
