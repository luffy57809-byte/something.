"""Optional error tracking with Sentry.

Nothing happens unless the SENTRY_DSN environment variable is set, so the site runs exactly
as before without it. Request bodies are never sent, because login and signup bodies hold
passwords.
"""
import os


def init_monitoring(environ=None, sdk=None) -> bool:
    """Turn error tracking on if SENTRY_DSN is set. Returns True when it was turned on."""
    environ = os.environ if environ is None else environ
    dsn = (environ.get("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    if sdk is None:
        try:
            import sentry_sdk as sdk
        except ImportError:
            print("SENTRY_DSN is set but sentry-sdk is not installed, so error tracking is off.")
            return False
    try:
        sdk.init(
            dsn=dsn,
            environment=(environ.get("SENTRY_ENV") or "production").strip(),
            release=(environ.get("RENDER_GIT_COMMIT") or "").strip() or None,
            send_default_pii=False,
            max_request_body_size="never",
            traces_sample_rate=0.0,
        )
    except Exception as exc:                      # a bad DSN must never stop the site from starting
        print("Error tracking could not start: %s" % exc)
        return False
    return True
