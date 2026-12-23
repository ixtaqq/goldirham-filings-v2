"""Settings, read from the environment or a local .env file."""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Purpose = Literal["live", "mcp", "ingest", "eval"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr = SecretStr("")
    database_url_direct: SecretStr = SecretStr("")

    openrouter_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    groq_has_no_billing: bool = False
    # Only for search by meaning. On Cloudflare's free plan a used-up day is an error, not a charge.
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_on_free_plan: bool = False

    # Tried in order. Each entry is provider:model. A model earns its place in a
    # qualification run (`filings eval run`), recorded in docs/decisions.md. Name its company
    # in docs/providers.md and on the website first: visitors are told who gets their question.
    answer_models: Annotated[list[str], NoDecode] = [
        "openrouter:particle-ai/particle-1:free",
        "openrouter:prime-intellect/intellect-4:free",
        "groq:openai/gpt-oss-120b",
    ]
    judge_model: str = "groq:openai/gpt-oss-120b"
    embedding_model: str = "cloudflare:@cf/baai/bge-m3"
    embedding_batch: int = 32

    # Requests a day, counted across the whole OpenRouter account.
    free_requests_per_day: int = 50
    live_share: float = 0.4
    mcp_share: float = 0.1
    ingest_share: float = 0.4
    eval_share: float = 0.1
    groq_requests_per_day: int = 100
    # 32 passages take about 15 of the 10,000 free units a day, so this stays inside them.
    cloudflare_requests_per_day: int = 600

    live_answers_per_visitor: int = 3
    # All model calls for one question. The server stops a request at 120 seconds.
    live_seconds: float = 80
    api_requests_per_minute: int = 60

    sec_contact: str = ""
    session_secret: SecretStr = SecretStr("")
    # Shared with the website only, so it can say which visitor a request is for.
    proxy_token: SecretStr = SecretStr("")
    site_origin: str = "http://localhost:3000"
    api_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]

    @field_validator("answer_models", "api_hosts", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @model_validator(mode="after")
    def _shares_fit(self) -> Self:
        total = self.live_share + self.mcp_share + self.ingest_share + self.eval_share
        if total > 1.0001:
            raise ValueError("The daily shares add up to more than the whole free quota.")
        return self

    def allowance(self, provider: str, purpose: Purpose) -> int:
        """Requests this purpose may send today. Shares never add up to more than the cap."""
        totals = {
            "groq": self.groq_requests_per_day,
            "cloudflare": self.cloudflare_requests_per_day,
        }
        total = totals.get(provider, self.free_requests_per_day)
        shares = {
            "live": self.live_share,
            "mcp": self.mcp_share,
            "ingest": self.ingest_share,
            "eval": self.eval_share,
        }
        return int(total * shares[purpose] + 1e-9)


@lru_cache
def settings() -> Settings:
    return Settings()
