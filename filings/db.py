"""Postgres connections and schema migrations."""

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg

from filings.config import settings
from filings.errors import Unavailable

Conn = psycopg.Connection[tuple[Any, ...]]
MIGRATIONS = Path(__file__).parent / "migrations"


def _open(url: str) -> Conn:
    # Neon's pooler shares server connections, so prepared statements are switched off.
    return psycopg.connect(url, connect_timeout=10, prepare_threshold=None)


@contextmanager
def connect(url: str | None = None) -> Iterator[Conn]:
    """A connection that commits on success. Neon suspends idle databases, so the first
    attempt after a quiet spell can fail while it wakes; try once more."""
    address = url or settings().database_url.get_secret_value()
    if not address:
        raise Unavailable("The database address isn't set. Add DATABASE_URL to .env.")
    try:
        conn = _open(address)
    except psycopg.OperationalError:
        time.sleep(1.5)
        try:
            conn = _open(address)
        except psycopg.OperationalError as error:
            raise Unavailable("The filings database isn't responding. Try again soon.") from error
    with conn:
        yield conn


def migrate(conn: Conn) -> list[str]:
    """Apply migrations that haven't run yet, each in its own transaction."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations"
        " (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    conn.commit()
    done = {row[0] for row in conn.execute("SELECT name FROM schema_migrations")}
    applied = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            for statement in split_statements(path.read_text(encoding="utf-8")):
                conn.execute(statement.encode())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        applied.append(path.name)
    conn.commit()
    return applied


def split_statements(sql: str) -> list[str]:
    """Split on semicolons at line ends, leaving DO $$ ... $$ blocks whole."""
    without_comments = re.sub(r"^\s*--.*$", "", sql, flags=re.M)
    statements: list[str] = []
    current: list[str] = []
    in_block = False
    for line in without_comments.splitlines():
        current.append(line)
        if line.count("$$") % 2:
            in_block = not in_block
        if line.rstrip().endswith(";") and not in_block:
            statements.append("\n".join(current).strip())
            current = []
    if "".join(current).strip():
        statements.append("\n".join(current).strip())
    return [s for s in statements if s]
