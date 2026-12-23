"""The web API, with the MCP server mounted at /mcp."""

import hmac
import json
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode

import httpx
from fastapi import Cookie, Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from filings import search as find
from filings.ai.budget import Budget, next_reset
from filings.ai.gateway import Gateway
from filings.answer import MAX_QUESTION, AnswerResult, answer_events
from filings.changes import FilingComparison, compare_filings
from filings.config import settings
from filings.coverage import Coverage, coverage
from filings.db import Conn, connect
from filings.errors import BadRequest, FilingsError, NotFound, QuotaSpent, Unavailable
from filings.mcp_server import mcp
from filings.resolve import resolve
from filings.search import Passage, load_filings
from filings.visitors import (
    KEY_COOKIE,
    KEY_SECONDS,
    VERIFIER_COOKIE,
    VERIFIER_SECONDS,
    Seal,
    Throttle,
    give_back_live_answer,
    pkce,
    take_live_answer,
    visitor_id,
)

log = logging.getLogger("filings")
PUBLISHED = Path(__file__).parent.parent / "evals" / "published.json"
config = settings()


def address(headers: dict[str, str], fallback: str) -> str:
    """The visitor's address. Our own website forwards it with a shared secret, and Vercel
    sets x-real-ip itself, so neither can be faked by the caller there."""
    token = config.proxy_token.get_secret_value()
    given = headers.get("x-filings-proxy", "")
    if token and hmac.compare_digest(given.encode(), token.encode()):
        return headers.get("x-filings-visitor", fallback)
    return headers.get("x-real-ip", fallback)


class Limits:
    """Turns away an address that sends too many requests, on the API and MCP alike."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.throttle = Throttle(config.api_requests_per_minute)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
            client = (scope.get("client") or ("unknown",))[0]
            if not self.throttle.allow(address(headers, client)):
                log.warning("Refused a visitor over the request limit")  # never the address
                refused = JSONResponse(
                    {"error": "Too many requests. Wait a minute and try again."}, 429,
                    {"Retry-After": "60"},
                )  # fmt: skip
                await refused(scope, receive, send)
                return
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with sessions.run():
        yield


app = FastAPI(title="Goldirham Filings", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(Limits)


@app.exception_handler(FilingsError)
async def _expected(_: Request, error: FilingsError) -> JSONResponse:
    status = 500
    if isinstance(error, NotFound):
        status = 404
    elif isinstance(error, BadRequest):
        status = 400
    elif isinstance(error, QuotaSpent):
        status = 429
    elif isinstance(error, Unavailable):
        status = 503
    return JSONResponse({"error": str(error)}, status)


@app.exception_handler(Exception)
async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    log.error("%s failed: %s", request.url.path, type(error).__name__)
    return JSONResponse({"error": "Something went wrong on our side. Try again soon."}, 500)


def _conn() -> Iterator[Conn]:
    with connect() as conn:
        yield conn


def _same_site(request: Request) -> None:
    """Only our own pages may send a POST, so another site can't spend a visitor's quota."""
    if request.headers.get("origin") != config.site_origin:
        raise BadRequest("Send this request from the Goldirham Filings website.")


def _visitor_key(
    token: Annotated[str | None, Cookie(alias=KEY_COOKIE)] = None,
) -> str | None:
    if not token:
        return None
    return Seal(config.session_secret.get_secret_value()).open(token, KEY_SECONDS)


def _who(request: Request) -> str:
    client = request.client.host if request.client else "unknown"
    secret = config.session_secret.get_secret_value() or "local"
    return visitor_id(address(dict(request.headers), client), secret)


Db = Annotated[Conn, Depends(_conn)]
VisitorKey = Annotated[str | None, Depends(_visitor_key)]
Text = Annotated[str, Query(min_length=3, max_length=MAX_QUESTION)]
Id = Annotated[str, Query(max_length=25)]


@app.get("/api/health")
def health(conn: Db) -> dict[str, bool]:
    conn.execute("SELECT 1")
    return {"ok": True}


@app.get("/api/coverage")
def get_coverage(conn: Db) -> Coverage:
    return coverage(conn, config.embedding_model)


class SearchReply(BaseModel):
    scope: str
    mode: find.Mode | None = None
    message: str = ""
    passages: list[Passage] = Field(default_factory=list)


@app.get("/api/search")
def search(conn: Db, q: Text) -> SearchReply:
    """Word search. It never spends quota, so it works when AI answers don't."""
    scope = resolve(q, load_filings(conn))
    if scope.status != "ok" or not scope.filings:
        return SearchReply(scope="", message=scope.message or "Those filings aren't indexed yet.")
    found = find.search(conn, q, scope, k=10)
    return SearchReply(scope=scope.label, mode=found.mode, passages=found.passages)


class EvidenceReply(BaseModel):
    passage: Passage
    quote_start: int = Field(description="Where the quoted words start inside passage.text")
    quote_end: int


@app.get("/api/evidence")
def evidence(
    conn: Db, accession: Id, section: Annotated[str, Query(max_length=10)],
    start: Annotated[int, Query(ge=0)], end: Annotated[int, Query(ge=1)],
) -> EvidenceReply:  # fmt: skip
    if end - start > 8000:
        raise BadRequest("Ask for at most 8,000 characters at a time.")
    passage = find.get_passage(
        conn, accession=accession, section=section, start=start, end=end, around=1500
    )
    return EvidenceReply(
        passage=passage, quote_start=start - passage.start, quote_end=end - passage.start
    )


