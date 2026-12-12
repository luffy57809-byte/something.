// Small helpers for share links. No React in here so they are easy to test.

const TOKEN = /^[A-Za-z0-9_-]{16,64}$/;

export function looksLikeToken(token) {
  return typeof token === 'string' && TOKEN.test(token);
}

// The address a friend opens, e.g. https://site.com/shared/abc...
export function shareUrl(origin, token) {
  return `${String(origin || '').replace(/\/+$/, '')}/shared/${token}`;
}

// The message the server sent, or a plain fallback if there is none
export function shareErrorText(error, fallback) {
  const detail = error && error.response && error.response.data && error.response.data.detail;
  return typeof detail === 'string' && detail ? detail : fallback;
}

// Title for the browser tab on a shared page
export function sharedTitle(report) {
  if (!report || !report.white || !report.black) return 'Shared game | Chesslytic';
  return `${report.white} vs ${report.black} | Chesslytic`;
}
