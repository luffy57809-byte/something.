import React, { useEffect, useState } from 'react';
import './Holiday.css';

// The theme switches itself off after this date (end of winter)
const SEASON_END = new Date('2027-03-01T00:00:00');

function readPref() {
  try {
    return localStorage.getItem('holidayTheme');
  } catch {
    return null;
  }
}

export default function Holiday() {
  const [pref, setPref] = useState(readPref); // 'on', 'off', or null (on by default); the saved key keeps its old name so an earlier "off" still counts
  const inSeason = new Date() < SEASON_END;
  const active = inSeason && pref !== 'off';

  useEffect(() => {
    const root = document.documentElement;
    if (active) root.setAttribute('data-holiday', 'winter');
    else root.removeAttribute('data-holiday');
    return () => root.removeAttribute('data-holiday');
  }, [active]);

  const toggle = () => {
    const next = active ? 'off' : 'on';
    setPref(next);
    try {
      localStorage.setItem('holidayTheme', next);
    } catch {
      // storage can be unavailable; the switch still works for this visit
    }
  };

  if (!inSeason) return null;

  return (
    <>
      {active && <div className="holiday-snow" aria-hidden="true" />}
      <button
        type="button"
        className="holiday-toggle"
        onClick={toggle}
        aria-pressed={active}
        title={active ? 'Turn off the winter theme' : 'Turn on the winter theme'}
      >
        {active ? 'Winter theme: on' : 'Winter theme: off'}
      </button>
    </>
  );
}
