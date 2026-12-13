import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getWeekly } from '../api';
import { dayLetter, tzOffsetMinutes } from '../utils/dailyHelpers';
import {
  compareText, headlineText, rangeText, reviewText, solveCompareText, solveText, streakLine, weakLine, weekBars,
} from '../utils/weeklyHelpers';
import './Weekly.css';

function Stat({ label, value, note }) {
  return (
    <div className="wk-stat">
      <span className="wk-value">{value}</span>
      <span className="wk-label">{label}</span>
      {note ? <span className="wk-note">{note}</span> : null}
    </div>
  );
}

export default function Weekly() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    getWeekly(tzOffsetMinutes())
      .then((res) => { if (alive) setData(res.data); })
      .catch((err) => {
        if (!alive) return;
        setError((err.response && err.response.data && err.response.data.detail)
          || 'Could not load your weekly summary. Check your connection and try again.');
      });
    return () => { alive = false; };
  }, []);

  if (error) return <div className="wk"><div className="card wk-error">{error}</div></div>;
  if (!data) return <div className="wk"><p className="wk-loading">Loading your week...</p></div>;

  const { this_week: week, last_week: before } = data;
  const heights = weekBars(data.days, data.goal);

  return (
    <div className="wk">
      <h2>Your week</h2>
      <p className="wk-range">{rangeText(data.start, data.end)}</p>
      <p className="wk-headline">{headlineText(week)}</p>

      <div className="card wk-card">
        <div className="wk-bars" role="img" aria-label="Exercises done on each of the last 7 days">
          {data.days.map((d, i) => (
            <div key={d.day} className="wk-col">
              <div className="wk-track">
                <i className={d.met ? 'met' : ''} style={{ height: `${heights[i]}%` }} title={`${d.total} on ${d.day}`} />
              </div>
              <span className="wk-day">{dayLetter(d.day)}</span>
              <span className="wk-count">{d.total || ''}</span>
            </div>
          ))}
        </div>
        <p className="wk-legend">Green bars are days you reached your goal of {data.goal}.</p>
      </div>

      <div className="wk-grid">
        <Stat label="Exercises" value={week.total} note={compareText(week.total, before.total)} />
        <Stat label="Days practised" value={`${week.active_days} of 7`} note={compareText(week.active_days, before.active_days)} />
        <Stat label="Goal reached" value={`${week.goal_days} of 7`} note={compareText(week.goal_days, before.goal_days)} />
        <Stat label="Puzzles solved" value={solveText(week)} note={solveCompareText(week, before)} />
      </div>

      <div className="card wk-card">
        <h3>Streak</h3>
        <p>{streakLine(data)}</p>
      </div>

      <div className="card wk-card">
        <h3>Opening practice</h3>
        <p>{reviewText(data.openings)}</p>
        <Link className="btn btn-ghost" to="/openings">{data.openings.due > 0 ? 'Review now' : 'Open the trainer'}</Link>
      </div>

      <div className="card wk-card">
        <h3>Where to focus next</h3>
        {data.weak_openings.length ? (
          <>
            <ul className="wk-weak">
              {data.weak_openings.map((o) => <li key={`${o.color}-${o.name}`}>{weakLine(o)}</li>)}
            </ul>
            <Link className="btn btn-ghost" to="/my-openings">See all my openings</Link>
          </>
        ) : (
          <p>No weak openings flagged. Analyze more games to find them.</p>
        )}
      </div>
    </div>
  );
}
