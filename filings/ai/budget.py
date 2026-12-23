"""The daily request ledger. A request is counted before it is sent, never after."""

from datetime import UTC, datetime, time, timedelta

from filings.config import Purpose, Settings
from filings.db import Conn
from filings.errors import QuotaSpent


def next_reset(now: datetime | None = None) -> datetime:
    """OpenRouter counts free requests per UTC day."""
    now = now or datetime.now(UTC)
    return datetime.combine(now.date() + timedelta(days=1), time.min, UTC)


class Budget:
    def __init__(self, conn: Conn, config: Settings) -> None:
        self.conn = conn
        self.config = config

    def reserve(self, provider: str, purpose: Purpose) -> int:
        """Take one request from today's allowance, or raise QuotaSpent.

        One statement does the check and the count, so parallel callers can't overspend."""
        allowance = self.config.allowance(provider, purpose)
        row = None
        if allowance > 0:
            row = self.conn.execute(
                """
                INSERT INTO ai_budget (day, provider, purpose, used) VALUES (%s, %s, %s, 1)
                ON CONFLICT (day, provider, purpose)
                    DO UPDATE SET used = ai_budget.used + 1 WHERE ai_budget.used < %s
                RETURNING used
                """,
                (datetime.now(UTC).date(), provider, purpose, allowance),
            ).fetchone()
            self.conn.commit()
        if row is None:
            raise QuotaSpent("Today's free AI requests are used up.", next_reset())
        return allowance - int(row[0])

    def close_day(self, provider: str) -> None:
        """The provider says the day's quota is gone, whatever our own count says."""
        for purpose in ("live", "mcp", "ingest", "eval"):
            allowance = self.config.allowance(provider, purpose)
            self.conn.execute(
                """
                INSERT INTO ai_budget (day, provider, purpose, used) VALUES (%s, %s, %s, %s)
                ON CONFLICT (day, provider, purpose)
                    DO UPDATE SET used = greatest(ai_budget.used, excluded.used)
                """,
                (datetime.now(UTC).date(), provider, purpose, allowance),
            )
        self.conn.commit()

    def remaining(self, provider: str, purpose: Purpose) -> int:
        row = self.conn.execute(
            "SELECT used FROM ai_budget WHERE day = %s AND provider = %s AND purpose = %s",
            (datetime.now(UTC).date(), provider, purpose),
        ).fetchone()
        return max(0, self.config.allowance(provider, purpose) - (int(row[0]) if row else 0))
