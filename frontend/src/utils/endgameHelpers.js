// Logic for the endgame trainer. No React and no chess library in here, so it is easy to test.
//
// The answers come from the Lichess tablebase through our API. For a position it lists every legal
// move. A move's `category` is the result for the side that moves NEXT, so a move that leads to
// "loss" is a winning move for the player who made it.

export const FLIP = {
  win: 'loss',
  loss: 'win',
  'cursed-win': 'blessed-loss',
  'blessed-loss': 'cursed-win',
  'maybe-win': 'maybe-loss',
  'maybe-loss': 'maybe-win',
  draw: 'draw',
};

// Higher is better for the player who is choosing
const RANK = {
  win: 6, 'maybe-win': 5, 'cursed-win': 4, draw: 3, 'blessed-loss': 2, 'maybe-loss': 1, loss: 0,
};

export const rankOf = (outcome) => (outcome in RANK ? RANK[outcome] : -1);

// What a move gives the player who makes it
export const outcomeOf = (move) => FLIP[move.category] || 'unknown';

// How far a move is from the end of the game. Distance to mate is the fairest measure when it is known.
const dtzSize = (move) => {
  if (typeof move.dtm === 'number') return Math.abs(move.dtm);
  return typeof move.dtz === 'number' ? Math.abs(move.dtz) : 0;
};

// The moves that give the best result, fastest first
export function bestMoves(tb) {
  const moves = (tb && tb.moves) || [];
  if (!moves.length) return { rank: -1, outcome: 'unknown', moves: [] };
  const top = Math.max(...moves.map((m) => rankOf(outcomeOf(m))));
  const group = moves.filter((m) => rankOf(outcomeOf(m)) === top);
  const sorted = group
    .map((m, i) => ({ m, i }))
    .sort((a, b) => dtzSize(a.m) - dtzSize(b.m) || a.i - b.i)
    .map((x) => x.m);
  return { rank: top, outcome: outcomeOf(sorted[0]), moves: sorted };
}

export const toUci = (from, to, promotion) => `${from}${to}${promotion || ''}`;

// Is the player's move acceptable? A move is accepted when it keeps the best result the position has.
export function judgeMove(tb, uci) {
  const best = bestMoves(tb);
  const move = ((tb && tb.moves) || []).find((m) => m.uci === uci);
  if (!move) return { legal: false, accepted: false, fastest: false, outcome: 'unknown', best: best.outcome };
  const outcome = outcomeOf(move);
  const accepted = rankOf(outcome) === best.rank;
  const fastest = accepted && (best.outcome !== 'win'
    || dtzSize(move) === dtzSize(best.moves[0]));
  return { legal: true, accepted, fastest, outcome, best: best.outcome };
}

export function feedbackFor(verdict, san, goal) {
  if (!verdict.accepted) {
    if (verdict.best === 'win' && rankOf(verdict.outcome) >= rankOf('draw')) {
      return { tone: 'bad', text: `${san} lets the win slip. After that move the position is only a draw. Try again.` };
    }
    if (verdict.best === 'win') {
      return { tone: 'bad', text: `${san} throws the win away. Try again.` };
    }
    return { tone: 'bad', text: `${san} loses. Look for a move that keeps the draw.` };
  }
  if (goal === 'win' && !verdict.fastest) {
    return { tone: 'ok', text: `${san} keeps the win, but there was a faster way.` };
  }
  return { tone: 'good', text: goal === 'win' ? `${san} is the best move.` : `${san} holds the draw.` };
}

// The computer's reply. It plays the way that makes the player's life hardest: when it is winning it
// wins as fast as it can, when it is losing it resists as long as it can.
export function pickReply(tb) {
  const best = bestMoves(tb);
  if (!best.moves.length) return null;
  const losing = rankOf(best.outcome) < rankOf('draw');
  const group = best.moves;                       // already fastest first
  return losing ? group[group.length - 1] : group[0];
}

const FILES = 'abcdefgh';
const isSquare = (s) => s.length === 2 && FILES.includes(s[0]) && s[1] >= '1' && s[1] <= '8';

export function hintSquares(tb) {
  const best = bestMoves(tb).moves[0];
  if (!best || best.uci.length < 4) return null;
  const from = best.uci.slice(0, 2);
  const to = best.uci.slice(2, 4);
  return isSquare(from) && isSquare(to) ? { from, to } : null;
}

