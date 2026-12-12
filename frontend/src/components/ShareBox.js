import React, { useEffect, useRef, useState } from 'react';
import { getShareStatus, shareGame, stopSharing } from '../api';
import { shareErrorText, shareUrl } from '../utils/shareHelpers';
import './ShareBox.css';

export default function ShareBox({ gameId }) {
  const [token, setToken] = useState(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const input = useRef(null);

  useEffect(() => {
    let alive = true;
    setReady(false);
    setToken(null);
    setNote('');
    getShareStatus(gameId)
      .then((res) => { if (alive) setToken(res.data.token || null); })
      .catch(() => {})
      .finally(() => { if (alive) setReady(true); });
    return () => { alive = false; };
  }, [gameId]);

  const start = async () => {
    setBusy(true);
    setNote('');
    try {
      const res = await shareGame(gameId);
      setToken(res.data.token);
    } catch (e) {
      setNote(shareErrorText(e, 'Could not make a link. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const stop = async () => {
    setBusy(true);
    setNote('');
    try {
      await stopSharing(token);
      setToken(null);
      setNote('Sharing is off. The old link no longer works.');
    } catch (e) {
      setNote(shareErrorText(e, 'Could not stop sharing. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    const url = shareUrl(window.location.origin, token);
    try {
      await navigator.clipboard.writeText(url);
      setNote('Link copied.');
    } catch {
      if (input.current) input.current.select();
      setNote('Press Ctrl+C to copy the link.');
    }
  };

  if (!ready) return null;

  return (
    <div className="share-box">
      {token ? (
        <>
          <div className="share-row">
            <input
              ref={input}
              className="share-link"
              readOnly
              aria-label="Share link"
              value={shareUrl(window.location.origin, token)}
              onFocus={(e) => e.target.select()}
            />
            <button type="button" className="btn btn-primary" onClick={copy}>Copy link</button>
            <button type="button" className="btn btn-ghost" onClick={stop} disabled={busy}>Stop sharing</button>
          </div>
          <p className="share-hint">Anyone with this link can view this analysis, no account needed.</p>
        </>
      ) : (
        <div className="share-row">
          <button type="button" className="btn btn-ghost" onClick={start} disabled={busy}>
            {busy ? 'Making link...' : 'Share this game'}
          </button>
          <span className="share-hint">Makes a link anyone can open, no account needed.</span>
        </div>
      )}
      {note && <p className="share-note" role="status">{note}</p>}
    </div>
  );
}
