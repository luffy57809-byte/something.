import {
  LESSONS, LEVELS, accuracyPercent, bestMoves, endText, feedbackFor, goalText, hintSquares, judgeMove,
  levelLessons, levelProgressText, mistakesText, outcomeOf, pickReply, rankOf, splitUci, toUci,
} from './endgameHelpers';

// Real tablebase answer for 4k3/8/4K3/8/8/8/8/3Q4 w (king and queen vs king), shortened
const KQK = {
  category: 'win',
  moves: [
    { uci: 'd1d4', san: 'Qd4', category: 'loss', dtz: -2 },
    { uci: 'd1d7', san: 'Qd7+', category: 'loss', dtz: -2 },
    { uci: 'd1a1', san: 'Qa1', category: 'loss', dtz: -4 },
    { uci: 'e6d5', san: 'Kd5', category: 'loss', dtz: -10 },
    { uci: 'd1d6', san: 'Qd6', category: 'draw', dtz: 0 },
    { uci: 'd1d8', san: 'Qd8+', category: 'draw', dtz: 0 },
  ],
};

// A defender's position: two moves hold the draw, one loses
const HOLD = {
  category: 'draw',
  moves: [
    { uci: 'a6a2', san: 'Ra2', category: 'draw', dtz: 0 },
    { uci: 'e8d7', san: 'Kd7', category: 'draw', dtz: 0 },
    { uci: 'a6a1', san: 'Ra1', category: 'win', dtz: 9 },
  ],
};

describe('endgame results', () => {
  test('a move that leaves the opponent lost is a win for the player', () => {
    expect(outcomeOf({ category: 'loss' })).toBe('win');
    expect(outcomeOf({ category: 'win' })).toBe('loss');
    expect(outcomeOf({ category: 'draw' })).toBe('draw');
    expect(outcomeOf({ category: 'cursed-win' })).toBe('blessed-loss');
    expect(outcomeOf({ category: 'nonsense' })).toBe('unknown');
    expect(rankOf('win') > rankOf('draw')).toBe(true);
    expect(rankOf('draw') > rankOf('loss')).toBe(true);
    expect(rankOf('unknown')).toBe(-1);
  });

  test('the best moves come fastest first', () => {
    const best = bestMoves(KQK);
    expect(best.outcome).toBe('win');
    expect(best.moves.map((m) => m.san)).toEqual(['Qd4', 'Qd7+', 'Qa1', 'Kd5']);
    expect(bestMoves(HOLD).outcome).toBe('draw');
    expect(bestMoves({ moves: [] }).moves).toEqual([]);
    expect(bestMoves(null).outcome).toBe('unknown');
  });
});

describe('judging the player\'s move', () => {
  test('the fastest winning move is accepted', () => {
    expect(judgeMove(KQK, 'd1d4')).toEqual({ legal: true, accepted: true, fastest: true, outcome: 'win', best: 'win' });
  });

  test('a slower move that keeps the win is accepted but not fastest', () => {
    const v = judgeMove(KQK, 'e6d5');
    expect(v.accepted).toBe(true);
    expect(v.fastest).toBe(false);
  });

  test('a move that lets the win slip is sent back', () => {
    const v = judgeMove(KQK, 'd1d6');
    expect(v.accepted).toBe(false);
    expect(v.outcome).toBe('draw');
    expect(v.best).toBe('win');
  });

  test('a move that is not in the list is not legal', () => {
    expect(judgeMove(KQK, 'a1a2').legal).toBe(false);
    expect(judgeMove(null, 'a1a2').legal).toBe(false);
  });

  test('when holding a draw, any drawing move is accepted and a losing move is not', () => {
    expect(judgeMove(HOLD, 'a6a2').accepted).toBe(true);
    expect(judgeMove(HOLD, 'e8d7').accepted).toBe(true);
    expect(judgeMove(HOLD, 'a6a2').fastest).toBe(true);
    const bad = judgeMove(HOLD, 'a6a1');
    expect(bad.accepted).toBe(false);
    expect(bad.outcome).toBe('loss');
  });

  test('the wording matches what happened', () => {
    expect(feedbackFor(judgeMove(KQK, 'd1d4'), 'Qd4', 'win')).toEqual({ tone: 'good', text: 'Qd4 is the best move.' });
    expect(feedbackFor(judgeMove(KQK, 'e6d5'), 'Kd5', 'win').tone).toBe('ok');
    expect(feedbackFor(judgeMove(KQK, 'e6d5'), 'Kd5', 'win').text).toContain('faster way');
    const slip = feedbackFor(judgeMove(KQK, 'd1d6'), 'Qd6', 'win');
    expect(slip.tone).toBe('bad');
    expect(slip.text).toContain('only a draw');
    expect(feedbackFor(judgeMove(HOLD, 'e8d7'), 'Kd7', 'draw').text).toBe('Kd7 holds the draw.');
    expect(feedbackFor(judgeMove(HOLD, 'a6a1'), 'Ra1', 'draw').text).toContain('loses');
    const lost = feedbackFor({ accepted: false, best: 'win', outcome: 'loss' }, 'Kg1', 'win');
    expect(lost.text).toContain('throws the win away');
  });

  test('a hint shows the quickest move', () => {
    expect(hintSquares(KQK)).toEqual({ from: 'd1', to: 'd4' });
    expect(hintSquares({ moves: [] })).toBeNull();
    expect(hintSquares({ moves: [{ uci: 'zz', category: 'loss' }] })).toBeNull();
  });

  test('moves are written and read as uci', () => {
    expect(toUci('e7', 'e8', 'q')).toBe('e7e8q');
    expect(toUci('d1', 'd4')).toBe('d1d4');
    expect(splitUci('e7e8q')).toEqual({ from: 'e7', to: 'e8', promotion: 'q' });
    expect(splitUci('d1d4')).toEqual({ from: 'd1', to: 'd4', promotion: undefined });
  });
});