export function splitUci(uci) {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.length > 4 ? uci[4] : undefined };
}

// ---------- lessons ----------
// Every start position has 7 pieces or fewer and was checked against the tablebase.
//   goal  'win': keep the win, 'draw': hold the draw
//   until 'mate': play on to checkmate, 'promote': until the pawn is promoted,
//         'hold': survive `holdMoves` of your own moves (or until the game is drawn)
//   maxMoves: a winning lesson must be finished within this many of your own moves
export const LEVELS = ['Basics', 'Pawn endings', 'Queen endings', 'Rook endings'];

export const LESSONS = [
  {
    id: 'kq-vs-k', level: 'Basics', title: 'King and queen vs king', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 25, fen: '8/8/8/3k4/8/8/2Q5/4K3 w - - 0 1',
    blurb: 'Checkmate with the queen.',
    tip: 'Use the queen to shrink the box around the enemy king, then bring your own king close. Watch out for stalemate.',
  },
  {
    id: 'kr-vs-k', level: 'Basics', title: 'King and rook vs king', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 35, fen: '8/8/8/4k3/8/8/8/R3K3 w - - 0 1',
    blurb: 'Checkmate with the rook.',
    tip: 'Cut the enemy king off along a rank, then push it back one step at a time. Your king has to help.',
  },
  {
    id: 'kbb-vs-k', level: 'Basics', title: 'Two bishops vs king', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 45, fen: '8/8/8/3k4/8/8/8/2B1KB2 w - - 0 1',
    blurb: 'Checkmate with two bishops.',
    tip: 'Keep the bishops side by side on neighbouring diagonals to build a wall, and drive the king into a corner.',
  },
  {
    id: 'kbn-vs-k', level: 'Basics', title: 'Bishop and knight vs king', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 45, fen: '8/8/3k4/8/8/8/8/2BNK3 w - - 0 1',
    blurb: 'The hardest basic checkmate. Push the king to a corner the bishop controls.',
    tip: 'The king can only be mated in a corner of the bishop\'s colour. If it runs to the wrong corner, herd it along the edge to the right one. Use the knight to take away the last escape square.',
  },
  {
    id: 'kbn-corner', level: 'Basics', title: 'Bishop and knight: finish the mate', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 35, fen: '8/8/8/8/8/k7/2K5/NB6 w - - 0 1',
    blurb: 'The king is on the wrong side. Only a few moves keep the win, so think before each one.',
    tip: 'Your bishop is light-squared, so the mate happens in a light corner (a8 or h1). Take away the dark squares with the king and knight and push the enemy king along the edge to the right corner.',
  },
  {
    id: 'kpk-win', level: 'Pawn endings', title: 'King and pawn: take the key square', color: 'white', goal: 'win',
    until: 'promote', maxMoves: 30, fen: '4k3/8/4K3/4P3/8/8/8/8 w - - 0 1',
    blurb: 'Escort the pawn to the last rank.',
    tip: 'Keep your king in front of the pawn. When the kings face each other, the side that does not have to move holds the opposition.',
  },
  {
    id: 'kpk-opposition', level: 'Pawn endings', title: 'King and pawn: defend with the opposition', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 12, fen: '8/4k3/8/3K4/4P3/8/8/8 b - - 0 1',
    blurb: 'Only one move holds the draw. Find it, then keep finding it.',
    tip: 'Stay in front of the pawn and keep the opposition: meet the enemy king so that it is the one who has to give way. Do not let it step in front of you.',
  },
  {
    id: 'wrong-bishop', level: 'Pawn endings', title: 'Wrong bishop and rook pawn: hold the corner', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 12, fen: '7k/8/8/8/7P/8/6K1/5B2 b - - 0 1',
    blurb: 'The bishop cannot cover the queening corner, so the game is a draw.',
    tip: 'The pawn queens on a dark square but this bishop is light-squared. Stay in the corner. Once your king sits on h8, White can never make progress.',
  },
  {
    id: 'kq-vs-kr', level: 'Queen endings', title: 'Queen vs rook', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 45, fen: '8/8/8/3k4/8/1r6/8/Q3K3 w - - 0 1',
    blurb: 'Win the rook with a fork or a skewer, then finish with the queen.',
    tip: 'Look for checks that line up the king and the rook, and for forks. Keep your king close so the rook cannot give you a perpetual.',
  },
  {
    id: 'kq-vs-kp', level: 'Queen endings', title: 'Queen vs pawn on the seventh', color: 'white', goal: 'win',
    until: 'mate', maxMoves: 25, fen: '8/8/8/8/8/2K5/3pk3/Q7 w - - 0 1',
    blurb: 'Stop the pawn queening, and bring your king over to win it.',
    tip: 'Use checks to drag the enemy king in front of its own pawn, then step your king closer. Most queen moves here only draw, so be patient.',
  },
  {
    id: 'kp-vs-kq', level: 'Queen endings', title: 'Pawn vs queen: the stalemate trick', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 12, fen: '8/8/8/4Q3/8/7K/p1k5/8 b - - 0 1',
    blurb: 'A rook pawn on the seventh can sometimes draw against a queen.',
    tip: 'Get your king to the corner next to the pawn. If the queen takes the new piece, the position can be stalemate. Only one king move works here.',
  },
  {
    id: 'lucena', level: 'Rook endings', title: 'Lucena position: build the bridge', color: 'white', goal: 'win',
    until: 'promote', maxMoves: 30, fen: '1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1',
    blurb: 'The most important winning idea in rook endings.',
    tip: 'Your king is stuck in front of the pawn. Use your rook to cut the enemy king off, then shelter from the checks behind the rook.',
  },
  {
    id: 'philidor', level: 'Rook endings', title: 'Philidor position: hold the draw', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 15, fen: '4k3/8/r7/3KP3/8/8/8/7R b - - 0 1',
    blurb: 'The key defensive set-up with a rook against a rook and pawn.',
    tip: 'Keep your rook on the sixth rank so the enemy king cannot advance. Once the pawn moves to the sixth, check from behind.',
  },
  {
    id: 'rook-two-moves', level: 'Rook endings', title: 'Rook and pawn vs rook: only two moves hold', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 20, fen: '3k4/8/3KP3/8/8/8/r7/7R b - - 0 1',
    blurb: 'A much harder test than the Philidor set-up. The pawn is on the sixth, and nearly every move loses.',
    tip: 'Both saving moves are checks: one from the side along the sixth rank, one along the d-file. After that, keep checking so the king cannot hide and the pawn cannot move.',
  },
  {
    id: 'kr-vs-kb', level: 'Rook endings', title: 'Rook vs bishop: hold the draw', color: 'black', goal: 'draw',
    until: 'hold', holdMoves: 20, fen: '8/8/8/4k3/8/8/1b6/R3K3 b - - 0 1',
    blurb: 'A rook usually cannot beat a lone bishop, but two moves lose.',
    tip: 'Keep your king in the middle, away from the edge, and keep the bishop safe from forks and skewers. Do not let the rook trap it in a corner.',
  },
];

