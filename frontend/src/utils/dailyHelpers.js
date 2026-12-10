// Wording and maths for the daily goal. No React in here, so it is easy to test.

export const DAILY_EVENT = 'daily-goal-changed';   // fired after a puzzle or opening position is saved
export const GOAL_CHOICES = [5, 10, 20, 30];

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// Minutes the browser's clock is ahead of UTC (New York in winter: -300)
export function tzOffsetMinutes(date = new Date()) {
  return 0 - date.getTimezoneOffset();
}

export function progressPercent(status) {
  if (!status) return 0;
  if (status.done) return 100;
  if (!status.goal) return 0;
  return Math.min(100, Math.round((100 * status.today.total) / status.goal));
}

export function streakText(days) {
  if (!days) return 'No streak yet';
  return `${days}-day streak`;
}

export function goalLine(status) {
  const { total } = status.today;
  if (status.done) return `Goal reached. ${plural(total, 'exercise')} today.`;
  return `${total} of ${status.goal} today.`;
}

export function nextStepText(status) {
  if (status.done) return 'Come back tomorrow to keep your streak going.';
  const left = Math.max(status.goal - status.today.total, 0);
  const what = status.streak > 0 ? 'to keep your streak' : 'to start a streak';
  return `${left} more ${left === 1 ? 'exercise' : 'exercises'} ${what}.`;
}

// "M", "T"... for a day written as 2026-12-09, without any time zone surprises
export function dayLetter(isoDay) {
  const [y, m, d] = isoDay.split('-').map(Number);
  return 'SMTWTFS'[new Date(y, m - 1, d).getDay()];
}

// Height of a bar in the 7 day strip, as a percentage of the goal (at least a sliver if anything was done)
export function barHeight(day, goal) {
  if (!day.total) return 0;
  return Math.max(12, Math.min(100, Math.round((100 * day.total) / Math.max(goal, 1))));
}

export function chipText(status) {
  if (!status) return '';
  return status.done ? `✓ ${status.streak}` : `${status.today.total}/${status.goal}`;
}
