import { Chess } from 'chess.js';
import {
  COURSES, MIN_GAMES, buildCourses, lineText, isOutOfBook, judgeMove, pickReply,
  scorePercent, formatGames, hintSquares, feedbackFor, accuracyPercent,
  dueInText, reviewCountText, reviewSummaryText, REVIEW_BATCH,
  LEAVE_BOOK_RETRIES, leaveBookText, TRAIN_NAME_MAX, trainLink, parseTrainParams, recordText, slipText, reportSummaryText,
} from './openingHelpers';

const row = (san, games, w, d, b, uci) => ({
  san, uci, games, share: 0, white: w, draws: d, black: b,
});

// shares are of the games that continued
const DATA = {
  total: 1000,
  opening: null,
  moves: [
    { ...row('e5', 500, 50, 10, 40, 'e7e5'), share: 62.5 },
    { ...row('c5', 250, 40, 10, 50, 'c7c5'), share: 31.25 },
    { ...row('e6', 40, 45, 5, 50, 'e7e6'), share: 5 },
    { ...row('a6', 10, 60, 10, 30, 'a7a6'), share: 1.25 },
  ],
};

describe('courses', () => {
  test('every course has the right number of moves for its colour', () => {
    COURSES.forEach((c) => {
      expect(c.moves.length % 2).toBe(c.color === 'white' ? 0 : 1);
    });
  });

  test('course ids are unique', () => {
    expect(new Set(COURSES.map((c) => c.id)).size).toBe(COURSES.length);
  });

  test('every course is legal with the real chess library', () => {
    const built = buildCourses(Chess).map((c) => c.id);
    const dropped = COURSES.map((c) => c.id).filter((id) => !built.includes(id));
    expect(dropped).toEqual([]);
  });

  test('a course with an illegal move is dropped, not thrown', () => {
    const bad = [{ id: 'x', name: 'x', color: 'white', moves: ['e5'] }];
    expect(buildCourses(Chess, bad)).toEqual([]);
  });

  test('a course ending on the wrong colour is dropped', () => {
    const wrong = [{ id: 'y', name: 'y', color: 'black', moves: ['e4', 'e5'] }];
    expect(buildCourses(Chess, wrong)).toEqual([]);
  });

  test('lineText numbers the moves', () => {
    expect(lineText([])).toBe('The starting position');
    expect(lineText(['e4', 'e5', 'Nf3'])).toBe('1. e4 e5 2. Nf3');
  });
});

describe('judging a move', () => {
  test('a main move is accepted', () => {
    const j = judgeMove(DATA, 'e5');
    expect(j.verdict).toBe('main');
    expect(j.accepted).toBe(true);
    expect(j.top.san).toBe('e5');
  });

  test('a playable move is accepted at exactly the threshold', () => {
    expect(judgeMove(DATA, 'e6').verdict).toBe('playable');
    expect(judgeMove(DATA, 'e6').accepted).toBe(true);
  });

  test('a rare move is sent back', () => {
    const j = judgeMove(DATA, 'a6');
    expect(j.verdict).toBe('rare');
    expect(j.accepted).toBe(false);
  });

  test('a move nobody played is a novelty and is sent back', () => {
    const j = judgeMove(DATA, 'h6');
    expect(j.verdict).toBe('novelty');
    expect(j.accepted).toBe(false);
    expect(j.row).toBeNull();
  });

  test('the feedback names the move and the popular alternative', () => {
    expect(feedbackFor(judgeMove(DATA, 'a6'), 'a6', 'black').text).toContain('most popular move is e5');
    expect(feedbackFor(judgeMove(DATA, 'c5'), 'c5', 'black').text).toContain('scores');
    expect(feedbackFor(judgeMove(DATA, 'h6'), 'h6', 'black').tone).toBe('bad');
  });
});

describe('book and replies', () => {
  test('out of book', () => {
    expect(isOutOfBook(null)).toBe(true);
    expect(isOutOfBook({ total: 5000, moves: [] })).toBe(true);
    expect(isOutOfBook({ total: MIN_GAMES - 1, moves: DATA.moves })).toBe(true);
    expect(isOutOfBook(DATA)).toBe(false);
  });

  test('replies follow the weights', () => {
    expect(pickReply(DATA, () => 0).san).toBe('e5');
    expect(pickReply(DATA, () => 0.64).san).toBe('c5');   // 0.64 * 800 = 512, past the 500 for e5
    expect(pickReply(DATA, () => 0.999999).san).toBe('a6');
  });

  test('no moves, no reply', () => {
    expect(pickReply({ moves: [] })).toBeNull();
    expect(pickReply(null)).toBeNull();
  });
});

