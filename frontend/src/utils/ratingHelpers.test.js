import {
  chooseCategory, ratingChart, ratingSummary, changeText, dateSpan, pointTitle, tabLabel,
} from './ratingHelpers';

const pts = (ratings) => ratings.map((rating, i) => ({ rating, date: `2026-12-${String(i + 1).padStart(2, '0')}` }));

describe('rating chart', () => {
  test('the range is rounded out to tidy numbers', () => {
    const c = ratingChart(pts([1512, 1530, 1498]));
    expect(c.lo).toBe(1450);
    expect(c.hi).toBe(1550);
    expect(c.xs.length).toBe(3);
  });

  test('higher ratings sit higher on the chart and the line spans the width', () => {
    const c = ratingChart(pts([1500, 1600]), 400, 120, 10);
    expect(c.ys[1] < c.ys[0]).toBe(true);
    expect(c.xs).toEqual([10, 390]);
    expect(c.line.split(' ').length).toBe(2);
  });

  test('one game sits in the middle, and a flat rating still has a range', () => {
    const one = ratingChart(pts([1500]));
    expect(one.xs).toEqual([200]);
    expect(one.hi > one.lo).toBe(true);
    const flat = ratingChart(pts([1500, 1500]));
    expect(flat.hi > flat.lo).toBe(true);
    expect(Number.isFinite(flat.ys[0])).toBe(true);
  });
});

describe('rating summary', () => {
  test('current, best and recent change', () => {
    const s = ratingSummary(pts([1500, 1520, 1560, 1540, 1550]));
    expect(s.current).toBe(1550);
    expect(s.peak).toBe(1560);
    expect(s.k).toBe(4);
    expect(s.change).toBe(50);
    expect(s.games).toBe(5);
  });

  test('the change looks back at most 10 games', () => {
    const ratings = Array.from({ length: 30 }, (_, i) => 1000 + i * 10);
    const s = ratingSummary(pts(ratings));
    expect(s.k).toBe(10);
    expect(s.change).toBe(100);
  });

  test('one game has no change yet, and no games means no summary', () => {
    expect(ratingSummary(pts([1500])).change).toBeNull();
    expect(ratingSummary([])).toBeNull();
  });

  test('wording', () => {
    expect(changeText(ratingSummary(pts([1500, 1534])))).toBe('+34 over the last 1 game');
    expect(changeText(ratingSummary(pts([1500, 1480, 1470])))).toBe('-30 over the last 2 games');
    expect(changeText(ratingSummary(pts([1500, 1500])))).toBe('0 over the last 1 game');
    expect(changeText(ratingSummary(pts([1500])))).toBe('Needs a few more games');
    expect(changeText(null)).toBe('Needs a few more games');
  });
});

describe('labels and choices', () => {
  const data = {
    default: 'blitz',
    categories: [{ key: 'bullet', label: 'Bullet', games: 2 }, { key: 'blitz', label: 'Blitz', games: 9 }],
  };

  test('the picked time control wins, then the default, then the first', () => {
    expect(chooseCategory(data, 'bullet').key).toBe('bullet');
    expect(chooseCategory(data, null).key).toBe('blitz');
    expect(chooseCategory(data, 'rapid').key).toBe('blitz');
    expect(chooseCategory({ categories: data.categories, default: null }, null).key).toBe('bullet');
    expect(chooseCategory({ categories: [], default: null }, null)).toBeNull();
    expect(chooseCategory(null, null)).toBeNull();
  });

  test('tab and date wording', () => {
    expect(tabLabel({ label: 'Blitz', games: 9 })).toBe('Blitz (9)');
    expect(dateSpan(pts([1500, 1510, 1520]))).toBe('Dec 1 to Dec 3');
    expect(dateSpan(pts([1500]))).toBe('');
    expect(dateSpan([{ rating: 1500 }, { rating: 1510 }])).toBe('');
  });

  test('dot tooltips', () => {
    expect(pointTitle({ date: '2026-12-03', opponent: 'rival', opponent_rating: 1480, rating: 1512, outcome: 'win' }))
      .toBe('2026-12-03 vs rival (1480): 1512 (win)');
    expect(pointTitle({ rating: 1500, outcome: 'loss' })).toBe('Unknown date: 1500 (loss)');
    expect(pointTitle({ date: '2026-12-03', opponent: 'rival', opponent_rating: null, rating: 1512, outcome: 'draw' }))
      .toBe('2026-12-03 vs rival: 1512 (draw)');
  });
});
