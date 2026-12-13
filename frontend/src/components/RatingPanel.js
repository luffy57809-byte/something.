import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { getRatings } from '../api';
import {
  chooseCategory, ratingChart, ratingSummary, changeText, dateSpan, pointTitle, tabLabel,
} from '../utils/ratingHelpers';
import './RatingPanel.css';

const OUTCOME_COLOR = { win: '#7fc98f', loss: '#f0766b', draw: '#e3c75a', unknown: '#a9b5a6' };

// Rating over time, read from the games you have already analyzed. One chart per time control.
export default function RatingPanel({ username, refreshKey }) {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(null);

  useEffect(() => {
    if (!username) return undefined;
    let alive = true;
    getRatings(username)
      .then((res) => { if (alive) setData(res.data); })
      .catch(() => { if (alive) setData(null); });
    return () => { alive = false; };
  }, [username, refreshKey]);

  const category = chooseCategory(data, picked);
  if (!username || !category) return null;

  const points = category.points;
  const summary = ratingSummary(points);
  const chart = points.length >= 2 ? ratingChart(points) : null;
  const span = dateSpan(points);

  return (
    <div className="card rating-card">
      <h2>Your rating</h2>

      {data.categories.length > 1 && (
        <div className="puzzle-tabs rating-tabs" role="tablist" aria-label="Time control">
          {data.categories.map((c) => (
            <button
              key={c.key}
              type="button"
              role="tab"
              aria-selected={c.key === category.key}
              className={`tab ${c.key === category.key ? 'active' : ''}`}
              onClick={() => setPicked(c.key)}
            >
              {tabLabel(c)}
            </button>
          ))}
        </div>
      )}

      <div className="rating-stats">
        <div className="rating-stat">
          <div className="rating-value">{summary.current}</div>
          <div className="rating-label">Current {category.label.toLowerCase()} rating</div>
        </div>
        <div className="rating-stat">
          <div className={`rating-value ${summary.change > 0 ? 'up' : summary.change < 0 ? 'down' : ''}`}>
            {summary.change == null ? '–' : `${summary.change > 0 ? '+' : ''}${summary.change}`}
          </div>
          <div className="rating-label">{changeText(summary)}</div>
        </div>
        <div className="rating-stat">
          <div className="rating-value">{summary.peak}</div>
          <div className="rating-label">Highest in these games</div>
        </div>
      </div>

      {chart ? (
        <>
          <svg className="rating-chart" viewBox="0 0 400 120" role="img"
               aria-label={`${category.label} rating over your analyzed games`}>
            <line x1="10" y1="10" x2="390" y2="10" stroke="#a9b5a6" strokeOpacity="0.3" strokeWidth="1" />
            <line x1="10" y1="110" x2="390" y2="110" stroke="#a9b5a6" strokeOpacity="0.3" strokeWidth="1" />
            <text x="12" y="8" fontSize="7" fill="#a9b5a6">{chart.hi}</text>
            <text x="12" y="119" fontSize="7" fill="#a9b5a6">{chart.lo}</text>
            <polyline points={chart.line} fill="none" stroke="#d3a548" strokeWidth="2" />
            {points.map((p, i) => (
              <circle
                key={p.game_id}
                cx={chart.xs[i]}
                cy={chart.ys[i]}
                r="4"
                fill={OUTCOME_COLOR[p.outcome] || OUTCOME_COLOR.unknown}
                stroke="#14271f"
                strokeWidth="1.5"
                style={{ cursor: 'pointer' }}
                onClick={() => navigate(`/game/${encodeURIComponent(p.game_id)}`)}
              >
                <title>{pointTitle(p)}</title>
              </circle>
            ))}
          </svg>
          <p className="rating-legend">
            {span ? `${span}. ` : ''}Green dots are wins, red are losses, yellow are draws. Click a dot to open that game.
          </p>
        </>
      ) : (
        <p className="hint-text">
          Analyze at least 2 {category.label.toLowerCase()} games to see how your rating changes.
        </p>
      )}
    </div>
  );
}