describe('the computer\'s reply', () => {
  test('when winning it wins as fast as it can', () => {
    const tb = { moves: [
      { uci: 'a', san: 'A', category: 'loss', dtz: -8 },
      { uci: 'b', san: 'B', category: 'loss', dtz: -2 },
      { uci: 'c', san: 'C', category: 'draw', dtz: 0 },
    ] };
    expect(pickReply(tb).san).toBe('B');
  });

  test('when losing it resists as long as it can', () => {
    const tb = { moves: [
      { uci: 'a', san: 'A', category: 'win', dtz: 3 },
      { uci: 'b', san: 'B', category: 'win', dtz: 9 },
      { uci: 'c', san: 'C', category: 'win', dtz: 5 },
    ] };
    expect(pickReply(tb).san).toBe('B');
  });

  test('when it can only draw it takes the first drawing move, and never a losing one', () => {
    const tb = { moves: [
      { uci: 'a', san: 'A', category: 'win', dtz: 3 },
      { uci: 'b', san: 'B', category: 'draw', dtz: 0 },
      { uci: 'c', san: 'C', category: 'draw', dtz: 0 },
    ] };
    expect(pickReply(tb).san).toBe('B');
  });

  test('no moves, no reply', () => {
    expect(pickReply({ moves: [] })).toBeNull();
    expect(pickReply(null)).toBeNull();
  });
});

describe('the lessons', () => {
  const pieces = (fen) => fen.split(' ')[0].split('').filter((c) => /[a-zA-Z]/.test(c)).length;

  test('ids are unique and safe to save', () => {
    const ids = LESSONS.map((l) => l.id);
    expect(new Set(ids).size).toBe(ids.length);
    ids.forEach((id) => expect(/^[a-z0-9][a-z0-9-]{0,39}$/.test(id)).toBe(true));
  });

  test('every lesson is complete and starts with the right side to move', () => {
    LESSONS.forEach((l) => {
      expect(LEVELS.includes(l.level)).toBe(true);
      expect(l.fen.split(' ')[1]).toBe(l.color.charAt(0));
      expect(pieces(l.fen) <= 7).toBe(true);
      expect(l.title.length > 0 && l.blurb.length > 0 && l.tip.length > 0).toBe(true);
      if (l.until === 'hold') {
        expect(l.goal).toBe('draw');
        expect(l.holdMoves > 0).toBe(true);
      } else {
        expect(['mate', 'promote'].includes(l.until)).toBe(true);
        expect(l.goal).toBe('win');
        expect(l.maxMoves > 0).toBe(true);
      }
    });
  });

  test('every level has lessons', () => {
    LEVELS.forEach((level) => expect(levelLessons(level).length).toBeGreaterThan(0));
  });

  test('wording', () => {
    expect(goalText({ until: 'mate' })).toBe('Goal: checkmate');
    expect(goalText({ until: 'promote' })).toBe('Goal: promote the pawn');
    expect(goalText({ until: 'hold', holdMoves: 15 })).toBe('Goal: hold the draw for 15 moves');
    expect(endText({ goal: 'win' }, 'mate')).toBe('Checkmate. Well done.');
    expect(endText({ goal: 'draw' }, 'drawn')).toContain('You held it');
    expect(endText({ goal: 'win' }, 'drawn')).toBe('The game ended in a draw.');
    expect(endText({ goal: 'win', maxMoves: 25 }, 'outOfMoves')).toContain('all 25 moves');
    expect(endText({}, 'whatever')).toBe('This lesson is finished.');
    expect(mistakesText(null)).toBe('');
    expect(mistakesText(0)).toBe('Best run: no mistakes');
    expect(mistakesText(3)).toBe('Best run: 3 sent back');
    expect(accuracyPercent({ moves: 0, firstTry: 0 })).toBe(0);
    expect(accuracyPercent({ moves: 8, firstTry: 6 })).toBe(75);
  });

  test('progress per level', () => {
    const done = { 'kq-vs-k': { completions: 1 }, 'kr-vs-k': { completions: 2 } };
    expect(levelProgressText('Basics', done)).toBe('2 of 3 done');
    expect(levelProgressText('Rook endings', done)).toBe('0 of 2 done');
    expect(levelProgressText('Basics', null)).toBe('0 of 3 done');
  });
});
