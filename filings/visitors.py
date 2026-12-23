"""Who is asking, without keeping who they are: limits, and a connected account's key."""

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken

from filings.ai.budget import next_reset
from filings.db import Conn
from filings.errors import FilingsError, QuotaSpent

KEY_COOKIE = "filings_key"
VERIFIER_COOKIE = "filings_verifier"
KEY_SECONDS = 8 * 3600
VERIFIER_SECONDS = 600


class Seal:
    """Encrypts what we put in a visitor's own cookie. Nothing is stored on our side."""

    def __init__(self, secret: str) -> None:
        if len(secret) < 32:
            raise FilingsError("Account connection is off: SESSION_SECRET isn't set.")
        digest = hashlib.sha256(b"filings-cookie:" + secret.encode()).digest()
        self._box = Fernet(base64.urlsafe_b64encode(digest))

    def close(self, value: str) -> str:
        return self._box.encrypt(value.encode()).decode()

    def open(self, token: str | None, seconds: int) -> str | None:
        if not token:
            return None
        try:
            return self._box.decrypt(token.encode(), ttl=seconds).decode()
        except InvalidToken:
            return None


def pkce() -> tuple[str, str]:
    """A one-time verifier and the challenge derived from it."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def visitor_id(address: str, secret: str) -> str:
    """Changes every day and can't be turned back into an address without the secret."""
    today = datetime.now(UTC).date().isoformat()
    return hmac.new(secret.encode(), f"{today}|{address}".encode(), "sha256").hexdigest()[:32]


def take_live_answer(conn: Conn, who: str, allowed: int) -> None:
    """Count one live answer for this visitor today, or raise QuotaSpent."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    row = None
    if allowed > 0:
        row = conn.execute(
            """
            INSERT INTO rate_limits (bucket, who, window_start, hits) VALUES ('live', %s, %s, 1)
            ON CONFLICT (bucket, who, window_start)
                DO UPDATE SET hits = rate_limits.hits + 1 WHERE rate_limits.hits < %s
            RETURNING hits
            """,
            (who, start, allowed),
        ).fetchone()
        conn.commit()
    if row is None:
        raise QuotaSpent("You've used today's free answers.", next_reset())


def give_back_live_answer(conn: Conn, who: str) -> None:
    """Undo take_live_answer when nothing was sent to a model."""
    conn.execute(
        "UPDATE rate_limits SET hits = hits - 1 WHERE bucket = 'live' AND who = %s AND hits > 0"
        " AND window_start = (SELECT max(window_start) FROM rate_limits"
        " WHERE bucket = 'live' AND who = %s)",
        (who, who),
    )
    conn.commit()


class Throttle:
    """Requests a minute for each address, counted in memory by each running server."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._minute = 0
        self._hits: dict[str, int] = defaultdict(int)

    def allow(self, who: str) -> bool:
        minute = int(time.time() // 60)
        if minute != self._minute:
            self._minute = minute
            self._hits.clear()
        self._hits[who] += 1
        return self._hits[who] <= self.per_minute
