import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getUserOpenings } from '../api';
import { recordText, reportSummaryText, slipText, trainLink } from '../utils/openingHelpers';
import './OpeningReport.css';

const savedName = () => {
  try {
    return localStorage.getItem('chessUsername') || '';
  } catch (e) {
    return '';
  }
};

function OpeningRow({ row }) {
  const n = row.games;
  const slip = slipText(row);
  return (
    <li className={`or-row ${row.weak ? 'weak' : ''}`}>
      <div className="or-main">
        <span className="or-name">{row.name}</span>
        {row.weak && <span className="or-badge">Needs work</span>}
        <span className="or-meta">{n} game{n === 1 ? '' : 's'} · {recordText(row)}</span>
        {slip && <span className="or-slip">{slip}</span>}
      </div>
      <div className="or-side">
        <div className="or-score">{row.score}%</div>
        <div className="or-bar" role="img" aria-label={`${recordText(row)}`}>
          <i className="w" style={{ width: `${(100 * row.wins) / n}%` }} />
          <i className="d" style={{ width: `${(100 * row.draws) / n}%` }} />
          <i className="l" style={{ width: `${(100 * row.losses) / n}%` }} />
        </div>
        <Link className="btn btn-ghost" to={trainLink(row)}>Train this</Link>
      </div>
    </li>
  );
}

export default function OpeningReport() {
  const [name, setName] = useState(savedName());
  const [input, setInput] = useState(savedName());
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async (username) => {
    if (!username) return;
    setLoading(true);
    setError('');
    try {
      const res = await getUserOpenings(username);
      setReport(res.data);
    } catch (err) {
      setReport(null);
      setError((err.response && err.response.data && err.response.data.detail)
        || 'Could not load your openings. Check your connection and try again.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(name);
  }, [name, load]);

  const submit = (e) => {
    e.preventDefault();
    const next = input.trim();
    if (!next) return;
    try {
      localStorage.setItem('chessUsername', next);
    } catch (err) {
      // not saved, that is fine
    }
    if (next === name) load(next);
    else setName(next);
  };

  const rows = report ? report.openings : [];
  const sections = [
    { color: 'white', title: 'As White' },
    { color: 'black', title: 'As Black' },
  ];

  return (
    <div className="or">
      <div className="trainer-header">
        <h1>My Openings</h1>
        <p>The openings you actually play, how they score, and where early mistakes show up.</p>
      </div>

      <form className="card or-form" onSubmit={submit}>
        <label htmlFor="or-user">Your Chess.com or Lichess username</label>
        <div className="or-form-row">
          <input
            id="or-user"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="username"
            autoCapitalize="none"
            autoCorrect="off"
          />
          <button type="submit" className="btn btn-primary" disabled={loading || !input.trim()}>
            {loading ? 'Loading...' : 'Show'}
          </button>
        </div>
      </form>

      {error && <div className="card or-error" role="alert">{error}</div>}

      {report && (
        <>
          <p className="or-summary">{reportSummaryText(report)}</p>
          {sections.map((sec) => {
            const list = rows.filter((r) => r.color === sec.color);
            if (!list.length) return null;
            return (
              <section key={sec.color} className="card">
                <h2>{sec.title}</h2>
                <ul className="or-list">
                  {list.map((r) => <OpeningRow key={`${r.color}-${r.name}`} row={r} />)}
                </ul>
              </section>
            );
          })}
          {report.games > 0 && (
            <p className="hint-text">
              Only the first 10 moves of each game count, and only games you have analyzed on the Dashboard.
              Score is wins plus half of draws.
            </p>
          )}
        </>
      )}

      {!name && !report && !error && (
        <p className="hint-text">Enter a username above to see your openings.</p>
      )}
    </div>
  );
}
