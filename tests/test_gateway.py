"""The gateway may never send a call that could cost money, or one over the daily quota."""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from filings import db
from filings.ai.budget import Budget, next_reset
from filings.ai.catalogue import ModelInfo, parse_catalogue, problems
from filings.ai.gateway import ModelRef
from filings.config import Settings
from filings.errors import PaidCallRefused, QuotaSpent, Unavailable

ASK = [{"role": "user", "content": "hello"}]
SCHEMA = {"type": "object"}
CLOUDFLARE = {
    "cloudflare_account_id": "0a" * 16, "cloudflare_api_token": "cf-key",
    "cloudflare_on_free_plan": True, "embedding_model": "cloudflare:@cf/baai/bge-m3",
}  # fmt: skip


def ask(gateway, **options):
    return gateway.chat(ASK, SCHEMA, str, **{"purpose": "live", **options})


@pytest.mark.parametrize(
    "model", ["openrouter:openai/gpt-5.5", "openrouter:nvidia/nemotron-3.5-super-vl"]
)
def test_a_paid_model_is_refused_before_any_request(make_gateway, provider, model):
    gateway = make_gateway()
    with pytest.raises(PaidCallRefused):
        gateway.ensure_free(ModelRef.parse(model))
    with pytest.raises(Unavailable):
        ask(gateway, models=[model])
    assert provider.requests == []


def test_a_free_name_with_a_price_is_refused(make_gateway, provider):
    provider.prices["particle-ai/particle-1:free"] = "0.0000001"
    with pytest.raises(Unavailable):
        ask(make_gateway(), models=["openrouter:particle-ai/particle-1:free"])
    assert provider.requests == []


def test_nvidias_trial_models_are_never_called(make_gateway, provider):
    """They are free, but only for trials, and NVIDIA may train on what it receives."""
    gateway = make_gateway(
        answer_models=["openrouter:nvidia/nemotron-3.5-super-vl:free"],
        embedding_model="openrouter:nvidia/nemotron-3.5-embed-1b:free",
    )
    with pytest.raises(Unavailable):
        ask(gateway)
    with pytest.raises(PaidCallRefused, match="trial"):
        gateway.embed(["text"], purpose="live")
    assert provider.requests == []


def test_visitors_are_told_every_company_that_receives_a_question():
    names = {"particle-ai": "Particle AI", "prime-intellect": "Prime Intellect"}
    config = Settings(_env_file=None)
    ladder = map(ModelRef.parse, config.answer_models)
    companies = {ref.model.split("/")[0] for ref in ladder if ref.provider == "openrouter"}
    searcher = ModelRef.parse(config.embedding_model).provider
    names[searcher] = {"cloudflare": "Cloudflare"}[searcher]
    companies.add(searcher)
    page = Path("web/components/Ask.tsx").read_text(encoding="utf-8")
    table = Path("docs/providers.md").read_text(encoding="utf-8")
    for name in ("OpenRouter", *(names[company] for company in companies)):
        assert name in page
        assert f"| {name}" in table
    assert "Not checked" not in table


def vectors(count):
    rows = [{"index": i, "embedding": [0.1, 0.2]} for i in range(count)]
    return httpx.Response(200, json={"data": rows})


def test_cloudflare_needs_the_owner_to_confirm_the_free_plan(make_gateway, provider):
    with pytest.raises(PaidCallRefused, match="CLOUDFLARE_ON_FREE_PLAN"):
        make_gateway(**CLOUDFLARE | {"cloudflare_on_free_plan": False}).embed(["a"], purpose="live")
    with pytest.raises(PaidCallRefused):
        make_gateway(**CLOUDFLARE).ensure_free(ModelRef("cloudflare", "@cf/some/paid-model"))
    with pytest.raises(Unavailable):
        make_gateway(**CLOUDFLARE | {"cloudflare_account_id": ""}).embed(["a"], purpose="live")
    assert provider.requests == []
    provider.replies = [vectors(2)]
    assert make_gateway(**CLOUDFLARE).embed(["a", "b"], purpose="live") == [[0.1, 0.2]] * 2
    path, body, key = provider.requests[0]
    assert path == f"/client/v4/accounts/{'0a' * 16}/ai/v1/embeddings"
    assert body == {"model": "@cf/baai/bge-m3", "input": ["a", "b"]}
    assert key == "Bearer cf-key"


def test_a_token_in_the_account_id_setting_is_never_sent_or_shown(make_gateway, provider):
    """The account ID is part of the address, which error messages and logs repeat."""
    token = "cfut_" + "x" * 48
    with pytest.raises(Unavailable, match="CLOUDFLARE_ACCOUNT_ID") as error:
        make_gateway(**CLOUDFLARE | {"cloudflare_account_id": token}).embed(["a"], purpose="live")
    assert token not in str(error.value)
    assert provider.requests == []


