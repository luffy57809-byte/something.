import React, { useCallback, useEffect, useRef, useState } from 'react';
import { getDailyGoal, saveDailyGoal } from '../api';
import {
  DAILY_EVENT, GOAL_CHOICES, tzOffsetMinutes, progressPercent, streakText, goalLine,
  nextStepText, dayLetter, barHeight, chipText,
} from '../utils/dailyHelpers';
import './DailyGoal.css';

export default function DailyGoal() {
  const [status, setStatus] = useState(null);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const box = useRef(null);

  const load = useCallback(async () => {
    try {
      const res = await getDailyGoal(tzOffsetMinutes());
      setStatus(res.data);
    } catch (e) {
      // the chip simply stays hidden if this cannot load
    }
  }, []);

  useEffect(() => {
    load();
    window.addEventListener(DAILY_EVENT, load);
    return () => window.removeEventListener(DAILY_EVENT, load);
  }, [load]);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (box.current && !box.current.contains(e.target)) setOpen(false);
    };
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const changeGoal = async (e) => {
    const goal = Number(e.target.value);
    setSaving(true);
    setError('');
    try {
      const res = await saveDailyGoal(goal, tzOffsetMinutes());
      setStatus(res.data);
    } catch (err) {
      setError((err.response && err.response.data && err.response.data.detail)
        || 'Could not save your goal. Try again.');
    } finally {
      setSaving(false);
    }
  };

  if (!status) return null;

  const choices = GOAL_CHOICES.includes(status.goal)
    ? GOAL_CHOICES
    : [...GOAL_CHOICES, status.goal].sort((a, b) => a - b);

  return (
    <div className="dg" ref={box}>
      <button
        type="button"
        className={`dg-chip ${status.done ? 'done' : ''}`}
        aria-expanded={open}
        aria-label={`Daily goal. ${goalLine(status)} ${streakText(status.streak)}.`}
        onClick={() => setOpen((o) => !o)}
      >
        <span aria-hidden="true">🔥</span> {status.streak} <span className="dg-sep">·</span> {chipText(status)}
      </button>

      {open && (
        <div className="dg-panel" role="dialog" aria-label="Daily goal">
          <h3>Today</h3>
          <div className="dg-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100}
            aria-valuenow={progressPercent(status)}>
            <i style={{ width: `${progressPercent(status)}%` }} />
          </div>
          <p className="dg-line">{goalLine(status)}</p>
          <p className="dg-muted">{nextStepText(status)}</p>
          <p className="dg-muted">
            {status.today.puzzles} puzzle{status.today.puzzles === 1 ? '' : 's'} and{' '}
            {status.today.openings} opening position{status.today.openings === 1 ? '' : 's'} so far.
          </p>

          <div className="dg-streak">
            <strong>{streakText(status.streak)}</strong>
            <span className="dg-muted">Best: {status.best_streak}</span>
          </div>

          <div className="dg-week" aria-hidden="true">
            {status.last7.map((d) => (
              <div key={d.day} className={`dg-day ${d.met ? 'met' : ''}`}>
                <div className="dg-bar"><i style={{ height: `${barHeight(d, status.goal)}%` }} /></div>
                <span>{dayLetter(d.day)}</span>
              </div>
            ))}
          </div>

          <label className="dg-goal" htmlFor="dg-goal-select">
            Daily goal
            <select id="dg-goal-select" value={status.goal} onChange={changeGoal} disabled={saving}>
              {choices.map((g) => <option key={g} value={g}>{g} exercises</option>)}
            </select>
          </label>
          <p className="dg-muted">Puzzles and opening practice both count. Days follow your own clock.</p>
          {error && <p className="dg-error" role="alert">{error}</p>}
        </div>
      )}
    </div>
  );
}
