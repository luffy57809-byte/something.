"""Startup security settings: the JWT signing key and the allowed CORS origins.

Both functions take the environment as an argument so they are easy to test.
"""
import logging
import secrets
from typing import Mapping, Optional, Tuple

log = logging.getLogger("chesslytic.security")

# The value that used to be the fallback. It is public (it was in the repository),
# so it must never be used to sign anything.
LEGACY_PUBLIC_SECRET = "change-this-in-production-please"

# Always allowed once CORS is locked down, so local development keeps working
DEV_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]


def load_secret_key(env: Mapping[str, str]) -> Tuple[str, bool]:
    """Return (secret, generated).

    Uses JWT_SECRET when it is set to something real. Otherwise it makes a random
    secret for this run. That is secure, but every login token stops working when
    the server restarts, and it does not work with more than one server process,
    so set JWT_SECRET on the host.
    """
    value = (env.get("JWT_SECRET") or "").strip()
    if value and value != LEGACY_PUBLIC_SECRET:
        return value, False
    if value == LEGACY_PUBLIC_SECRET:
        log.warning("JWT_SECRET is set to the old public placeholder. Ignoring it. "
                    "Set JWT_SECRET to a long random value.")
    else:
        log.warning("JWT_SECRET is not set. Using a random key for this run, so users "
                    "are logged out whenever the server restarts. "
                    "Set JWT_SECRET to a long random value.")
    return secrets.token_urlsafe(48), True


def _clean(origin: str) -> str:
    return origin.strip().rstrip("/")


def cors_settings(env: Mapping[str, str]) -> Tuple[list, Optional[str]]:
    """Return (allowed_origins, origin_regex).

    CORS_ORIGINS is a comma separated list of the frontend addresses, for example
    https://chesslytic15.vercel.app,https://chesscoach-umber.vercel.app
    When it is not set the API stays open to every site (the old behaviour).
    CORS_ORIGIN_REGEX optionally also allows a pattern, such as Vercel preview URLs.
    """
    raw = (env.get("CORS_ORIGINS") or "").strip()
    regex = (env.get("CORS_ORIGIN_REGEX") or "").strip() or None
    if not raw:
        log.warning("CORS_ORIGINS is not set, so any website can call this API. "
                    "Set it to your frontend address(es) to lock it down.")
        return ["*"], None

    origins = [_clean(o) for o in raw.split(",") if _clean(o)]
    frontend = _clean(env.get("FRONTEND_URL") or "")
    if frontend:
        origins.append(frontend)
    origins.extend(DEV_ORIGINS)

    seen, unique = set(), []
    for o in origins:
        if o not in seen:
            seen.add(o)
            unique.append(o)
    return unique, regex