def test_cloudflare_never_gets_a_visitors_own_key(make_gateway, provider, conn):
    provider.replies = [vectors(1)]
    make_gateway(visitor_key="visitor", **CLOUDFLARE).embed(["a"], purpose="live")
    assert provider.requests[0][2] == "Bearer cf-key"
    used = conn.execute("SELECT provider, purpose, used FROM ai_budget").fetchall()
    assert used == [("cloudflare", "live", 1)]


@pytest.mark.parametrize(("code", "message", "error"), [
    (3036, "You have used up your daily free allocation of 10,000 neurons.", QuotaSpent),
    (3040, "Capacity temporarily exceeded, please try again.", Unavailable),
])  # fmt: skip
def test_a_used_up_cloudflare_day_is_told_from_a_busy_moment(
    make_gateway, provider, code, message, error
):
    reply = {"success": False, "errors": [{"code": code, "message": message}]}
    provider.replies = [httpx.Response(429, json=reply), vectors(1)]
    gateway = make_gateway(**CLOUDFLARE)
    with pytest.raises(error):
        gateway.embed(["a"], purpose="ingest")
    if error is QuotaSpent:
        with pytest.raises(QuotaSpent):
            gateway.embed(["a"], purpose="live")
        assert len(provider.requests) == 1
    else:
        assert gateway.embed(["a"], purpose="live")


def test_a_model_that_left_the_catalogue_is_refused(make_gateway, provider):
    del provider.prices["particle-ai/particle-1:free"]
    with pytest.raises(PaidCallRefused):
        make_gateway().ensure_free(ModelRef.parse("openrouter:particle-ai/particle-1:free"))


@pytest.mark.parametrize("pricing", [
    {}, {"prompt": "0"}, {"prompt": "0", "completion": "x"},
    {"prompt": "0", "completion": "0", "request": "0.01"},
])  # fmt: skip
def test_unclear_prices_count_as_paid(pricing):
    assert not parse_catalogue([{"id": "m", "pricing": pricing}])["m"].is_free


def test_every_request_forbids_a_paid_route(make_gateway, provider):
    provider.replies = ["fine"]
    assert ask(make_gateway()).value == "fine"
    sent = provider.chats[0]
    assert sent["provider"] == {
        "max_price": {"prompt": 0, "completion": 0}, "require_parameters": True,
    }  # fmt: skip
    assert sent["response_format"]["json_schema"]["strict"] is True


def test_a_model_that_reports_a_charge_is_switched_off(make_gateway, provider):
    charged = {"choices": [{"message": {"content": "x"}}], "usage": {"cost": 0.002}}
    provider.replies = [httpx.Response(200, json=charged)]
    gateway = make_gateway()
    with pytest.raises(PaidCallRefused):
        ask(gateway)
    with pytest.raises(PaidCallRefused):
        gateway.ensure_free(ModelRef.parse(gateway.config.answer_models[0]))


def test_groq_needs_the_owner_to_confirm_no_billing(make_gateway, provider):
    model = ["groq:openai/gpt-oss-120b"]
    with pytest.raises(Unavailable):
        ask(make_gateway(groq_api_key="g"), models=model)
    assert provider.requests == []
    provider.replies = ["ok"]
    assert ask(make_gateway(groq_api_key="g", groq_has_no_billing=True), models=model).value == "ok"
    with pytest.raises(PaidCallRefused):
        make_gateway(groq_api_key="g", groq_has_no_billing=True).ensure_free(
            ModelRef("groq", "some/paid-model")
        )


@pytest.mark.parametrize("failure", [
    httpx.Response(429, json={"error": {"message": "slow down"}}),
    httpx.Response(500, text="<html>"), httpx.ReadTimeout("late"),
    httpx.Response(200, json={"error": {"code": 502, "message": "upstream"}}),
    httpx.Response(200, json={"choices": []}),
])  # fmt: skip
def test_the_ladder_moves_down_once_per_failure(make_gateway, provider, failure):
    provider.replies = [failure, "second"]
    assert ask(make_gateway()).model == "openrouter:prime-intellect/intellect-4:free"
    assert len(provider.chats) == 2


def test_invalid_output_moves_down_the_ladder(make_gateway, provider):
    def digits(raw: str) -> int:
        return int(raw)

    provider.replies = ["not a number", "7"]
    reply = make_gateway().chat(ASK, SCHEMA, digits, purpose="live")
    assert reply.value == 7


def test_a_spent_day_skips_every_openrouter_model(make_gateway, provider):
    spent = {"error": {"message": "Rate limit exceeded: free-models-per-day"}}
    provider.replies = [httpx.Response(429, json=spent), "groq answered"]
    gateway = make_gateway(groq_api_key="g", groq_has_no_billing=True)
    assert ask(gateway).model == "groq:openai/gpt-oss-120b"
    assert len(provider.chats) == 2
    assert gateway.budget.remaining("openrouter", "ingest") == 0