@app.get("/api/compare")
def compare(
    conn: Db, old: Id, new: Id, section: Annotated[str, Query(max_length=40)] = "risk factors"
) -> FilingComparison:
    return compare_filings(conn, old, new, section)


@app.get("/api/examples")
def examples(conn: Db) -> list[AnswerResult]:
    rows = conn.execute("SELECT result FROM answers WHERE is_example ORDER BY created_at, question")
    return [AnswerResult.model_validate(row[0]) for row in rows]


@app.get("/api/accuracy")
def accuracy() -> Response:
    if not PUBLISHED.exists():
        raise NotFound("No results are published yet.")
    return JSONResponse(json.loads(PUBLISHED.read_text(encoding="utf-8")))


class StatusReply(BaseModel):
    connected: bool
    can_connect: bool
    live_answers: bool = Field(description="Whether the shared free quota has any left today")
    resets_at: str


@app.get("/api/status")
def status(conn: Db, key: VisitorKey) -> StatusReply:
    budget = Budget(conn, config)
    ready = any(
        budget.remaining(provider, "live") > 0
        for provider, secret in (
            ("openrouter", config.openrouter_api_key), ("groq", config.groq_api_key),
        )
        if secret.get_secret_value()
    )  # fmt: skip
    return StatusReply(
        connected=key is not None, live_answers=ready or key is not None,
        can_connect=len(config.session_secret.get_secret_value()) >= 32,
        resets_at=next_reset().isoformat(),
    )  # fmt: skip


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION)


@app.post("/api/ask", response_class=EventSourceResponse, dependencies=[Depends(_same_site)])
def ask(body: Ask, conn: Db, key: VisitorKey, request: Request) -> Iterator[ServerSentEvent]:
    """Send each step as it starts, then the answer."""
    who = _who(request)
    counted = False

    def count() -> None:
        nonlocal counted
        if key is None:
            take_live_answer(conn, who, config.live_answers_per_visitor)
            counted = True

    try:
        gateway = Gateway(conn, config, visitor_key=key, seconds=config.live_seconds)
        # A connected visitor's questions aren't saved.
        for event in answer_events(
            conn, gateway, body.question, before_model=count, use_cache=key is None
        ):
            if isinstance(event, AnswerResult):
                if counted and not gateway.sent:
                    give_back_live_answer(conn, who)
                yield ServerSentEvent(event="answer", data=event)
            else:
                yield ServerSentEvent(event="stage", data=event)
    except FilingsError as error:
        yield ServerSentEvent(event="problem", data=str(error))
    except Exception as error:
        log.error("ask failed: %s", type(error).__name__)
        yield ServerSentEvent(event="problem", data="Something went wrong. Try again soon.")


# --- a visitor's own OpenRouter account ---------------------------------------------------


def _cookie(name: str, value: str, seconds: int) -> dict[str, Any]:
    return {
        "key": name, "value": value, "max_age": seconds, "httponly": True, "samesite": "lax",
        "secure": config.site_origin.startswith("https://"), "path": "/api",
    }  # fmt: skip


@app.get("/api/connect")
def connect_account() -> RedirectResponse:
    seal = Seal(config.session_secret.get_secret_value())
    verifier, challenge = pkce()
    query = urlencode({
        "callback_url": f"{config.site_origin}/api/connect/callback",
        "code_challenge": challenge, "code_challenge_method": "S256",
    })  # fmt: skip
    reply = RedirectResponse(f"https://openrouter.ai/auth?{query}", 303)
    reply.set_cookie(**_cookie(VERIFIER_COOKIE, seal.close(verifier), VERIFIER_SECONDS))
    return reply


@app.get("/api/connect/callback")
def connect_callback(
    code: Annotated[str, Query(max_length=500)] = "",
    token: Annotated[str | None, Cookie(alias=VERIFIER_COOKIE)] = None,
) -> RedirectResponse:
    seal = Seal(config.session_secret.get_secret_value())
    verifier = seal.open(token, VERIFIER_SECONDS)
    key = exchange_code(code, verifier) if code and verifier else None
    result = "connected" if key else "failed"
    reply = RedirectResponse(f"{config.site_origin}/?account={result}", 303)
    reply.delete_cookie(VERIFIER_COOKIE, path="/api")
    if key:
        reply.set_cookie(**_cookie(KEY_COOKIE, seal.close(key), KEY_SECONDS))
    return reply


def exchange_code(code: str, verifier: str) -> str | None:
    try:
        response = httpx.post(
            "https://openrouter.ai/api/v1/auth/keys",
            json={"code": code, "code_verifier": verifier, "code_challenge_method": "S256"},
            timeout=20,
        )
        key = response.json().get("key") if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return key if isinstance(key, str) and key else None


@app.post("/api/disconnect", dependencies=[Depends(_same_site)])
def disconnect() -> Response:
    reply = Response(status_code=204)
    reply.delete_cookie(KEY_COOKIE, path="/api")
    return reply


# Mounted last, because it answers every path the routes above don't.
_hosts = [h for host in config.api_hosts for h in (host, f"{host}:*")]
app.mount("/", mcp.streamable_http_app(
    stateless_http=True, json_response=True, max_request_body_size=200_000,
    transport_security=TransportSecuritySettings(
        allowed_hosts=_hosts, allowed_origins=[config.site_origin, "https://claude.ai"],
    ),
))  # fmt: skip
# Kept, because building another MCP app from the same server replaces it.
sessions = mcp.session_manager