export function goalText(lesson) {
  if (lesson.until === 'mate') return 'Goal: checkmate';
  if (lesson.until === 'promote') return 'Goal: promote the pawn';
  return `Goal: hold the draw for ${lesson.holdMoves} moves`;
}

export function levelLessons(level, lessons = LESSONS) {
  return lessons.filter((l) => l.level === level);
}

// What to say when a lesson ends. `why` is one of mate, promote, hold, drawn, stuck, outOfMoves
export function endText(lesson, why) {
  switch (why) {
    case 'mate': return 'Checkmate. Well done.';
    case 'promote': return 'The pawn promoted and the win is safe. Well done.';
    case 'hold': return 'You held the draw. Well done.';
    case 'drawn': return lesson.goal === 'draw'
      ? 'The game is drawn. You held it. Well done.'
      : 'The game ended in a draw.';
    case 'outOfMoves': return `You are still winning, but you used all ${lesson.maxMoves} moves. Look for the fastest route next time.`;
    default: return 'This lesson is finished.';
  }
}

export function levelProgressText(level, progress, lessons = LESSONS) {
  const list = levelLessons(level, lessons);
  const done = list.filter((l) => progress && progress[l.id]).length;
  return `${done} of ${list.length} done`;
}

export function mistakesText(best) {
  if (best == null) return '';
  return best === 0 ? 'Best run: no mistakes' : `Best run: ${best} sent back`;
}

export function accuracyPercent(stats) {
  return stats.moves ? Math.round((100 * stats.firstTry) / stats.moves) : 0;
}
