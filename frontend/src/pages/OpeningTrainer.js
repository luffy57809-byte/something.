import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Chess } from 'chess.js';
import ChessBoard from '../components/ChessBoard';
import TrainerTabs from '../components/TrainerTabs';
import { getOpeningExplorer, getOpeningReviews, recordOpeningReview } from '../api';
import {
  RATING_BANDS, MAX_PLY, MIN_GAMES, LEAVE_BOOK_RETRIES, leaveBookText, REVIEW_BATCH, buildCourses, lineText, isOutOfBook, judgeMove,
  pickReply, feedbackFor, formatGames, hintSquares, accuracyPercent, topMove, resultsLabel,
  reviewCountText, reviewSummaryText, parseTrainParams,
} from '../utils/openingHelpers';
import './OpeningTrainer.css';

const REPLY_DELAY_MS = 650;
const NEW_STATS = { moves: 0, firstTry: 0, mistakes: 0 };
const NEW_REVIEW = { done: 0, firstTry: 0 };

const errorText = (err) => (err.response && err.response.data && err.response.data.detail)
  || 'Could not load opening data. Check your connection and try again.';

export default function OpeningTrainer() {
  const courses = useMemo(() => buildCourses(Chess), []);
  const location = useLocation();
  const [view, setView] = useState('picker');       // picker | train | review
  const [colorFilter, setColorFilter] = useState('all');
  const [band, setBand] = useState('club');
  const [course, setCourse] = useState(null);
  const [boardColor, setBoardColor] = useState('white');
  const [fen, setFen] = useState('start');
  const [lastMove, setLastMove] = useState(null);
  const [status, setStatus] = useState('idle');     // loading | your-turn | replying | solved | stalled | done
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [table, setTable] = useState(null);
  const [hint, setHint] = useState(null);
  const [doneText, setDoneText] = useState('');
  const [openingName, setOpeningName] = useState('');
  const [stats, setStats] = useState(NEW_STATS);
  const [saved, setSaved] = useState(0);            // positions sent to the review schedule this session
  const [reviewInfo, setReviewInfo] = useState(null);
  const [reviewStats, setReviewStats] = useState(NEW_REVIEW);
  const [cardIndex, setCardIndex] = useState(0);
  const [cardCount, setCardCount] = useState(0);
  const [cardLine, setCardLine] = useState('');

  const gameRef = useRef(null);
  const dataRef = useRef(null);
  const runRef = useRef(0);        // changes whenever a session starts or ends, so old requests are ignored
  const timerRef = useRef(null);
  const leaveRef = useRef(0);      // moves taken back on this position because they left the book
  const triesRef = useRef(0);      // wrong tries (and hints) on the current position
  const recordedRef = useRef(false); // the first try at this position has been sent to the server
  const colorRef = useRef('white');
  const bandRef = useRef('club');
  const retryRef = useRef(null);
  const cardsRef = useRef([]);

  useEffect(() => () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
  }, []);

  const loadReviewInfo = useCallback(async () => {
    try {
      const res = await getOpeningReviews(0);
      setReviewInfo(res.data);
    } catch (e) {
      setReviewInfo(null);
    }
  }, []);

  useEffect(() => {
    if (view === 'picker') loadReviewInfo();
  }, [view, loadReviewInfo]);

  // ---------- training: play a line against real players' replies ----------

  const finish = useCallback((run, text) => {
    if (run !== runRef.current) return;
    setStatus('done');
    setHint(null);
    setDoneText(text);
  }, []);

  // Look up the current position, then either wait for the player or play the computer's reply
  // `mine` is set right after the player's own move: { data: the position before it, firstTry }
  const advance = useCallback(async (run, mine) => {
    const game = gameRef.current;
    if (!game || run !== runRef.current) return;
    setError('');
    const countMove = () => {
      if (mine) setStats((s) => ({ ...s, moves: s.moves + 1, firstTry: s.firstTry + (mine.firstTry ? 1 : 0) }));
    };
    if (game.isGameOver() || game.history().length >= MAX_PLY) {
      countMove();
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
      retryRef.current = () => advance(run, mine);
      setError(errorText(err));
      setStatus('stalled');
      return;
    }
    if (run !== runRef.current) return;

    dataRef.current = data;
    if (data.opening && data.opening.name) {
      setOpeningName(`${data.opening.eco ? data.opening.eco + ' ' : ''}${data.opening.name}`);
    }
    if (isOutOfBook(data)) {
      if (mine && leaveRef.current < LEAVE_BOOK_RETRIES) {
        // the player's own move left the book: take it back and let them choose again
        leaveRef.current += 1;
        triesRef.current += 1;
        const played = game.undo();
        dataRef.current = mine.data;
        setFen(game.fen());
        setLastMove(null);
        setHint(null);
        setStats((s) => ({ ...s, mistakes: s.mistakes + 1 }));
        setFeedback({ tone: 'bad', text: leaveBookText(played ? played.san : 'that move') });
        setStatus('your-turn');
        return;
      }
      countMove();
      finish(run, mine
        ? `You have left the book. Fewer than ${MIN_GAMES} games reached this position, so there is nothing more to practise here. Press Play again to try another path.`
        : `This line runs out of book here. Fewer than ${MIN_GAMES} games reached this position. Press Play again to try another path.`);
      return;
    }
    countMove();

    const myTurn = game.turn() === colorRef.current.charAt(0);
    if (myTurn) {
      leaveRef.current = 0;
      triesRef.current = 0;
      recordedRef.current = false;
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
    leaveRef.current = 0;
    triesRef.current = 0;
    recordedRef.current = false;
    retryRef.current = () => advance(run);
    setView('train');
    setCourse(c);
    setBoardColor(c.color);
    setFen(c.fen);
    setLastMove(null);
    setFeedback(null);
    setTable(null);
    setHint(null);
    setError('');
    setDoneText('');
    setOpeningName('');
    setStats(NEW_STATS);
    setSaved(0);
    advance(run);
  };

  // A link from "My Openings" (/openings?color=white&moves=e4,e5&name=...) starts that line right away
  useEffect(() => {
    const wanted = parseTrainParams(location.search);
    if (!wanted) return;
    const [custom] = buildCourses(Chess, [{ id: 'custom', name: wanted.name, color: wanted.color, moves: wanted.moves }]);
    if (custom) start(custom);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---------- review: positions that are due, one at a time ----------

  const finishReview = useCallback((run, text) => {
    if (run !== runRef.current) return;
    setStatus('done');
    setHint(null);
    setDoneText(text);
    loadReviewInfo();
  }, [loadReviewInfo]);

  const loadCard = useCallback(async (run, index) => {
    const card = cardsRef.current[index];
    if (!card || run !== runRef.current) return;

    const skip = () => {
      if (index + 1 >= cardsRef.current.length) finishReview(run, 'Review finished.');
      else loadCard(run, index + 1);
    };

    try {
      gameRef.current = new Chess(card.fen);
    } catch (e) {
      skip();
      return;
    }
    colorRef.current = card.color;
    dataRef.current = null;
    triesRef.current = 0;
    recordedRef.current = false;
    setBoardColor(card.color);
    setCardIndex(index);
    setCardLine(card.line || '');
    setFen(card.fen);
    setLastMove(null);
    setFeedback(null);
    setTable(null);
    setHint(null);
    setError('');
    setStatus('loading');

    let data;
    try {
      const res = await getOpeningExplorer(card.fen, bandRef.current);
      data = res.data;
    } catch (err) {
      if (run !== runRef.current) return;
      retryRef.current = () => loadCard(run, index);
      setError(errorText(err));
      setStatus('stalled');
      return;
    }
    if (run !== runRef.current) return;

    dataRef.current = data;
    if (isOutOfBook(data)) {   // nothing to judge a move against, so leave this one for later
      skip();
      return;
    }
    setStatus('your-turn');
  }, [finishReview]);

  const startReview = async () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    const run = runRef.current;
    bandRef.current = band;
    retryRef.current = startReview;
    setView('review');
    setStatus('loading');
    setError('');
    setFeedback(null);
    setTable(null);
    setHint(null);
    setDoneText('');
    setLastMove(null);
    setStats(NEW_STATS);
    setReviewStats(NEW_REVIEW);
    setCardIndex(0);
    setCardCount(0);
    setCardLine('');

    let cards;
    try {
      const res = await getOpeningReviews(REVIEW_BATCH);
      cards = res.data.cards || [];
    } catch (err) {
      if (run !== runRef.current) return;
      setError(errorText(err));
      setStatus('stalled');
      return;
    }
    if (run !== runRef.current) return;

    cardsRef.current = cards;
    setCardCount(cards.length);
    if (!cards.length) {
      finishReview(run, 'Nothing is due right now.');
      return;
    }
    loadCard(run, 0);
  };

  const nextCard = () => {
    const run = runRef.current;
    if (cardIndex + 1 >= cardsRef.current.length) finishReview(run, 'Review finished.');
    else loadCard(run, cardIndex + 1);
  };

  // ---------- shared ----------

  const backToList = () => {
    runRef.current += 1;
    clearTimeout(timerRef.current);
    setView('picker');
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

  // Tell the server how the FIRST try at this position went (once per position)
  const recordOnce = (correct) => {
    if (recordedRef.current) return;
    recordedRef.current = true;
    const game = gameRef.current;
    const line = view === 'review' ? cardLine : lineText([...course.moves, ...game.history()]);
    recordOpeningReview(game.fen(), correct, line)
      .then(() => setSaved((n) => n + 1))
      .catch(() => {});   // a failed save should never get in the way of practising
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
      recordOnce(false);
      return false;
    }

    const firstTry = triesRef.current === 0;
    recordOnce(firstTry);
    const mv = game.move({ from, to, promotion: 'q' });
    setFen(game.fen());
    setLastMove({ from: mv.from, to: mv.to });

    if (view === 'review') {
      setReviewStats((s) => ({ done: s.done + 1, firstTry: s.firstTry + (firstTry ? 1 : 0) }));
      setStatus('solved');
      return true;
    }
    advance(runRef.current, { data, firstTry });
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
  if (view === 'picker') {
    const due = reviewInfo ? reviewInfo.due : 0;
    return (
      <div className="ot">
        <TrainerTabs />
        <div className="trainer-header">
          <h1>Opening Trainer</h1>
          <p>
            Play the opening moves yourself. The computer answers the way real Lichess players do.
            Moves almost nobody plays are sent back with an explanation.
          </p>
        </div>

        <div className="card ot-review">
          <h2>Review</h2>
          <p>{reviewInfo ? reviewCountText(reviewInfo) : 'Checking your review schedule...'}</p>
          <button type="button" className="btn btn-primary" disabled={due === 0} onClick={startReview}>
            {due > 0 ? `Review ${Math.min(due, REVIEW_BATCH)} now` : 'Nothing to review'}
          </button>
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

  // ---------- Training and review ----------
  const inReview = view === 'review';
  const sideName = boardColor === 'white' ? 'White' : 'Black';
  const statusText = {
    loading: inReview ? 'Loading...' : 'Looking up the position...',
    replying: 'Opponent is thinking...',
    'your-turn': inReview ? 'Find the move.' : 'Your move.',
    solved: 'Correct.',
    stalled: '',
    done: '',
  }[status];
  const lastCard = cardIndex + 1 >= cardCount;

  return (
    <div className="ot">
      <div className="trainer-header">
        <button type="button" className="btn btn-ghost ot-back" onClick={backToList}>
          All openings
        </button>
        <h1>{inReview ? 'Review' : course.name}</h1>
        <p>
          {inReview && cardCount > 0 ? `Position ${Math.min(cardIndex + 1, cardCount)} of ${cardCount} · ` : ''}
          You play {sideName}
          {!inReview && openingName ? ` · ${openingName}` : ''}
        </p>
        {inReview && cardLine && <p className="ot-line">Position: {cardLine}</p>}
      </div>

      <div className="puzzle-stats-bar">
        <span>
          First try: <strong>
            {inReview ? `${reviewStats.firstTry}/${reviewStats.done}` : `${stats.firstTry}/${stats.moves}`}
          </strong>
        </span>
        <span>Sent back: <strong>{stats.mistakes}</strong></span>
      </div>

      <div className="ot-body">
        <div className="ot-board">
          <ChessBoard
            fen={fen}
            onDrop={handleDrop}
            draggable={status === 'your-turn'}
            orientation={boardColor}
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

          {status === 'done' && (
            <div className="ot-note done">
              <p>{doneText}</p>
              {inReview ? (
                <p>{reviewSummaryText(reviewStats)}</p>
              ) : (
                <p>
                  You played {stats.moves} book move{stats.moves === 1 ? '' : 's'}
                  {stats.moves ? `, ${accuracyPercent(stats)}% on the first try` : ''}.
                  {saved > 0 ? ` ${saved} position${saved === 1 ? '' : 's'} added to your review schedule.` : ''}
                </p>
              )}
              <div className="ot-actions">
                {!inReview && (
                  <button type="button" className="btn btn-primary" onClick={() => start(course)}>Play again</button>
                )}
                {inReview && reviewInfo && reviewInfo.due > 0 && (
                  <button type="button" className="btn btn-primary" onClick={startReview}>Review more</button>
                )}
                <button type="button" className="btn btn-ghost" onClick={backToList}>
                  {inReview ? 'Back to openings' : 'Choose another'}
                </button>
              </div>
            </div>
          )}

          {status === 'solved' && (
            <button type="button" className="btn btn-primary" onClick={nextCard}>
              {lastCard ? 'Finish review' : 'Next position'}
            </button>
          )}

          {status === 'your-turn' && (
            <div className="ot-actions">
              <button type="button" className="btn btn-ghost" onClick={showHint}>
                Show hint
              </button>
              {inReview && (
                <button type="button" className="btn btn-ghost" onClick={nextCard}>
                  Skip
                </button>
              )}
            </div>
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