describe('formatting and scores', () => {
  test('score counts a draw as half', () => {
    expect(scorePercent('white', { white: 50, draws: 10, black: 40 })).toBe(55);
    expect(scorePercent('black', { white: 50, draws: 10, black: 40 })).toBe(45);
  });

  test('game counts', () => {
    expect(formatGames(7)).toBe('7');
    expect(formatGames(1000)).toBe('1k');
    expect(formatGames(1500)).toBe('1.5k');
    expect(formatGames(25000)).toBe('25k');
    expect(formatGames(3400000)).toBe('3.4M');
  });

  test('hint squares, including castling', () => {
    expect(hintSquares({ san: 'e5', uci: 'e7e5' }, 'black')).toEqual({ from: 'e7', to: 'e5' });
    expect(hintSquares({ san: 'O-O', uci: 'e1h1' }, 'white')).toEqual({ from: 'e1', to: 'g1' });
    expect(hintSquares({ san: 'O-O-O', uci: 'e8a8' }, 'black')).toEqual({ from: 'e8', to: 'c8' });
    expect(hintSquares(null, 'white')).toBeNull();
  });

  test('accuracy', () => {
    expect(accuracyPercent({ moves: 0, firstTry: 0 })).toBe(0);
    expect(accuracyPercent({ moves: 8, firstTry: 6 })).toBe(75);
  });
});
describe('spaced repetition text', () => {
  const NOW = 1000000;

  test('due times in words', () => {
    expect(dueInText(null, NOW)).toBe('');
    expect(dueInText(NOW - 5, NOW)).toBe('now');
    expect(dueInText(NOW + 30, NOW)).toBe('in 1 minute');
    expect(dueInText(NOW + 600, NOW)).toBe('in 10 minutes');
    expect(dueInText(NOW + 3600, NOW)).toBe('in 1 hour');
    expect(dueInText(NOW + 3 * 3600 + 100, NOW)).toBe('in 3 hours');
    expect(dueInText(NOW + 86399, NOW)).toBe('in 23 hours');
    expect(dueInText(NOW + 86400, NOW)).toBe('in 1 day');
    expect(dueInText(NOW + 5 * 86400, NOW)).toBe('in 5 days');
  });

  test('the review line for each situation', () => {
    expect(reviewCountText(null, NOW)).toBe('');
    expect(reviewCountText({ total: 0, due: 0, learned: 0, next_due_at: null }, NOW)).toContain('Play an opening');
    expect(reviewCountText({ total: 14, due: 3, learned: 2, next_due_at: null }, NOW))
      .toBe('3 positions due for review. 2 of 14 saved positions learned.');
    expect(reviewCountText({ total: 5, due: 1, learned: 0, next_due_at: null }, NOW))
      .toBe('1 position due for review. 0 of 5 saved positions learned.');
    expect(reviewCountText({ total: 14, due: 0, learned: 2, next_due_at: NOW + 3 * 3600 + 5 }, NOW))
      .toBe('Nothing due right now. The next one is due in 3 hours. 2 of 14 saved positions learned.');
  });

  test('the review summary', () => {
    expect(reviewSummaryText({ done: 0, firstTry: 0 })).toBe('You did not solve any positions this time.');
    expect(reviewSummaryText({ done: 8, firstTry: 6 })).toBe('You solved 8 positions, 75% on the first try.');
    expect(reviewSummaryText({ done: 1, firstTry: 1 })).toBe('You solved 1 position, 100% on the first try.');
  });

  test('a session is a sensible size', () => {
    expect(REVIEW_BATCH).toBeGreaterThan(4);
  });
});

describe('your openings report', () => {
  const ruy = {
    color: 'white', name: 'Ruy Lopez', games: 4, wins: 1, draws: 1, losses: 2, score: 38,
    slip_games: 2, typical_slip_move: 7, weak: true, train_moves: ['e4', 'e5', 'Nf3', 'Nc6'],
  };

  test('the trainer link round-trips', () => {
    const link = trainLink(ruy);
    expect(link.startsWith('/openings?')).toBe(true);
    expect(parseTrainParams(link.slice(link.indexOf('?')))).toEqual({
      color: 'white', moves: ['e4', 'e5', 'Nf3', 'Nc6'], name: 'Ruy Lopez',
    });
  });

  test('White can start from move one', () => {
    const r = { ...ruy, train_moves: [] };
    expect(parseTrainParams(trainLink(r).slice(trainLink(r).indexOf('?'))).moves).toEqual([]);
  });

  test('odd links are refused', () => {
    expect(parseTrainParams('')).toBe(null);
    expect(parseTrainParams('?color=green&moves=e4')).toBe(null);
    expect(parseTrainParams('?color=white')).toBe(null);
    expect(parseTrainParams('?color=white&moves=e4,<script>')).toBe(null);
    expect(parseTrainParams('?color=white&moves=' + Array(31).fill('e4').join(','))).toBe(null);
  });

  test('the name is cleaned and limited', () => {
    expect(parseTrainParams('?color=white&moves=e4&name=%3Cb%3EHi%3C%2Fb%3E').name).toBe('bHi/b');
    expect(parseTrainParams('?color=white&moves=e4&name=').name).toBe('Your opening');
    expect(parseTrainParams('?color=white&moves=e4&name=' + 'a'.repeat(200)).name.length).toBe(TRAIN_NAME_MAX);
  });

  test('texts', () => {
    expect(recordText(ruy)).toBe('1W 1D 2L');
    expect(slipText(ruy)).toBe('Mistake in the first 10 moves in 2 of 4 games, usually around move 7.');
    expect(slipText({ ...ruy, games: 1, slip_games: 1, typical_slip_move: null }))
      .toBe('Mistake in the first 10 moves in 1 of 1 game.');
    expect(slipText({ ...ruy, slip_games: 0 })).toBe('');
  });

  test('the summary line', () => {
    expect(reportSummaryText(null)).toContain('No analyzed games');
    expect(reportSummaryText({ games: 0, openings: [] })).toContain('No analyzed games');
    expect(reportSummaryText({ games: 12, openings: [ruy, { ...ruy, weak: false }] }))
      .toBe('12 games analyzed. 1 opening to work on.');
    expect(reportSummaryText({ games: 1, openings: [{ ...ruy, weak: false }] }))
      .toBe('1 game analyzed. No opening is clearly costing you points yet.');
  });
});

describe('leaving the book', () => {
  test('the take-back message says try again and names the move', () => {
    const t = leaveBookText('Bxf7+');
    expect(t).toContain('Try again');
    expect(t).toContain('Bxf7+');
    expect(t).toContain(String(MIN_GAMES));
  });

  test('a move is taken back a few times, not forever', () => {
    expect(LEAVE_BOOK_RETRIES).toBeGreaterThan(0);
    expect(LEAVE_BOOK_RETRIES < 10).toBe(true);
  });
});
