"""The web API as a browser sees it."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

ORIGIN = {"Origin": "http://localhost:3000"}
ASK = "What did NVIDIA say about Data Center revenue in the quarter ended July 26, 2026?"
FIGURE = "What was NVIDIA's revenue for the quarter ended July 26, 2026?"


@pytest.fixture(scope="module")
def client(loaded):
    from filings import api

    with TestClient(api.app, raise_server_exceptions=False) as found:
        yield found


@pytest.fixture(autouse=True)
def _clean(conn):
    """Start each test with empty budgets and limits."""


def events(reply):
    blocks = [b for b in reply.text.replace("\r\n", "\n").split("\n\n") if "event:" in b]
    parsed = []
    for block in blocks:
        fields = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        parsed.append((fields["event"], json.loads(fields["data"])))
    return parsed


def test_a_question_streams_its_steps_then_the_answer(client):
    reply = client.post("/api/ask", json={"question": FIGURE}, headers=ORIGIN)
    assert reply.headers["content-type"].startswith("text/event-stream")
    found = events(reply)
    assert [name for name, _ in found] == ["stage", "answer"]
    assert "$96,221 million" in found[-1][1]["claims"][0]["text"]


def test_without_any_ai_key_the_product_still_answers_from_passages(client):
    name, result = events(client.post("/api/ask", json={"question": ASK}, headers=ORIGIN))[-1]
    assert name == "answer"
    assert result["status"] == "unavailable"
    assert result["closest"]


def ask_four_times(client):
    results = [events(client.post("/api/ask", json={"question": ASK}, headers=ORIGIN))[-1][1]
               for _ in range(4)]  # fmt: skip
    return [r["status"] for r in results]


def test_a_visitor_keeps_their_answers_when_no_model_was_asked(client):
    assert ask_four_times(client) == ["unavailable"] * 4


def test_each_visitor_has_a_daily_limit_and_no_address_is_stored(client, conn, monkeypatch):
    from filings import api

    class Reached(api.Gateway):
        """A provider was asked, and failed."""

        def __init__(self, *given, **named):
            super().__init__(*given, **named)
            self.sent = 1

    monkeypatch.setattr(api, "Gateway", Reached)
    assert ask_four_times(client) == ["unavailable"] * 3 + ["quota"]
    stored = conn.execute("SELECT who FROM rate_limits").fetchall()
    assert len(stored) == 1
    assert "testclient" not in stored[0][0]


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}])
def test_other_sites_cannot_ask_or_disconnect(client, headers):
    for path in ("/api/ask", "/api/disconnect"):
        assert client.post(path, json={"question": FIGURE}, headers=headers).status_code == 400


def test_evidence_marks_the_quoted_words(client):
    result = events(client.post("/api/ask", json={"question": ASK}, headers=ORIGIN))[-1][1]
    near = result["closest"][0]
    reply = client.get("/api/evidence", params={
        "accession": near["accession"], "section": near["section"], "start": near["start"] + 5,
        "end": near["start"] + 60,
    }).json()  # fmt: skip
    text = reply["passage"]["text"][reply["quote_start"] : reply["quote_end"]]
    assert text == near["text"][5:60]


def test_comparison_and_coverage(client):
    held = client.get("/api/coverage").json()
    microsoft = next(c for c in held["companies"] if c["ticker"] == "MSFT")
    years = [f["accession"] for f in microsoft["filings"] if f["form"] == "10-K"]
    found = client.get("/api/compare", params={"old": years[0], "new": years[1]}).json()
    assert found["old"]["period_end"] < found["new"]["period_end"]
    assert found["result"]["changes"][0]["pieces"]
    assert "Broadcom isn't indexed yet." in held["gaps"]
    wrong = client.get("/api/compare", params={"old": years[0], "new": "nope"})
    assert (wrong.status_code, "error" in wrong.json()) == (404, True)


def test_search_never_spends_quota(client, conn):
    reply = client.get("/api/search", params={"q": "Micron HBM supply"}).json()
    assert reply["mode"] == "keyword"
    assert reply["passages"]
    assert conn.execute("SELECT count(*) FROM ai_calls").fetchone()[0] == 0


def test_an_unexpected_failure_shows_one_sentence(client, monkeypatch):
    from filings import api

    def broken(*_):
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(api, "coverage", broken)
    reply = client.get("/api/coverage")
    assert reply.status_code == 500
    assert "hunter2" not in reply.text


def test_connecting_an_account_keeps_the_key_only_in_a_sealed_cookie(client, conn, monkeypatch):
    from filings import api

    start = client.get("/api/connect", follow_redirects=False)
    assert start.headers["location"].startswith("https://openrouter.ai/auth?callback_url=")
    assert "S256" in start.headers["location"]
    seen = {}

    def exchange(url, json, timeout):
        seen.update(json)
        return httpx.Response(200, json={"key": "sk-or-visitor-secret"})

    monkeypatch.setattr(api.httpx, "post", exchange)
    done = client.get("/api/connect/callback", params={"code": "abc"}, follow_redirects=False)
    cookie = next(c for c in done.headers.get_list("set-cookie") if c.startswith("filings_key"))
    assert "HttpOnly" in cookie
    assert "sk-or-visitor-secret" not in cookie
    assert seen["code_verifier"]
    assert client.get("/api/status").json()["connected"]
    tables = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    for (table,) in tables:
        row = conn.execute(f"SELECT count(*) FROM {table} t WHERE t::text LIKE '%visitor-secret%'")
        assert row.fetchone()[0] == 0
    conn.rollback()  # the test database serves one transaction at a time
    client.post("/api/disconnect", headers=ORIGIN)
    assert not client.get("/api/status").json()["connected"]


def test_a_callback_without_our_verifier_is_refused(client, monkeypatch):
    from filings import api

    client.cookies.clear()
    monkeypatch.setattr(api.httpx, "post", lambda *_, **__: pytest.fail("must not be called"))
    reply = client.get("/api/connect/callback", params={"code": "stolen"}, follow_redirects=False)
    assert reply.headers["location"].endswith("account=failed")


def test_only_our_website_can_say_who_the_visitor_is():
    from filings.api import address

    real = {
        "x-filings-proxy": "test-proxy-token",
        "x-filings-visitor": "1.2.3.4",
        "x-real-ip": "9.9.9.9",
    }
    assert address(real, "local") == "1.2.3.4"
    assert address({**real, "x-filings-proxy": "guess"}, "local") == "9.9.9.9"


def test_too_many_requests_are_turned_away():
    from filings.visitors import Throttle

    throttle = Throttle(3)
    assert [throttle.allow("a") for _ in range(4)] == [True, True, True, False]
    assert throttle.allow("b")
