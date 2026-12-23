"""Every model call in the project goes through here.

A call is sent only when it is provably free, allowed on a public site, inside today's
allowance, and to a model on the configured ladder. Anything else is refused before a request
leaves this process.
"""

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from filings.ai.budget import Budget, next_reset
from filings.ai.catalogue import OPENROUTER, Catalogue, ModelInfo
from filings.config import Purpose, Settings
from filings.db import Conn
from filings.errors import PaidCallRefused, QuotaSpent, Unavailable

GROQ = "https://api.groq.com/openai/v1"
# Models on Groq's free plan (console.groq.com/docs/rate-limits, 2026-12-23).
GROQ_FREE_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"})
# Groq's free plan counts prompt and output together: 8,000 tokens a minute.
GROQ_MAX_TOKENS = 8000
CLOUDFLARE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"
# The ID is part of the address, so anything else there, such as a token, must never be sent.
ACCOUNT_ID = re.compile(r"[0-9a-f]{32}")
# Embedding models covered by Workers AI's free daily allowance
# (developers.cloudflare.com/workers-ai/platform/pricing, 2026-12-14).
CLOUDFLARE_FREE_MODELS = frozenset({"@cf/baai/bge-m3", "@cf/qwen/qwen3-embedding-0.6b"})
# Free on OpenRouter, but NVIDIA's terms allow trials only and let it train on what it receives.
TRIAL_ONLY = "nvidia/"
# Thinking counts as output, so a model that always thinks needs more room to finish.
THINKING_TOKENS = 8000
# The longest wait for one reply, in seconds. A person is waiting for live and MCP calls.
LONGEST = {"live": 40.0, "mcp": 40.0, "ingest": 75.0, "eval": 75.0}
QUICK_EMBEDDING = 6.0
# A busy free model usually says to come back in a second. A longer wait isn't worth it.
LONGEST_PAUSE = 3.0
Provider = Literal["openrouter", "groq", "cloudflare"]


@dataclass(frozen=True)
class ModelRef:
    provider: Provider
    model: str

    @classmethod
    def parse(cls, text: str) -> "ModelRef":
        provider, _, model = text.partition(":")
        if provider == "openrouter" and model:
            return cls("openrouter", model)
        if provider == "groq" and model:
            return cls("groq", model)
        if provider == "cloudflare" and model:
            return cls("cloudflare", model)
        raise ValueError(f"Write models as openrouter:, groq: or cloudflare:<id>, not {text!r}.")

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass(frozen=True)
class ChatResult[T]:
    value: T
    model: str
    raw: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int


class _TryNext(Exception):
    """This model can't answer now; the next one on the ladder may."""

    def __init__(
        self, outcome: str, provider_done: bool = False, pause: float | None = None
    ) -> None:
        super().__init__(outcome)
        self.outcome = outcome
        self.provider_done = provider_done
        self.pause = pause  # seconds after which the same model may answer


