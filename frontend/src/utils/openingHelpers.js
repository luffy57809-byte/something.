// Logic for the opening trainer. No React and no chess library in here, so it is easy to test.

export const MIN_GAMES = 30;      // a position seen in fewer games than this is "out of book"
export const MAIN_SHARE = 15;     // at least this % of players: a main move
export const PLAYABLE_SHARE = 5;  // at least this %: playable. Below it, the move is sent back.
export const MAX_PLY = 30;        // stop a session after this many half-moves
export const LEAVE_BOOK_RETRIES = 3;  // how often a move that leaves the book is taken back on one position

export const RATING_BANDS = [
  { id: 'beginner', label: 'Beginner (1000-1400)' },
  { id: 'club', label: 'Club (1600-1800)' },
  { id: 'strong', label: 'Strong (2000-2200)' },
  { id: 'expert', label: 'Expert (2500+)' },
];

// Starting points. The moves are played for both sides, then it is the chosen colour's turn.
// White courses need an even number of moves and Black courses an odd number.
export const COURSES = [
  { id: 'white-start', name: 'Start from move 1', color: 'white', moves: [] },
  { id: 'white-italian', name: 'Italian Game or Ruy Lopez', color: 'white', moves: ['e4', 'e5', 'Nf3', 'Nc6'] },
  { id: 'white-sicilian', name: 'Open Sicilian', color: 'white', moves: ['e4', 'c5', 'Nf3', 'd6'] },
  { id: 'white-qg', name: "Queen's Gambit", color: 'white', moves: ['d4', 'd5'] },
  { id: 'white-london', name: 'London System', color: 'white', moves: ['d4', 'd5', 'Bf4', 'Nf6', 'e3', 'e6'] },
  { id: 'black-e4', name: 'Defend against 1.e4', color: 'black', moves: ['e4'] },
  { id: 'black-d4', name: 'Defend against 1.d4', color: 'black', moves: ['d4'] },
  { id: 'black-sicilian', name: 'Sicilian Defence (Open)', color: 'black', moves: ['e4', 'c5', 'Nf3', 'd6', 'd4', 'cxd4', 'Nxd4', 'Nf6', 'Nc3'] },
  { id: 'black-french', name: 'French Defence', color: 'black', moves: ['e4', 'e6', 'd4', 'd5', 'Nc3'] },
  { id: 'black-caro', name: 'Caro-Kann Defence', color: 'black', moves: ['e4', 'c6', 'd4', 'd5', 'Nc3'] },
  { id: 'black-scandi', name: 'Scandinavian Defence', color: 'black', moves: ['e4', 'd5', 'exd5'] },
  { id: 'black-ruy', name: 'Ruy Lopez (as Black)', color: 'black', moves: ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5'] },
  { id: 'black-italian', name: 'Italian Game (as Black)', color: 'black', moves: ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4'] },
  { id: 'black-qg', name: "Queen's Gambit (as Black)", color: 'black', moves: ['d4', 'd5', 'c4'] },
  { id: 'black-slav', name: 'Slav Defence', color: 'black', moves: ['d4', 'd5', 'c4', 'c6', 'Nf3'] },
  { id: 'black-kid', name: "King's Indian Defence", color: 'black', moves: ['d4', 'Nf6', 'c4', 'g6', 'Nc3'] },
];

// Play each course's moves with the chess library and keep only the ones that are legal and end
// on the right colour's turn. A mistyped line is skipped instead of breaking the page.
export function buildCourses(ChessCtor, courses = COURSES) {
  const out = [];
  courses.forEach((c) => {
    try {
      const game = new ChessCtor();
      c.moves.forEach((san) => {
        if (!game.move(san)) throw new Error('illegal move ' + san);
      });
      const turn = game.turn() === 'w' ? 'white' : 'black';
      if (turn === c.color) out.push({ ...c, fen: game.fen() });
    } catch (e) {
      // skip this entry
    }
  });
  return out;
}

// "1. e4 e5 2. Nf3 Nc6" (a Black course shows the dots for a missing White move)
export function lineText(moves) {
  if (!moves.length) return 'The starting position';
  const parts = [];
  moves.forEach((san, i) => {
    if (i % 2 === 0) parts.push(`${i / 2 + 1}. ${san}`);
    else parts.push(san);
  });
  return parts.join(' ');
}

export function isOutOfBook(data) {
  return !data || !data.moves || data.moves.length === 0 || data.total < MIN_GAMES;
}

export function topMove(data) {
  const rows = (data && data.moves) || [];
  return rows.reduce((best, m) => (!best || m.games > best.games ? m : best), null);
}

// Judge the move a player just tried against what real players do in that position
export function judgeMove(data, san) {
  const rows = (data && data.moves) || [];
  const row = rows.find((m) => m.san === san) || null;
  const top = topMove(data);
  if (!row) return { verdict: 'novelty', accepted: false, row: null, top };
  if (row.share >= MAIN_SHARE) return { verdict: 'main', accepted: true, row, top };
  if (row.share >= PLAYABLE_SHARE) return { verdict: 'playable', accepted: true, row, top };
  return { verdict: 'rare', accepted: false, row, top };
}

// The computer's reply: a move chosen at random, weighted by how many games chose it
export function pickReply(data, rand = Math.random) {
  const rows = (data && data.moves) || [];
  const total = rows.reduce((s, m) => s + m.games, 0);
  if (!total) return null;
  let r = rand() * total;
  for (let i = 0; i < rows.length; i += 1) {
    r -= rows[i].games;
    if (r < 0) return rows[i];
  }
  return rows[rows.length - 1];
}

// Score of a move for the given colour (a win counts 1, a draw half), as a percentage
export function scorePercent(color, row) {
  if (!row) return 0;
  const own = color === 'white' ? row.white : row.black;
  return Math.round((own + row.draws / 2) * 10) / 10;
}

export function formatGames(n) {
  const v = Number(n) || 0;
  let s;
  if (v >= 1e6) s = `${(v / 1e6).toFixed(1)}M`;
  else if (v >= 1e4) s = `${Math.round(v / 1e3)}k`;
  else if (v >= 1e3) s = `${(v / 1e3).toFixed(1)}k`;
  else s = String(v);
  return s.replace(/\.0(?=[kM])/, '');
}

// Castling arrives as king-takes-rook (e1h1), so draw the king's real path instead
export function hintSquares(row, color) {
  if (!row) return null;
  const rank = color === 'white' ? '1' : '8';
  if (row.san === 'O-O') return { from: `e${rank}`, to: `g${rank}` };
  if (row.san === 'O-O-O') return { from: `e${rank}`, to: `c${rank}` };
  const m = /^([a-h][1-8])([a-h][1-8])/.exec(row.uci || '');
  return m ? { from: m[1], to: m[2] } : null;
}

export function feedbackFor(j, san, color) {
  const top = j.top;
  const topText = top ? ` The most popular move is ${top.san} (${top.share}% of players).` : '';
  switch (j.verdict) {
    case 'main':
      return {
        tone: 'good',
        text: `Good. ${san} is a main move: ${j.row.share}% of players choose it, and it scores ${scorePercent(color, j.row)}% for you.`,
      };
    case 'playable':
      return {
        tone: 'ok',
        text: `Playable. ${j.row.share}% of players choose ${san} and it scores ${scorePercent(color, j.row)}% for you.${top && top.san !== san ? topText : ''}`,
      };
    case 'rare':
      return {
        tone: 'bad',
        text: `Too rare. Only ${j.row.share}% of players choose ${san} here.${topText} Try again.`,
      };
    default:
      return {
        tone: 'bad',
        text: `Hardly anyone plays ${san} here.${topText} Try again.`,
      };
  }
}

// A move that is fine on its own but leads to a position almost nobody has reached: take it back
export function leaveBookText(san) {
  return `Try again. After ${san} there are fewer than ${MIN_GAMES} games to learn from, so that move leaves the book. Pick another move.`;
}

export function accuracyPercent(stats) {
  return stats.moves ? Math.round((100 * stats.firstTry) / stats.moves) : 0;
}

// A short label for the result bar of a move
export function resultsLabel(row) {
  return `White ${row.white}%, draws ${row.draws}%, Black ${row.black}%`;
}
// ---------- spaced repetition ----------

export const REVIEW_BATCH = 10;   // positions per review session

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// "in 3 hours", "in 2 days" ... for a due time given in seconds since 1970
export function dueInText(nextDueAt, now = Math.floor(Date.now() / 1000)) {
  if (!nextDueAt) return '';
  const s = nextDueAt - now;
  if (s <= 0) return 'now';
  if (s < 3600) return `in ${plural(Math.max(1, Math.floor(s / 60)), 'minute')}`;
  if (s < 86400) return `in ${plural(Math.floor(s / 3600), 'hour')}`;
  return `in ${plural(Math.max(1, Math.round(s / 86400)), 'day')}`;
}

// The line on top of the opening list, from the counts the server sends
export function reviewCountText(info, now) {
  if (!info) return '';
  if (info.total === 0) {
    return 'Play an opening below. The positions you practise are saved here and come back for review.';
  }
  const learned = `${info.learned} of ${info.total} saved positions learned.`;
  if (info.due > 0) return `${plural(info.due, 'position')} due for review. ${learned}`;
  const when = dueInText(info.next_due_at, now);
  return `Nothing due right now${when ? `. The next one is due ${when}` : ''}. ${learned}`;
}

export function reviewSummaryText(stats) {
  if (!stats.done) return 'You did not solve any positions this time.';
  const pct = Math.round((100 * stats.firstTry) / stats.done);
  return `You solved ${plural(stats.done, 'position')}, ${pct}% on the first try.`;
}

// ---------- your openings (report) ----------

export const TRAIN_NAME_MAX = 60;
const SAN_RE = /^[A-Za-z0-9=+#-]{2,8}$/;

// The trainer address for one row of the report
export function trainLink(row) {
  const q = new URLSearchParams({ color: row.color, moves: row.train_moves.join(','), name: row.name });
  return `/openings?${q.toString()}`;
}

// Reads that address back. Returns null for anything that is not a plausible line, so a
// mistyped or tampered link just opens the normal opening list.
export function parseTrainParams(search) {
  const q = new URLSearchParams(search || '');
  const color = q.get('color');
  if (color !== 'white' && color !== 'black') return null;
  const raw = q.get('moves');
  if (raw === null) return null;
  const moves = raw === '' ? [] : raw.split(',');
  if (moves.length > MAX_PLY || !moves.every((m) => SAN_RE.test(m))) return null;
  const name = (q.get('name') || '').replace(/[^\w .:'()/,&-]/g, '').trim().slice(0, TRAIN_NAME_MAX)
    || 'Your opening';
  return { color, moves, name };
}

export const recordText = (row) => `${row.wins}W ${row.draws}D ${row.losses}L`;

export function slipText(row) {
  if (!row.slip_games) return '';
  const when = row.typical_slip_move ? `, usually around move ${row.typical_slip_move}` : '';
  return `Mistake in the first 10 moves in ${row.slip_games} of ${plural(row.games, 'game')}${when}.`;
}

export function reportSummaryText(report) {
  if (!report || !report.games) {
    return 'No analyzed games found for this username yet. Analyze some games on the Dashboard first.';
  }
  const weak = report.openings.filter((o) => o.weak).length;
  const head = `${plural(report.games, 'game')} analyzed.`;
  if (weak) return `${head} ${plural(weak, 'opening')} to work on.`;
  return `${head} No opening is clearly costing you points yet.`;
}
