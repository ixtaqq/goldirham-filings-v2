"""Turn passages and questions into vectors, inside the free daily quota."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass

from filings.ai.gateway import Gateway
from filings.chunk import context_line
from filings.companies import BY_CIK
from filings.config import Purpose
from filings.db import Conn
from filings.errors import FilingsError, QuotaSpent
from filings.search import to_halfvec

# Qwen3 was trained with an instruction before each question, and none before passages.
QUESTION_PREFIX = {
    "cloudflare:@cf/qwen/qwen3-embedding-0.6b": "Instruct: Given a question about a company, find"
    " the passages of its SEC filings that answer it\nQuery:",
}


@dataclass
class EmbedReport:
    done: int = 0
    requests: int = 0
    left: int = 0
    stopped: str = ""


def embed_pending(
    conn: Conn, gateway: Gateway, *, purpose: Purpose = "ingest", say: Callable[[str], None] = print
) -> EmbedReport:
    """Embed what has no vector yet, one company at a time, until done or out of quota.

    Each batch is saved before the next is sent, so tomorrow's run resumes from there."""
    model = gateway.config.embedding_model
    report = EmbedReport()
    while True:
        rows = conn.execute(
            """
            SELECT c.id, f.cik, f.form, f.period_end::text, s.title, c.text
            FROM chunks c JOIN sections s ON s.id = c.section_id
            JOIN filings f ON f.accession = s.accession
            WHERE NOT EXISTS (
                SELECT 1 FROM embeddings e WHERE e.chunk_id = c.id AND e.model = %s
            )
            ORDER BY f.cik, f.period_end DESC, c.id LIMIT %s
            """,
            (model, gateway.config.embedding_batch),
        ).fetchall()
        if not rows:
            return report
        texts = [
            context_line(BY_CIK[cik].name, form, end, title) + "\n" + text
            for _, cik, form, end, title, text in rows
        ]
        try:
            vectors = gateway.embed(texts, purpose=purpose)
        except FilingsError as error:
            report.stopped = str(error)
            if isinstance(error, QuotaSpent):
                report.stopped += f" Resets {error.resets_at:%Y-%m-%d %H:%M} UTC."
            report.left = pending(conn, model)
            return report
        with conn.transaction(), conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO embeddings (chunk_id, model, vector) VALUES (%s, %s, %s::halfvec)"
                " ON CONFLICT DO NOTHING",
                [(row[0], model, to_halfvec(v)) for row, v in zip(rows, vectors, strict=True)],
            )
        report.requests += 1
        report.done += len(rows)
        say(f"{BY_CIK[rows[0][1]].name}: {report.done} passages embedded")


def pending(conn: Conn, model: str) -> int:
    row = conn.execute(
        "SELECT (SELECT count(*) FROM chunks) - (SELECT count(*) FROM embeddings WHERE model = %s)",
        (model,),
    ).fetchone()
    return int(row[0]) if row else 0


class QueryEmbedder:
    """A question's vector: from the cache, else one request, else None.

    None means search by words alone, which the results then say."""

    def __init__(self, conn: Conn, gateway: Gateway, purpose: Purpose) -> None:
        self.conn = conn
        self.gateway = gateway
        self.purpose = purpose
        self.requests = 0

    def _failing(self, model: str) -> bool:
        """The last request failed minutes ago, so don't make this person wait for another."""
        row = self.conn.execute(
            "SELECT outcome <> 'ok' AND at > now() - interval '5 minutes' FROM ai_calls"
            " WHERE provider || ':' || model = %s ORDER BY id DESC LIMIT 1",
            (model,),
        ).fetchone()
        return bool(row and row[0])

    def __call__(self, text: str) -> list[float] | None:
        model = self.gateway.config.embedding_model
        digest = hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()
        row = self.conn.execute(
            "SELECT vector::text FROM query_embeddings WHERE model = %s AND query_hash = %s",
            (model, digest),
        ).fetchone()
        if row:
            return [float(x) for x in json.loads(row[0])]
        if not self.conn.execute(
            "SELECT 1 FROM embeddings WHERE model = %s LIMIT 1", (model,)
        ).fetchone():
            return None  # nothing to compare a vector with yet
        if self.purpose in ("live", "mcp") and self._failing(model):
            return None
        try:
            prefixed = QUESTION_PREFIX.get(model, "") + text
            vector = self.gateway.embed([prefixed], purpose=self.purpose)[0]
        except FilingsError:
            return None
        self.requests += 1
        self.conn.execute(
            "INSERT INTO query_embeddings (model, query_hash, vector) VALUES (%s, %s, %s::halfvec)"
            " ON CONFLICT DO NOTHING",
            (model, digest, to_halfvec(vector)),
        )
        self.conn.commit()
        return vector
