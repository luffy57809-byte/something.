import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import ChessBoard from '../components/ChessBoard';
import { getOpeningExplorer } from '../api';
import {
  RATING_BANDS, MAX_PLY, MIN_GAMES, buildCourses, lineText, isOutOfBook, judgeMove,
  pickReply, feedbackFor, formatGames, hintSquares, accuracyPercent, topMove, resultsLabel,
} from '../utils/openingHelpers';
import './OpeningTrainer.css';

const REPLY_DELAY_MS = 650;
const NEW_STATS = { moves: 0, firstTry: 0, mistakes: 0 };

export default function OpeningTrainer() {
  const courses = useMemo(() => buildCourses(Chess), []);
  const [colorFilter, setColorFilter] = useState('all');
  const [band, setBand] = useState('club');
  const [course, setCourse] = useState(null);       // null shows the opening picker
  const [fen, setFen] = useState('start');
  const [lastMove, setLastMove] = useState(null);
  const [status, setStatus] = useState('idle');     // loading | your-turn | replying | stalled | done
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [table, setTable] = useState(null);
  const [hint, setHint] = useState(null);
  const [doneText, setDoneText] = useState('');
  const [openingName, setOpeningName] = useState('');
  const [stats, setStats] = useState(NEW_STATS);

  const gameRef = useRef(null);
  const dataRef = useRef(null);
  const runRef = useRef(0);       // changes whenever a session starts or ends, so old requests are ignored
  const timerRef = useRef(null);
  const triesRef = useRef(0);     // wrong tries (and hints) on the current position
  const colorRef = useRef('white');
  const bandRef = useRef('club');

  useEffect(() => () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
  }, []);

  const finish = useCallback((run, text) => {
    if (run !== runRef.current) return;
    setStatus('done');
    setHint(null);
    setDoneText(text);
  }, []);

  // Look up the current position, then either wait for the player or play the computer's reply
  const advance = useCallback(async (run) => {
    const game = gameRef.current;
    if (!game || run !== runRef.current) return;
    setError('');
    if (game.isGameOver() || game.history().length >= MAX_PLY) {
      finish(run, 'You reached the end of this line. Nicely done.');
      return;
    }
    setStatus('loading');
    setHint(null);

    let data;
    try {
      const res = await getOpeningExplorer(game.fen(), bandRef.current);
      data = res.data;
    } catch (err) {
      if (run !== runRef.current) return;
      setError((err.response && err.response.data && err.response.data.detail)
        || 'Could not load opening data. Check your connection and try again.');
      setStatus('stalled');
      return;
    }
    if (run !== runRef.current) return;

    dataRef.current = data;
    if (data.opening && data.opening.name) {
      setOpeningName(`${data.opening.eco ? data.opening.eco + ' ' : ''}${data.opening.name}`);
    }
    if (isOutOfBook(data)) {
      finish(run, `You have left the book. Fewer than ${MIN_GAMES} games reached this position, so there is nothing more to practise here.`);
      return;
    }

    const myTurn = game.turn() === colorRef.current.charAt(0);
    if (myTurn) {
      triesRef.current = 0;
      setStatus('your-turn');
      return;
    }

    const reply = pickReply(data);
    if (!reply) {
      finish(run, 'The opponent has no more book moves here.');
      return;
    }
    setStatus('replying');
    timerRef.current = setTimeout(() => {
      if (run !== runRef.current) return;
      try {
        const mv = game.move(reply.san);
        setFen(game.fen());
        setLastMove({ from: mv.from, to: mv.to });
      } catch (e) {
        finish(run, 'The opponent has no more book moves here.');
        return;
      }
      advance(run);
    }, REPLY_DELAY_MS);
  }, [finish]);

  const start = (c) => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    const run = runRef.current;
    gameRef.current = new Chess(c.fen);
    colorRef.current = c.color;
    bandRef.current = band;
    dataRef.current = null;
    triesRef.current = 0;
    setCourse(c);
    setFen(c.fen);
    setLastMove(null);
    setFeedback(null);
    setTable(null);
    setHint(null);
    setError('');
    setDoneText('');
    setOpeningName('');
    setStats(NEW_STATS);
    advance(run);
  };

  const backToList = () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    setCourse(null);
    setStatus('idle');
  };

  const showTable = (data, playedSan) => {
    setTable({
      played: playedSan,
      total: data.total,
      rows: data.moves.slice(0, 8),
    });
  };

  const handleDrop = (from, to) => {
    if (status !== 'your-turn') return false;
    const game = gameRef.current;
    const data = dataRef.current;
    let san;
    try {
      const probe = new Chess(game.fen());
      const mv = probe.move({ from, to, promotion: 'q' });
      if (!mv) return false;
      san = mv.san;
    } catch (e) {
      return false;
    }

    const color = colorRef.current;
    const verdict = judgeMove(data, san);
    setFeedback(feedbackFor(verdict, san, color));
    showTable(data, san);

    if (!verdict.accepted) {
      triesRef.current += 1;
      setStats((s) => ({ ...s, mistakes: s.mistakes + 1 }));
      return false;
    }

    const mv = game.move({ from, to, promotion: 'q' });
    setFen(game.fen());
    setLastMove({ from: mv.from, to: mv.to });
    const firstTry = triesRef.current === 0;
    setStats((s) => ({ ...s, moves: s.moves + 1, firstTry: s.firstTry + (firstTry ? 1 : 0) }));
    advance(runRef.current);
    return true;
  };

  const showHint = () => {
    const sq = hintSquares(topMove(dataRef.current), colorRef.current);
    if (!sq) return;
    triesRef.current += 1;
    setHint([{ startSquare: sq.from, endSquare: sq.to, color: '#d3a548' }]);
  };

  const shownCourses = courses.filter((c) => colorFilter === 'all' || c.color === colorFilter);

  // ---------- Picker ----------
  if (!course) {
    return (
      <div className="ot">
        <div className="trainer-header">
          <h1>Opening Trainer</h1>
          <p>
            Play the opening moves yourself. The computer answers the way real Lichess players do.
            Moves almost nobody plays are sent back with an explanation.
          </p>
        </div>

        <div className="card">
          <h2>Opponents</h2>
          <div className="seg" role="group" aria-label="Opponent rating">
            {RATING_BANDS.map((b) => (
              <button
                key={b.id}
                type="button"
                className={`seg-btn ${band === b.id ? 'active' : ''}`}
                aria-pressed={band === b.id}
                onClick={() => setBand(b.id)}
              >
                {b.label}
              </button>
            ))}
          </div>
        </div>

        <div className="puzzle-tabs" role="group" aria-label="Colour">
          {['all', 'white', 'black'].map((c) => (
            <button
              key={c}
              type="button"
              className={`tab ${colorFilter === c ? 'active' : ''}`}
              aria-pressed={colorFilter === c}
              onClick={() => setColorFilter(c)}
            >
              {c === 'all' ? 'All openings' : `Play ${c === 'white' ? 'White' : 'Black'}`}
            </button>
          ))}
        </div>

        <div className="ot-grid">
          {shownCourses.map((c) => (
            <button key={c.id} type="button" className="ot-course" onClick={() => start(c)}>
              <span className="ot-course-name">{c.name}</span>
              <span className="ot-course-side">You play {c.color === 'white' ? 'White' : 'Black'}</span>
              <span className="ot-course-line">{lineText(c.moves)}</span>
            </button>
          ))}
        </div>
        {shownCourses.length === 0 && <p className="hint-text">No openings to show.</p>}
      </div>
    );
  }

  // ---------- Training ----------
  const statusText = {
    loading: 'Looking up the position...',
    replying: 'Opponent is thinking...',
    'your-turn': 'Your move.',
    stalled: '',
    done: '',
  }[status];

  return (
    <div className="ot">
      <div className="trainer-header">
        <button type="button" className="btn btn-ghost ot-back" onClick={backToList}>
          All openings
        </button>
        <h1>{course.name}</h1>
        <p>
          You play {course.color === 'white' ? 'White' : 'Black'}
          {openingName ? ` · ${openingName}` : ''}
        </p>
      </div>

      <div className="puzzle-stats-bar">
        <span>First try: <strong>{stats.firstTry}/{stats.moves}</strong></span>
        <span>Sent back: <strong>{stats.mistakes}</strong></span>
      </div>

      <div className="ot-body">
        <div className="ot-board">
          <ChessBoard
            fen={fen}
            onDrop={handleDrop}
            draggable={status === 'your-turn'}
            orientation={course.color}
            arrows={hint}
            highlightMove={lastMove}
          />
        </div>

        <div className="ot-panel">
          {statusText && <p className="ot-status" aria-live="polite">{statusText}</p>}

          {error && (
            <div className="ot-note bad" role="alert">
              <p>{error}</p>
              <button type="button" className="btn btn-primary" onClick={() => advance(runRef.current)}>
                Try again
              </button>
            </div>
          )}

          {feedback && status !== 'done' && (
            <div className={`ot-note ${feedback.tone}`} aria-live="polite">{feedback.text}</div>
          )}

          {status === 'done' && (
            <div className="ot-note done">
              <p>{doneText}</p>
              <p>
                You played {stats.moves} book move{stats.moves === 1 ? '' : 's'}
                {stats.moves ? `, ${accuracyPercent(stats)}% on the first try` : ''}.
              </p>
              <div className="ot-actions">
                <button type="button" className="btn btn-primary" onClick={() => start(course)}>Play again</button>
                <button type="button" className="btn btn-ghost" onClick={backToList}>Choose another</button>
              </div>
            </div>
          )}

          {status === 'your-turn' && (
            <button type="button" className="btn btn-ghost" onClick={showHint}>
              Show hint
            </button>
          )}

          {table && (
            <div className="ot-table-wrap">
              <h3>What players chose</h3>
              <p className="hint-text">{formatGames(table.total)} games in this position</p>
              <table className="ot-table">
                <thead>
                  <tr><th>Move</th><th>Chosen</th><th>Games</th><th>Results</th></tr>
                </thead>
                <tbody>
                  {table.rows.map((r) => (
                    <tr key={r.san} className={r.san === table.played ? 'played' : ''}>
                      <td className="ot-san">{r.san}</td>
                      <td>
                        <div className="ot-bar" aria-hidden="true"><i style={{ width: `${Math.min(100, r.share)}%` }} /></div>
                        <span className="ot-pct">{r.share}%</span>
                      </td>
                      <td>{formatGames(r.games)}</td>
                      <td>
                        <div className="ot-result" role="img" aria-label={resultsLabel(r)}>
                          <i className="w" style={{ width: `${r.white}%` }} />
                          <i className="d" style={{ width: `${r.draws}%` }} />
                          <i className="b" style={{ width: `${r.black}%` }} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="hint-text">Results bar: White wins, draws, Black wins.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