class Gateway:
    def __init__(
        self,
        conn: Conn,
        config: Settings,
        http: httpx.Client | None = None,
        visitor_key: str | None = None,
        seconds: float | None = None,
    ) -> None:
        """`seconds` is how long all calls together may take."""
        self.conn = conn
        self.ends = time.monotonic() + seconds if seconds else None
        self.config = config
        self.http = http or httpx.Client()
        self.visitor_key = visitor_key
        self.budget = Budget(conn, config)
        # Raw replies since the last clear(), kept so evaluations can be scored again.
        self.replies: list[str] = []
        # Requests that left for a provider, whether or not they worked.
        self.sent = 0
        named = [*config.answer_models, config.judge_model, config.embedding_model]
        refs = [ModelRef.parse(m) for m in named]
        self.catalogue = Catalogue(
            conn, self.http, sorted({r.model for r in refs if r.provider == "openrouter"})
        )

    # --- the cost guard ---------------------------------------------------------------

    def ensure_free(self, ref: ModelRef) -> ModelInfo | None:
        """Raise PaidCallRefused unless this call can't cost anything and its terms allow it."""
        if ref.provider == "groq":
            if ref.model not in GROQ_FREE_MODELS:
                raise PaidCallRefused(f"{ref.model} isn't on Groq's free plan.")
            if not self.config.groq_has_no_billing:
                raise PaidCallRefused("Groq is off until GROQ_HAS_NO_BILLING is confirmed.")
            return None
        if ref.provider == "cloudflare":
            if ref.model not in CLOUDFLARE_FREE_MODELS:
                raise PaidCallRefused(f"{ref.model} isn't on the list of free Cloudflare models.")
            if not self.config.cloudflare_on_free_plan:
                raise PaidCallRefused("Cloudflare is off until CLOUDFLARE_ON_FREE_PLAN is true.")
            return None
        if not ref.model.endswith(":free"):
            raise PaidCallRefused(f"{ref.model} isn't a free model.")
        if ref.model.startswith(TRIAL_ONLY):
            raise PaidCallRefused(f"{ref.model} is for trials only, not for a public site.")
        info = self.catalogue.get(ref.model)
        if info is None or not info.is_free:
            raise PaidCallRefused(f"{ref.model} isn't listed as free today.")
        return info

    # --- calls ------------------------------------------------------------------------

    def chat[T](
        self,
        messages: Sequence[dict[str, str]],
        schema: dict[str, Any],
        parse: Callable[[str], T],
        *,
        purpose: Purpose,
        models: Sequence[str] | None = None,
        max_tokens: int = 3000,
        small: Sequence[dict[str, str]] | None = None,
    ) -> ChatResult[T]:
        """Ask the first model on the ladder that can answer in the required shape.

        `small` is a shorter version of the messages, sent when the full one is over
        Groq's free limit."""
        finished: set[str] = set()
        spent: QuotaSpent | None = None
        for ref in map(ModelRef.parse, models or self.config.answer_models):
            if ref.provider in finished or not self._key(ref.provider):
                continue
            sent = messages
            if ref.provider == "groq" and not _fits_groq(messages, max_tokens):
                if small is None or not _fits_groq(small, max_tokens):
                    continue
                sent = small
            try:
                info = self.ensure_free(ref)
            except PaidCallRefused:
                self._log(ref, purpose, "refused_paid", 0)
                continue
            thinks = info is not None and info.always_thinks
            for retry in (False, True):
                if self._left() < LONGEST_PAUSE:
                    raise Unavailable("The free AI models took too long. Try again soon.")
                try:
                    self._reserve(ref.provider, purpose)
                    return self._chat_once(ref, sent, schema, parse, purpose, max_tokens, thinks)
                except QuotaSpent as error:
                    spent = error
                    finished.add(ref.provider)
                    break
                except _TryNext as skipped:
                    if skipped.provider_done:
                        spent = QuotaSpent("Today's free AI requests are used up.", next_reset())
                        finished.add(ref.provider)
                    if retry or skipped.pause is None:
                        break
                    self.sleep(skipped.pause)
        if spent:
            raise spent
        raise Unavailable("None of the free AI models could answer just now. Try again soon.")

    def embed(self, texts: Sequence[str], *, purpose: Purpose) -> list[list[float]]:
        """One request, however many texts it carries."""
        ref = ModelRef.parse(self.config.embedding_model)
        if not self._key(ref.provider):
            raise Unavailable("No key is set for the embedding model.")
        self.ensure_free(ref)
        self._reserve(ref.provider, purpose)
        try:
            body, _ = self._post(
                ref, "/embeddings", {"model": ref.model, "input": list(texts)}, purpose
            )
        except _TryNext as failed:
            if failed.provider_done:
                raise QuotaSpent("Today's free AI requests are used up.", next_reset()) from failed
            raise Unavailable("The embedding model isn't responding.") from failed
        rows = sorted(body.get("data", []), key=lambda row: row["index"])
        if len(rows) != len(texts):
            raise Unavailable("The embedding model returned an incomplete result.")
        return [row["embedding"] for row in rows]

    # --- plumbing ---------------------------------------------------------------------

    sleep = staticmethod(time.sleep)

    def _left(self) -> float:
        return self.ends - time.monotonic() if self.ends else float("inf")

    def _key(self, provider: str) -> str:
        if provider == "groq":
            return "" if self.visitor_key else self.config.groq_api_key.get_secret_value()
        if provider == "cloudflare":
            account = self.config.cloudflare_account_id
            if account and not ACCOUNT_ID.fullmatch(account):
                raise Unavailable("CLOUDFLARE_ACCOUNT_ID isn't an account ID.")
            return self.config.cloudflare_api_token.get_secret_value() if account else ""
        return self.visitor_key or self.config.openrouter_api_key.get_secret_value()

    def _reserve(self, provider: str, purpose: Purpose) -> None:
        if self._ours(provider):
            self.budget.reserve(provider, purpose)

    def _ours(self, provider: str) -> bool:
        """A connected visitor spends their own OpenRouter quota, which OpenRouter counts."""
        return not self.visitor_key or provider == "cloudflare"

    def _chat_once[T](
        self,
        ref: ModelRef,
        messages: Sequence[dict[str, str]],
        schema: dict[str, Any],
        parse: Callable[[str], T],
        purpose: Purpose,
        max_tokens: int,
        thinks: bool,
    ) -> ChatResult[T]:
        payload: dict[str, Any] = {
            "model": ref.model,
            "messages": list(messages),
            "max_tokens": THINKING_TOKENS if thinks else max_tokens,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": schema},
            },
        }
        if ref.provider == "openrouter":
            payload["reasoning"] = (
                {"effort": "low", "exclude": True} if thinks else {"enabled": False}
            )
        else:
            payload["reasoning_effort"] = "low"
        body, latency = self._post(ref, "/chat/completions", payload, purpose)
        try:
            raw = body["choices"][0]["message"]["content"] or ""
            self.replies.append(raw)
            value = parse(raw)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            self._log(ref, purpose, "invalid_output", latency)
            raise _TryNext("invalid_output") from error
        usage = body.get("usage") or {}
        return ChatResult(
            value=value,
            model=str(ref),
            raw=raw,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_ms=latency,
        )

    def _post(
        self, ref: ModelRef, path: str, payload: dict[str, Any], purpose: Purpose
    ) -> tuple[dict[str, Any], int]:
        base = {
            "groq": GROQ,
            "cloudflare": CLOUDFLARE.format(account=self.config.cloudflare_account_id),
        }.get(ref.provider, OPENROUTER)
        if ref.provider == "openrouter":
            # The provider refuses the request rather than route it to a paid endpoint.
            payload["provider"] = {
                "max_price": {"prompt": 0, "completion": 0},
                "require_parameters": path == "/chat/completions",
            }
        longest = LONGEST[purpose]
        if path == "/embeddings" and purpose in ("live", "mcp"):
            longest = QUICK_EMBEDDING  # searching by words alone beats waiting
        started = time.monotonic()
        self.sent += 1
        try:
            response = self.http.post(
                base + path,
                json=payload,
                headers={"Authorization": f"Bearer {self._key(ref.provider)}"},
                timeout=httpx.Timeout(max(1.0, min(longest, self._left())), connect=10),
            )
        except httpx.HTTPError as error:
            self._log(ref, purpose, "no_response", _ms(started))
            raise _TryNext("no_response") from error
        latency = _ms(started)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        # OpenRouter can report a provider's failure inside a 200 response.
        # Cloudflare sends a list of errors.
        failure: dict[str, Any] = body.get("error") or next(iter(body.get("errors") or []), {})
        status = response.status_code
        if status == 200 and failure:
            code = failure.get("code")
            status = code if isinstance(code, int) else 502
        if status == 429:
            done = _daily_limit_hit(response, failure)
            if done and self._ours(ref.provider):
                self.budget.close_day(ref.provider)
            self._log(ref, purpose, "daily_limit" if done else "rate_limited", latency)
            pause = None if done else _pause(response)
            raise _TryNext("rate_limited", provider_done=done, pause=pause)
        if status != 200:
            self._log(ref, purpose, f"http_{status}", latency)
            raise _TryNext(f"http_{status}")
        usage = body.get("usage") or {}
        if float(usage.get("cost") or 0) > 0:
            self._log(ref, purpose, "charged", latency)
            self.conn.execute(
                "UPDATE model_catalogue SET is_free = false WHERE model = %s", (ref.model,)
            )
            self.conn.commit()
            raise PaidCallRefused(f"{ref.model} reported a charge, so it is now switched off.")
        self._log(ref, purpose, "ok", latency, usage)
        return body, latency

    def _log(
        self,
        ref: ModelRef,
        purpose: Purpose,
        outcome: str,
        latency_ms: int,
        usage: dict[str, Any] | None = None,
    ) -> None:
        usage = usage or {}
        self.conn.execute(
            "INSERT INTO ai_calls (provider, model, purpose, outcome, latency_ms, prompt_tokens,"
            " completion_tokens) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (ref.provider, ref.model, purpose, outcome, latency_ms,
             usage.get("prompt_tokens"), usage.get("completion_tokens")),
        )  # fmt: skip
        self.conn.commit()


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _rough_tokens(messages: Sequence[dict[str, str]]) -> int:
    """About three and a half characters a token for filing text; errs on the high side."""
    return int(sum(len(m["content"]) for m in messages) / 3.5) + 50


def _fits_groq(messages: Sequence[dict[str, str]], max_tokens: int) -> bool:
    return _rough_tokens(messages) + max_tokens <= GROQ_MAX_TOKENS


def _pause(response: httpx.Response) -> float | None:
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        return None
    return max(1.0, wait) if wait <= LONGEST_PAUSE else None


def _daily_limit_hit(response: httpx.Response, failure: dict[str, Any]) -> bool:
    """Tell 'come back tomorrow' from 'slow down' in a 429."""
    text = str(failure.get("message", "")).lower()
    if "per-day" in text or "per day" in text or "daily" in text:
        return True
    metadata = failure.get("metadata")
    nested = (metadata.get("headers") or {}) if isinstance(metadata, dict) else {}
    headers = {str(k).lower(): str(v) for k, v in {**nested, **dict(response.headers)}.items()}
    reset = headers.get("x-ratelimit-reset", "")
    if headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
        seconds = int(reset) / 1000 - time.time()
        return seconds > 120
    return False
