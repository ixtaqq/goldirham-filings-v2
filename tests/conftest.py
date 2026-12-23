"""Shared fixtures: a real Postgres with 11 real filings, and a pretend model provider."""

import gzip
import hashlib
import json
import os
import shutil
import socket
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

# Set before anything imports filings.config, so a local .env can never reach a test.
os.environ.update({
    "OPENROUTER_API_KEY": "", "GROQ_API_KEY": "", "GROQ_HAS_NO_BILLING": "false",
    "SEC_CONTACT": "", "SESSION_SECRET": "test-secret-" * 4, "DATABASE_URL_DIRECT": "",
    "PROXY_TOKEN": "test-proxy-token",
    "SITE_ORIGIN": "http://localhost:3000", "API_HOSTS": "testserver,localhost",
    "FREE_REQUESTS_PER_DAY": "50", "API_REQUESTS_PER_MINUTE": "100000",
})  # fmt: skip

from filings import db, ingest
from filings.ai.gateway import Gateway
from filings.config import Settings
from filings.search import to_halfvec

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "evals" / "fixtures"
FREE = [
    "particle-ai/particle-1:free", "prime-intellect/intellect-4:free",
    "nvidia/nemotron-3.5-super-vl:free", "nvidia/nemotron-3.5-embed-1b:free", "test/embed:free",
]  # fmt: skip
USED = "ai_budget, ai_calls, model_catalogue, rate_limits, answers, query_embeddings, comparisons"


def _free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return int(found.getsockname()[1])


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """TEST_DATABASE_URL when set, as in CI. Otherwise Postgres inside Node (tests/pg)."""
    if given := os.environ.get("TEST_DATABASE_URL"):
        yield given
        return
    node, folder = shutil.which("node"), ROOT / "tests" / "pg"
    if not node or not (folder / "node_modules").exists():
        pytest.skip("Run `npm install` in tests/pg, or set TEST_DATABASE_URL.")
    port = _free_port()
    server = subprocess.Popen(
        [node, "server.mjs", str(port)], cwd=folder, stdout=subprocess.PIPE, text=True
    )
    try:
        assert server.stdout is not None
        assert "ready" in server.stdout.readline()
        yield f"postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable"
    finally:
        server.kill()
        server.wait(10)


@pytest.fixture(scope="session")
def loaded(database_url: str) -> str:
    with db.connect(database_url) as conn:
        db.migrate(conn)
        ids = ingest.import_corpus(conn, FIXTURES / "corpus.jsonl.gz")
        saved = json.loads((FIXTURES / "manifest.json").read_text("utf-8"))
        rows = conn.execute("SELECT id, text FROM chunks WHERE id = ANY(%s)", (ids,)).fetchall()
        held = {int(i): text for i, text in rows}
        texts = "\n".join(held[i] for i in ids)
        assert hashlib.sha256(texts.encode()).hexdigest() == saved["passages_sha256"], (
            "The passages have changed, so their saved vectors are out of date."
            " Run evals/make_vectors.py."
        )
        vectors = np.load(FIXTURES / "passage_vectors.npy")
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO embeddings VALUES (%s, %s, %s::halfvec)",
                [
                    (i, saved["embedding_model"], to_halfvec(v.tolist()))
                    for i, v in zip(ids, vectors, strict=True)
                ],
            )
        for cik, body in json.loads(
            gzip.decompress((FIXTURES / "facts.json.gz").read_bytes())
        ).items():
            ingest.refresh_facts(conn, int(cik), body)
        ingest.import_parts(conn, FIXTURES / "parts.json.gz")
    os.environ["DATABASE_URL"] = database_url
    return database_url


@pytest.fixture
def conn(loaded: str) -> Iterator[db.Conn]:
    with db.connect(loaded) as connection:
        connection.execute(f"TRUNCATE {USED}")
        connection.commit()
        yield connection
        connection.rollback()


class Provider:
    """Stands in for OpenRouter and Groq, and remembers every request it receives."""

    def __init__(self) -> None:
        self.replies: list[Any] = []
        self.requests: list[tuple[str, dict[str, Any], str]] = []
        self.prices: dict[str, str] = dict.fromkeys(FREE, "0")
        self.thinkers: set[str] = set()

    @property
    def chats(self) -> list[dict[str, Any]]:
        return [body for path, body, _ in self.requests if path.endswith("/chat/completions")]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET":
            wanted = "embed" if path.endswith("/embeddings/models") else ""
            rows = [
                {"id": m, "pricing": {"prompt": p, "completion": p},
                 "supported_parameters": ["structured_outputs"], "expiration_date": None,
                 "reasoning": {"mandatory": m in self.thinkers}}
                for m, p in self.prices.items() if ("embed" in m) == bool(wanted)
            ]  # fmt: skip
            return httpx.Response(200, json={"data": rows})
        body = json.loads(request.content)
        self.requests.append((path, body, request.headers.get("authorization", "")))
        reply = self.replies.pop(0) if self.replies else httpx.Response(503, json={})
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        content = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })  # fmt: skip


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def make_gateway(conn: db.Conn, provider: Provider) -> Callable[..., Gateway]:
    def make(visitor_key: str | None = None, **changes: Any) -> Gateway:
        values = {"openrouter_api_key": "or-key", "embedding_model": "openrouter:test/embed:free",
                  **changes}  # fmt: skip
        config = Settings(_env_file=None, **values)  # type: ignore[call-arg]
        http = httpx.Client(transport=httpx.MockTransport(provider.handle))
        return Gateway(conn, config, http, visitor_key)

    return make
