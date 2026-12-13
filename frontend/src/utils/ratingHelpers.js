// Numbers and wording for the rating chart. No React in here, so it is easy to test.
import { rangeText } from './weeklyHelpers';

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// The time control to show: the one picked, else the server's choice, else the first one
export function chooseCategory(data, selected) {
  const list = (data && data.categories) || [];
  if (!list.length) return null;
  return list.find((c) => c.key === selected)
    || list.find((c) => c.key === data.default)
    || list[0];
}

// Positions for the chart (SVG coordinates), with the range rounded out to tidy numbers
export function ratingChart(points, width = 400, height = 120, pad = 10) {
  const n = points.length;
  const ratings = points.map((p) => p.rating);
  const lo = Math.floor((Math.min(...ratings) - 10) / 50) * 50;
  const hi = Math.ceil((Math.max(...ratings) + 10) / 50) * 50;
  const xs = points.map((_, i) => (n === 1 ? width / 2 : pad + (i / (n - 1)) * (width - 2 * pad)));
  const ys = ratings.map((r) => pad + (1 - (r - lo) / (hi - lo)) * (height - 2 * pad));
  const line = xs.map((x, i) => `${x.toFixed(1)},${ys[i].toFixed(1)}`).join(' ');
  return { xs, ys, lo, hi, line };
}

// Current, best, and the change over the last (up to) 10 games
export function ratingSummary(points) {
  const n = points.length;
  if (!n) return null;
  const current = points[n - 1].rating;
  const peak = Math.max(...points.map((p) => p.rating));
  const k = Math.min(10, n - 1);
  return { current, peak, k, change: k ? current - points[n - 1 - k].rating : null, games: n };
}

export function changeText(summary) {
  if (!summary || summary.change == null) return 'Needs a few more games';
  const sign = summary.change > 0 ? '+' : '';
  return `${sign}${summary.change} over the last ${plural(summary.k, 'game')}`;
}

export function dateSpan(points) {
  const dated = points.filter((p) => p.date);
  if (dated.length < 2) return '';
  return rangeText(dated[0].date, dated[dated.length - 1].date);
}

export function pointTitle(point) {
  const against = point.opponent
    ? ` vs ${point.opponent}${point.opponent_rating ? ` (${point.opponent_rating})` : ''}`
    : '';
  return `${point.date || 'Unknown date'}${against}: ${point.rating} (${point.outcome})`;
}

export function tabLabel(category) {
  return `${category.label} (${category.games})`;
}
