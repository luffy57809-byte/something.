import {
  rangeText, headlineText, compareText, solveText, solveCompareText, reviewText, weakLine, streakLine, weekBars,
} from './weeklyHelpers';

describe('weekly summary wording', () => {
  test('date range', () => {
    expect(rangeText('2026-12-06', '2026-12-12')).toBe('Dec 6 to Dec 12');
    expect(rangeText('2026-12-28', '2027-01-03')).toBe('Dec 28 to Jan 3');
  });

  test('headline', () => {
    expect(headlineText({ total: 0, active_days: 0 })).toBe('No practice yet this week. Even a few minutes counts.');
    expect(headlineText(null)).toBe('No practice yet this week. Even a few minutes counts.');
    expect(headlineText({ total: 1, active_days: 1 })).toBe('1 exercise across 1 of 7 days.');
    expect(headlineText({ total: 42, active_days: 5 })).toBe('42 exercises across 5 of 7 days.');
  });

  test('comparison with last week', () => {
    expect(compareText(10, 4)).toBe('6 more than last week');
    expect(compareText(3, 8)).toBe('5 fewer than last week');
    expect(compareText(5, 5)).toBe('Same as last week');
    expect(compareText(0, 0)).toBe('Nothing yet');
    expect(compareText(7, 0)).toBe('Up from none last week');
    expect(compareText(0, 6)).toBe('6 fewer than last week');
  });

  test('puzzle solve rate', () => {
    expect(solveText({ puzzle_attempts: 0 })).toBe('No puzzles yet');
    expect(solveText({ puzzle_attempts: 8, puzzles_solved: 6, solve_pct: 75 })).toBe('75% (6 of 8)');
    expect(solveCompareText({ solve_pct: 75 }, { solve_pct: 60 })).toBe('Up 15 points on last week');
    expect(solveCompareText({ solve_pct: 50 }, { solve_pct: 60 })).toBe('Down 10 points on last week');
    expect(solveCompareText({ solve_pct: 50 }, { solve_pct: 50 })).toBe('Same as last week');
    expect(solveCompareText({ solve_pct: 50 }, { solve_pct: null })).toBe('');
    expect(solveCompareText(null, null)).toBe('');
  });

  test('opening review line', () => {
    expect(reviewText({ total: 0, due: 0, learned: 0 })).toBe('No opening positions saved yet.');
    expect(reviewText({ total: 5, due: 1, learned: 0 })).toBe('1 position due for review now.');
    expect(reviewText({ total: 5, due: 3, learned: 1 })).toBe('3 positions due for review now.');
    expect(reviewText({ total: 5, due: 0, learned: 2 })).toBe('All caught up. 2 positions well learned.');
  });

  test('weak opening line', () => {
    expect(weakLine({ name: 'Sicilian Defense', color: 'black', score: 25, games: 4 }))
      .toBe('Sicilian Defense as black: 25% in 4 games');
    expect(weakLine({ name: 'Scotch Game', color: 'white', score: 0, games: 1 }))
      .toBe('Scotch Game as white: 0% in 1 game');
  });

  test('streak line', () => {
    expect(streakLine({ streak: 0, best_streak: 0 })).toBe('No streak yet.');
    expect(streakLine({ streak: 0, best_streak: 9 })).toBe('No streak right now. Best: 9 days.');
    expect(streakLine({ streak: 1, best_streak: 4 })).toBe('1 day in a row. Best: 4.');
    expect(streakLine(null)).toBe('No streak yet.');
  });

  test('bars scale to the busiest day or the goal', () => {
    const days = [0, 5, 10, 20].map((total) => ({ total }));
    expect(weekBars(days, 10)).toEqual([0, 25, 50, 100]);
    expect(weekBars([{ total: 2 }, { total: 0 }], 10)).toEqual([20, 0]);
    expect(weekBars([{ total: 0 }, { total: 0 }], 0)).toEqual([0, 0]);
  });
});
