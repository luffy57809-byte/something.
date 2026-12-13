import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import ChessBoard from '../components/ChessBoard';
import TrainerTabs from '../components/TrainerTabs';
import { getEndgameProbe, getEndgameProgress, saveEndgameResult } from '../api';
import {
  LESSONS, LEVELS, accuracyPercent, endText, feedbackFor, goalText, hintSquares, judgeMove,
  levelLessons, levelProgressText, mistakesText, pickReply, splitUci, toUci,
} from '../utils/endgameHelpers';
import './OpeningTrainer.css';
import './EndgameTrainer.css';

const REPLY_DELAY_MS = 650;
const NEW_STATS = { moves: 0, firstTry: 0, mistakes: 0 };

const errorText = (err) => {
  const detail = err.response && err.response.data && err.response.data.detail;
  return typeof detail === 'string' && detail
    ? detail : 'Could not load endgame data. Check your connection and try again.';
};

export default function EndgameTrainer() {
  const [view, setView] = useState('picker');       // picker | train
  const [lesson, setLesson] = useState(null);
  const [fen, setFen] = useState('start');
  const [lastMove, setLastMove] = useState(null);
  const [status, setStatus] = useState('idle');     // loading | your-turn | replying | stalled | done
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [hint, setHint] = useState(null);
  const [done, setDone] = useState(null);           // { ok, text } once the lesson has ended
  const [stats, setStats] = useState(NEW_STATS);
  const [moveCount, setMoveCount] = useState(0);
  const [progress, setProgress] = useState({});     // lesson id -> { completions, best_mistakes }

  const gameRef = useRef(null);
  const tbRef = useRef(null);
  const lessonRef = useRef(null);
  const runRef = useRef(0);          // changes whenever a lesson starts or ends, so old requests are ignored
  const timerRef = useRef(null);
  const triesRef = useRef(0);        // wrong tries (and hints) on the current position
  const movesRef = useRef(0);        // the player's moves so far
  const mistakesRef = useRef(0);
  const promotedRef = useRef(false);
  const retryRef = useRef(null);

  useEffect(() => () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
  }, []);

  const loadProgress = useCallback(async () => {
    try {
      const res = await getEndgameProgress();
      setProgress((res.data && res.data.lessons) || {});
    } catch (e) {
      // the list still works without the "done" marks
    }
  }, []);

  useEffect(() => {
    if (view === 'picker') loadProgress();
  }, [view, loadProgress]);

  // The lesson is over. Finished lessons are saved; a lesson that ran out of moves is not.
  const finish = useCallback((run, why, ok) => {
    if (run !== runRef.current) return;
    const current = lessonRef.current;
    setStatus('done');
    setHint(null);
    setDone({ ok, text: endText(current, why) });
    if (ok) {
      saveEndgameResult(current.id, mistakesRef.current)
        .then((res) => setProgress((p) => ({ ...p, [current.id]: res.data })))
        .catch(() => {});   // a failed save should never get in the way of practising
    }
  }, []);

  // Ask the tablebase about the current position, then wait for the player or play the reply
  const advance = useCallback(async (run) => {
    const game = gameRef.current;
    const current = lessonRef.current;
    if (!game || !current || run !== runRef.current) return;
    setError('');
    setStatus('loading');
    setHint(null);

    let tb;
    try {
      const res = await getEndgameProbe(game.fen());
      tb = res.data;
    } catch (err) {
      if (run !== runRef.current) return;
      retryRef.current = () => advance(run);
      setError(errorText(err));
      setStatus('stalled');
      return;
    }
    if (run !== runRef.current) return;
    tbRef.current = tb;

    if (tb.checkmate) { finish(run, 'mate', game.turn() !== current.color.charAt(0)); return; }
    if (tb.stalemate || tb.insufficient_material) { finish(run, 'drawn', current.goal === 'draw'); return; }
    if (promotedRef.current) { finish(run, 'promote', true); return; }
    if (current.until === 'hold' && movesRef.current >= current.holdMoves) { finish(run, 'hold', true); return; }
    if (current.goal === 'win' && movesRef.current >= current.maxMoves) { finish(run, 'outOfMoves', false); return; }

    if (game.turn() === current.color.charAt(0)) {
      triesRef.current = 0;
      setStatus('your-turn');
      return;
    }

    const reply = pickReply(tb);
    if (!reply) { finish(run, 'drawn', current.goal === 'draw'); return; }
    setStatus('replying');
    timerRef.current = setTimeout(() => {
      if (run !== runRef.current) return;
      try {
        const mv = game.move(splitUci(reply.uci));
        setFen(game.fen());
        setLastMove({ from: mv.from, to: mv.to });
      } catch (e) {
        finish(run, 'drawn', current.goal === 'draw');
        return;
      }
      advance(run);
    }, REPLY_DELAY_MS);
  }, [finish]);

  const start = (chosen) => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    const run = runRef.current;
    lessonRef.current = chosen;
    gameRef.current = new Chess(chosen.fen);
    tbRef.current = null;
    triesRef.current = 0;
    movesRef.current = 0;
    mistakesRef.current = 0;
    promotedRef.current = false;
    retryRef.current = () => advance(run);
    setView('train');
    setLesson(chosen);
    setFen(chosen.fen);
    setLastMove(null);
    setFeedback(null);
    setHint(null);
    setError('');
    setDone(null);
    setStats(NEW_STATS);
    setMoveCount(0);
    advance(run);
  };

  const backToList = () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    setView('picker');
    setLesson(null);
    setStatus('idle');
  };

  const handleDrop = (from, to) => {
    if (status !== 'your-turn') return false;
    const game = gameRef.current;
    const current = lessonRef.current;
    // A pawn reaching the last rank can become a queen, rook, bishop or knight. Queen first; a
    // different piece is only used when it is the one the position calls for.
    let tried = null;
    let verdict = null;
    let chosen = 'q';
    for (const piece of ['q', 'r', 'b', 'n']) {
      let attempt;
      try {
        attempt = new Chess(game.fen()).move({ from, to, promotion: piece });
      } catch (e) {
        return false;
      }
      if (!attempt) return false;
      const result = judgeMove(tbRef.current, toUci(attempt.from, attempt.to, attempt.promotion));
      if (!tried) { tried = attempt; verdict = result; chosen = piece; }
      if (result.accepted) { tried = attempt; verdict = result; chosen = piece; break; }
      if (!attempt.promotion) break;
    }
    if (!verdict.legal) return false;
    setFeedback(feedbackFor(verdict, tried.san, current.goal));

    if (!verdict.accepted) {
      triesRef.current += 1;
      mistakesRef.current += 1;
      setStats((s) => ({ ...s, mistakes: s.mistakes + 1 }));
      return false;
    }

    const firstTry = triesRef.current === 0;
    const mv = game.move({ from, to, promotion: chosen });
    setFen(game.fen());
    setLastMove({ from: mv.from, to: mv.to });
    movesRef.current += 1;
    setMoveCount(movesRef.current);
    if (mv.promotion) promotedRef.current = true;
    setStats((s) => ({ ...s, moves: s.moves + 1, firstTry: s.firstTry + (firstTry ? 1 : 0) }));
    advance(runRef.current);
    return true;
  };

  const showHint = () => {
    const sq = hintSquares(tbRef.current);
    if (!sq) return;
    triesRef.current += 1;
    setHint([{ startSquare: sq.from, endSquare: sq.to, color: '#d3a548' }]);
  };

  // ---------- Picker ----------
  if (view === 'picker') {
    return (
      <div className="ot">
        <TrainerTabs />
        <div className="trainer-header">
          <h1>Endgame Trainer</h1>
          <p>
            Play the endgame yourself. The computer defends (or attacks) perfectly, and every move you
            make is checked against the Lichess endgame tablebase. A move that spoils the result is sent back.
          </p>
        </div>

        {LEVELS.map((level) => (
          <section key={level}>
            <div className="eg-level">
              <h2>{level}</h2>
              <span>{levelProgressText(level, progress)}</span>
            </div>
            <div className="ot-grid">
              {levelLessons(level, LESSONS).map((l) => {
                const saved = progress[l.id];
                return (
                  <button
                    key={l.id}
                    type="button"
                    className={`ot-course eg-lesson ${saved ? 'done' : ''}`}
                    onClick={() => start(l)}
                  >
                    <span className="ot-course-name">{l.title}</span>
                    <span className="eg-lesson-goal">{goalText(l)}</span>
                    <span className="eg-lesson-blurb">{l.blurb}</span>
                    {saved && (
                      <span className="eg-badge">Done. {mistakesText(saved.best_mistakes)}</span>
                    )}
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    );
  }

  // ---------- Lesson ----------
  const sideName = lesson.color === 'white' ? 'White' : 'Black';
  const statusText = {
    loading: 'Checking the position...',
    replying: 'Opponent is thinking...',
    'your-turn': 'Your move.',
    stalled: '',
    done: '',
  }[status];
  const moveLimit = lesson.until === 'hold' ? lesson.holdMoves : lesson.maxMoves;

  return (
    <div className="ot">
      <div className="trainer-header">
        <button type="button" className="btn btn-ghost ot-back" onClick={backToList}>
          All endgames
        </button>
        <h1>{lesson.title}</h1>
        <p>{goalText(lesson)} · You play {sideName}</p>
        <p className="eg-tip">{lesson.tip}</p>
      </div>

      <div className="puzzle-stats-bar">
        <span>Move: <strong>{Math.min(moveCount + (status === 'done' ? 0 : 1), moveLimit)} of {moveLimit}</strong></span>
        <span>First try: <strong>{stats.firstTry}/{stats.moves}</strong></span>
        <span>Sent back: <strong>{stats.mistakes}</strong></span>
      </div>

      <div className="ot-body">
        <div className="ot-board">
          <ChessBoard
            fen={fen}
            onDrop={handleDrop}
            draggable={status === 'your-turn'}
            orientation={lesson.color}
            arrows={hint}
            highlightMove={lastMove}
          />
        </div>

        <div className="ot-panel">
          {statusText && <p className="ot-status" aria-live="polite">{statusText}</p>}

          {error && (
            <div className="ot-note bad" role="alert">
              <p>{error}</p>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => retryRef.current && retryRef.current()}
              >
                Try again
              </button>
            </div>
          )}

          {feedback && status !== 'done' && (
            <div className={`ot-note ${feedback.tone}`} aria-live="polite">{feedback.text}</div>
          )}

          {status === 'done' && done && (
            <div className={`ot-note done ${done.ok ? '' : 'eg-failed'}`} aria-live="polite">
              <p>{done.text}</p>
              <p>
                You played {stats.moves} move{stats.moves === 1 ? '' : 's'}
                {stats.moves ? `, ${accuracyPercent(stats)}% on the first try` : ''}
                {stats.mistakes ? `, ${stats.mistakes} sent back` : ''}.
              </p>
              <div className="ot-actions">
                <button type="button" className="btn btn-primary" onClick={() => start(lesson)}>Play again</button>
                <button type="button" className="btn btn-ghost" onClick={backToList}>Choose another</button>
              </div>
            </div>
          )}

          {status === 'your-turn' && (
            <div className="ot-actions">
              <button type="button" className="btn btn-ghost" onClick={showHint}>Show hint</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
