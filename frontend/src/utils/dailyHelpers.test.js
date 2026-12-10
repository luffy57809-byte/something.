import {
  GOAL_CHOICES, tzOffsetMinutes, progressPercent, streakText, goalLine, nextStepText,
  dayLetter, barHeight, chipText,
} from './dailyHelpers';

const status = (over = {}) => ({
  goal: 10, done: false, streak: 0, best_streak: 0,
  today: { day: '2026-12-10', puzzles: 0, openings: 0, total: 0 },
  last7: [],
  ...over,
});

describe('daily goal text', () => {
  test('time zone offset has the sign the server expects', () => {
    expect(tzOffsetMinutes({ getTimezoneOffset: () => 300 })).toBe(-300);     // New York in winter
    expect(tzOffsetMinutes({ getTimezoneOffset: () => -540 })).toBe(540);     // Tokyo
    expect(tzOffsetMinutes({ getTimezoneOffset: () => 0 })).toBe(0);
  });

  test('progress bar', () => {
    expect(progressPercent(null)).toBe(0);
    expect(progressPercent(status())).toBe(0);
    expect(progressPercent(status({ today: { total: 3 } }))).toBe(30);
    expect(progressPercent(status({ today: { total: 25 } }))).toBe(100);
    expect(progressPercent(status({ done: true, goal: 30, today: { total: 12 } }))).toBe(100);
  });

  test('streak wording', () => {
    expect(streakText(0)).toBe('No streak yet');
    expect(streakText(1)).toBe('1-day streak');
    expect(streakText(12)).toBe('12-day streak');
  });

  test('the progress line', () => {
    expect(goalLine(status({ today: { total: 4 } }))).toBe('4 of 10 today.');
    expect(goalLine(status({ done: true, today: { total: 1 } }))).toBe('Goal reached. 1 exercise today.');
    expect(goalLine(status({ done: true, today: { total: 14 } }))).toBe('Goal reached. 14 exercises today.');
  });

  test('what to do next', () => {
    expect(nextStepText(status({ today: { total: 4 } }))).toBe('6 more exercises to start a streak.');
    expect(nextStepText(status({ streak: 3, today: { total: 9 } }))).toBe('1 more exercise to keep your streak.');
    expect(nextStepText(status({ done: true, streak: 3, today: { total: 10 } })))
      .toBe('Come back tomorrow to keep your streak going.');
  });

  test('weekday letters ignore the time zone', () => {
    expect(dayLetter('2026-12-10')).toBe('T');   // Thursday
    expect(dayLetter('2026-12-13')).toBe('S');   // Sunday
    expect(dayLetter('2027-01-01')).toBe('F');   // Friday
  });

  test('bar heights', () => {
    expect(barHeight({ total: 0 }, 10)).toBe(0);
    expect(barHeight({ total: 1 }, 100)).toBe(12);
    expect(barHeight({ total: 5 }, 10)).toBe(50);
    expect(barHeight({ total: 40 }, 10)).toBe(100);
  });

  test('the navbar chip', () => {
    expect(chipText(null)).toBe('');
    expect(chipText(status({ today: { total: 3 } }))).toBe('3/10');
    expect(chipText(status({ done: true, streak: 5, today: { total: 10 } }))).toBe('✓ 5');
  });

  test('goal choices are sensible', () => {
    expect(GOAL_CHOICES.includes(10)).toBe(true);
    expect(GOAL_CHOICES.every((g) => g >= 1 && g <= 100)).toBe(true);
  });
});
