// Wording for the weekly summary. No React in here, so it is easy to test.
import { barHeight } from './dailyHelpers';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// "Dec 6 to Dec 12" from two days written as 2026-12-06 and 2026-12-12
export function rangeText(start, end) {
  const one = (iso) => {
    const [, m, d] = iso.split('-').map(Number);
    return `${MONTHS[m - 1]} ${d}`;
  };
  return `${one(start)} to ${one(end)}`;
}

export function headlineText(week, days = 7) {
  if (!week || !week.total) return 'No practice yet this week. Even a few minutes counts.';
  return `${plural(week.total, 'exercise')} across ${week.active_days} of ${days} days.`;
}

// How this week compares with last week, for a count where more is better
export function compareText(current, previous) {
  if (current === previous) return current === 0 ? 'Nothing yet' : 'Same as last week';
  if (previous === 0) return 'Up from none last week';
  const diff = current - previous;
  return diff > 0 ? `${diff} more than last week` : `${-diff} fewer than last week`;
}

export function solveText(week) {
  if (!week || !week.puzzle_attempts) return 'No puzzles yet';
  return `${week.solve_pct}% (${week.puzzles_solved} of ${week.puzzle_attempts})`;
}

// Change in solve rate, in percentage points. Null when either week has no puzzles.
export function solveCompareText(current, previous) {
  if (!current || !previous || current.solve_pct == null || previous.solve_pct == null) return '';
  const diff = current.solve_pct - previous.solve_pct;
  if (diff === 0) return 'Same as last week';
  return diff > 0 ? `Up ${diff} points on last week` : `Down ${-diff} points on last week`;
}

export function reviewText(openings) {
  if (!openings || !openings.total) return 'No opening positions saved yet.';
  if (openings.due > 0) return `${plural(openings.due, 'position')} due for review now.`;
  return `All caught up. ${plural(openings.learned, 'position')} well learned.`;
}

export function weakLine(opening) {
  return `${opening.name} as ${opening.color}: ${opening.score}% in ${plural(opening.games, 'game')}`;
}

export function streakLine(summary) {
  if (!summary || !summary.streak) return summary && summary.best_streak
    ? `No streak right now. Best: ${summary.best_streak} days.` : 'No streak yet.';
  return `${plural(summary.streak, 'day')} in a row. Best: ${summary.best_streak}.`;
}

// Bar heights for the 7 days, tallest day filling the strip (so a quiet week still shows its shape)
export function weekBars(days, goal) {
  const top = Math.max(goal || 0, ...days.map((d) => d.total), 1);
  return days.map((d) => barHeight(d, top));
}
