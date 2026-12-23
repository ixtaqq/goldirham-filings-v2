"""Which configured models exist today, what they cost and when they retire."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from filings.db import Conn

OPENROUTER = "https://openrouter.ai/api/v1"
STALE_AFTER = timedelta(hours=48)


@dataclass(frozen=True)
class ModelInfo:
    model: str
    is_free: bool
    structured: bool
    expires_on: date | None
    always_thinks: bool = False


def _is_free(pricing: dict[str, Any]) -> bool:
    """Every listed price is zero. An unreadable or missing price counts as paid."""
    if "prompt" not in pricing or "completion" not in pricing:
        return False
    for value in pricing.values():
        if isinstance(value, (dict, list)):
            if value:
                return False
            continue
        try:
            if float(value) != 0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def parse_catalogue(rows: list[dict[str, Any]]) -> dict[str, ModelInfo]:
    found = {}
    for row in rows:
        expires = row.get("expiration_date")
        found[row["id"]] = ModelInfo(
            model=row["id"],
            is_free=_is_free(row.get("pricing") or {}),
            structured="structured_outputs" in (row.get("supported_parameters") or []),
            expires_on=date.fromisoformat(expires[:10]) if expires else None,
            always_thinks=bool((row.get("reasoning") or {}).get("mandatory")),
        )
    return found


def fetch_catalogue(http: httpx.Client) -> dict[str, ModelInfo]:
    """Chat and embedding models are listed at separate addresses."""
    rows: list[dict[str, Any]] = []
    for path in ("/models", "/embeddings/models"):
        response = http.get(OPENROUTER + path, timeout=30)
        response.raise_for_status()
        rows += response.json()["data"]
    return parse_catalogue(rows)


class Catalogue:
    """Catalogue rows for the configured models, kept in Postgres and refreshed when old."""

    def __init__(self, conn: Conn, http: httpx.Client, models: list[str]) -> None:
        self.conn = conn
        self.http = http
        self.models = models

    def get(self, model: str) -> ModelInfo | None:
        info = self._read(model)
        if info is None and model in self.models:
            self.refresh()
            info = self._read(model)
        return info

    def _read(self, model: str) -> ModelInfo | None:
        row = self.conn.execute(
            "SELECT model, is_free, structured, expires_on, always_thinks FROM model_catalogue"
            " WHERE model = %s AND checked_at > %s",
            (model, datetime.now(UTC) - STALE_AFTER),
        ).fetchone()
        return ModelInfo(*row) if row else None

    def refresh(self) -> dict[str, ModelInfo]:
        live = fetch_catalogue(self.http)
        for model in self.models:
            info = live.get(model) or ModelInfo(model, False, False, None)
            self.conn.execute(
                """
                INSERT INTO model_catalogue
                    (model, is_free, structured, expires_on, always_thinks)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (model) DO UPDATE SET is_free = excluded.is_free,
                    structured = excluded.structured, expires_on = excluded.expires_on,
                    always_thinks = excluded.always_thinks, checked_at = now()
                """,
                (model, info.is_free, info.structured, info.expires_on, info.always_thinks),
            )
        self.conn.commit()
        return {m: live[m] for m in self.models if m in live}


def problems(models: list[str], live: dict[str, ModelInfo], today: date) -> list[str]:
    """What the owner should act on, in plain sentences."""
    found = []
    for model in models:
        info = live.get(model)
        if info is None:
            found.append(f"{model} is no longer listed by OpenRouter.")
        elif not info.is_free:
            found.append(f"{model} is no longer free.")
        elif info.expires_on and info.expires_on <= today + timedelta(days=14):
            found.append(f"{model} is due to be withdrawn on {info.expires_on}.")
    return found