def test_a_reset_hours_away_means_the_day_is_spent(make_gateway, provider):
    headers = {
        "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int((time.time() + 7200) * 1000)),
    }  # fmt: skip
    provider.replies = [httpx.Response(429, json={}, headers=headers)]
    with pytest.raises(QuotaSpent):
        ask(make_gateway())
    assert len(provider.chats) == 1


def test_the_allowance_is_enforced_per_purpose(make_gateway, provider):
    provider.replies = ["ok"] * 10
    gateway = make_gateway(free_requests_per_day=10)  # live gets 4 of 10
    for _ in range(4):
        ask(gateway)
    with pytest.raises(QuotaSpent) as spent:
        ask(gateway)
    assert spent.value.resets_at == next_reset()
    assert len(provider.chats) == 4
    assert ask(gateway, purpose="ingest").value == "ok"


def test_a_zero_quota_sends_nothing(make_gateway, provider):
    gateway = make_gateway(free_requests_per_day=0)
    with pytest.raises(QuotaSpent):
        ask(gateway)
    with pytest.raises(QuotaSpent):
        gateway.embed(["text"], purpose="live")
    assert provider.requests == []


def test_shares_can_never_add_up_to_more_than_the_quota():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, live_share=0.9, ingest_share=0.4)
    config = Settings(_env_file=None, free_requests_per_day=50)
    assert sum(config.allowance("openrouter", p) for p in ("live", "mcp", "ingest", "eval")) <= 50


def test_parallel_callers_cannot_overspend(conn, loaded):
    config = Settings(_env_file=None, free_requests_per_day=25)  # live gets 10

    def one(_: int) -> int:
        with db.connect(loaded) as own:
            try:
                Budget(own, config).reserve("openrouter", "live")
            except QuotaSpent:
                return 0
            return 1

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(one, range(30))) == 10


def test_a_connected_visitor_uses_their_own_key_and_quota(make_gateway, provider):
    provider.replies = ["ok"]
    gateway = make_gateway(visitor_key="their-key", free_requests_per_day=0,
                           groq_api_key="g", groq_has_no_billing=True)  # fmt: skip
    assert ask(gateway).value == "ok"
    assert provider.requests[0][2] == "Bearer their-key"
    with pytest.raises(Unavailable):  # never falls back to the owner's Groq key
        ask(gateway, models=["groq:openai/gpt-oss-120b"])


def test_groq_gets_the_shorter_messages(make_gateway, provider):
    gateway = make_gateway(groq_api_key="g", groq_has_no_billing=True)
    long = [{"role": "user", "content": "x" * 40_000}]
    model = ["groq:openai/gpt-oss-120b"]
    provider.replies = ["ok"]
    gateway.chat(long, SCHEMA, str, purpose="live", models=model, small=ASK)
    assert provider.chats[0]["messages"] == ASK
    with pytest.raises(Unavailable):
        gateway.chat(long, SCHEMA, str, purpose="live", models=model)


def test_the_daily_check_reports_models_to_act_on():
    today = next_reset().date()
    live = {
        "a": ModelInfo("a", True, True, None), "b": ModelInfo("b", False, True, None),
        "c": ModelInfo("c", True, True, today),
    }  # fmt: skip
    found = problems(["a", "b", "c", "gone"], live, today)
    assert [f.split()[0] for f in found] == ["b", "c", "gone"]


def test_thinking_is_off_unless_the_model_requires_it(make_gateway, provider):
    provider.thinkers = {"prime-intellect/intellect-4:free"}
    provider.replies = [httpx.Response(500, json={}), "ok"]
    ask(make_gateway())
    first, second = provider.chats
    assert first["reasoning"] == {"enabled": False}
    assert second["reasoning"]["effort"] == "low"
    assert second["max_tokens"] > first["max_tokens"]


@pytest.mark.parametrize(("wait", "models"), [("1", 1), ("30", 2), ("", 2)])
def test_a_busy_model_is_asked_again_only_after_a_short_pause(make_gateway, provider, wait, models):
    busy = httpx.Response(429, json={"error": {"message": "busy"}}, headers={"Retry-After": wait})
    provider.replies = [busy, "ok"]
    gateway, pauses = make_gateway(), []
    gateway.sleep = pauses.append
    assert ask(gateway).value == "ok"
    assert len({body["model"] for body in provider.chats}) == models
    assert pauses == ([1.0] if models == 1 else [])


def test_a_person_never_waits_for_the_whole_ladder(make_gateway, provider):
    gateway = make_gateway()
    gateway.ends = time.monotonic() + 1
    with pytest.raises(Unavailable, match="too long"):
        ask(gateway)
    assert provider.chats == []
