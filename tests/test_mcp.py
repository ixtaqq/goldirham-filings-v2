"""The MCP server through a real client, and over HTTP as Claude reaches it."""

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client

from filings import facts as fin
from filings.mcp_server import _concept, mcp

QUOTE = "Data Center revenue was $89.0 billion, up 117% from a year ago"


@pytest.fixture(autouse=True)
def _clean(conn):
    """Load the database and start with empty budgets."""


def call(tool, /, **arguments):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, arguments)

    return anyio.run(run)


def test_there_are_six_tools_and_all_are_read_only():
    async def run():
        async with Client(mcp) as client:
            return (await client.list_tools()).tools, client.instructions

    tools, instructions = anyio.run(run)
    assert {t.name for t in tools} == {
        "list_coverage", "search_filings", "get_passage", "get_financial_fact", "compare_filings",
        "check_answer",
    }  # fmt: skip
    assert all(t.annotations.read_only_hint and t.output_schema and t.description for t in tools)
    assert "check_answer" in instructions


def test_search_draft_check_reply(conn):
    found = call("search_filings", query="NVIDIA Data Center revenue quarter ended July 26, 2026",
                 limit=10).structured_content  # fmt: skip
    passage = next(p for p in found["passages"] if QUOTE in p["text"])
    good = {"text": "NVIDIA's Data Center revenue was $89.0 billion.",
            "quotes": [{"passage_id": passage["passage_id"], "quote": QUOTE}]}  # fmt: skip
    bad = {**good, "text": "NVIDIA's Data Center revenue was $98.0 billion."}
    checked = call("check_answer", claims=[good, bad]).structured_content
    assert [c["passed"] for c in checked["claims"]] == [True, False]
    assert "98.0 billion" in checked["claims"][1]["problems"][0]
    assert conn.execute("SELECT count(*) FROM ai_calls").fetchone()[0] == 0


def test_figures_can_be_cited_and_a_wrong_length_is_caught():
    found = call("get_financial_fact", ticker="AMAT", name="revenue", period_end="2026-07-26")
    lengths = {f["length"]: f["display"] for f in found.structured_content["facts"]}
    assert lengths == {"quarter": "$9,115 million", "nine months": "$24,037 million"}
    fact = {"ticker": "AMAT", "name": "revenue", "period_end": "2026-07-26",
            "length": "nine months"}  # fmt: skip
    claim = {"text": "Applied Materials' revenue was $24.0 billion for the quarter.",
             "facts": [fact]}  # fmt: skip
    checked = call("check_answer", claims=[claim]).structured_content
    assert "covers nine months" in checked["claims"][0]["problems"][0]


@pytest.mark.parametrize("name", list(fin.CONCEPTS))
def test_every_name_a_figure_goes_by_finds_that_figure(name):
    assert _concept(name) == _concept(f"Total {name}") == name


@pytest.mark.parametrize(("name", "concept"), [
    ("operating profit", "operating income"),
    ("cost of sales", "cost of revenue"),
    ("Net income (loss)", "net income"),
    ("Operating income (loss)", "operating income"),
    ("net loss", "net income"),
    ("Provision for income taxes", "income tax expense"),
    ("GAAP diluted EPS", "diluted earnings per share"),
    ("Earnings per share (diluted)", "diluted earnings per share"),
    ("NVIDIA quarterly sales", "revenue"),
    ("R&D spending", "research and development expense"),
    ("Capex", "capital expenditures"),
])  # fmt: skip
def test_other_words_for_a_figure_are_understood(name, concept):
    assert _concept(name) == concept


@pytest.mark.parametrize("name", [
    "profit margin", "gross profit margin", "sales tax", "deferred revenue", "revenue growth",
    "increase in revenue", "revenue per employee", "inventory turnover", "net income per share",
    "non-GAAP net income", "goodwill impairment", "deferred income taxes", "AWS revenue",
    "earnings per share (basic and diluted)", "sales and revenue tax", "revenue loss",
    "goodwill loss", "inventory provision", "diluted revenue", "revenue expense",
    "income tax loss",
])  # fmt: skip
def test_a_name_with_words_left_over_is_not_the_nearest_figure(name):
    assert _concept(name) is None


def test_a_reported_total_is_not_worked_out_a_second_time(conn):
    ends = conn.execute(
        "SELECT c.ticker, f.period_end FROM facts f JOIN companies c USING (cik)"
        " WHERE f.concept = 'CashCashEquivalentsAndShortTermInvestments' AND f.period_end IN"
        " (SELECT period_end FROM filings WHERE cik = c.cik) GROUP BY 1, 2"
    ).fetchall()
    conn.rollback()  # the local test database serves one transaction at a time
    assert ends
    for ticker, end in ends:
        found = call("get_financial_fact", ticker=ticker, name="cash and short-term investments",
                     period_end=str(end)).structured_content  # fmt: skip
        assert [f["calculated"] for f in found["facts"]] == [""], (ticker, end)


def test_a_part_nobody_reports_fails_that_claim_only():
    fact = {"ticker": "AMAT", "name": "revenue", "period_end": "2026-07-26", "length": "quarter"}
    good = {"text": "Applied Materials' revenue was $9,115 million.", "facts": [fact]}
    bad = {"text": "Applied Materials' Rocket revenue was $5 million.",
           "facts": [{**fact, "part": "Rockets"}]}  # fmt: skip
    checked = call("check_answer", claims=[bad, good]).structured_content
    assert [c["passed"] for c in checked["claims"]] == [False, True]
    assert "gives no figures for 'Rockets'" in checked["claims"][0]["problems"][0]


def test_a_missing_fourth_quarter_says_what_is_reported():
    found = call("get_financial_fact", ticker="NVDA", name="revenue", period_end="2026-01-25",
                 length="quarter").structured_content  # fmt: skip
    assert found["facts"] == []
    assert "Reported lengths: year" in found["note"]


@pytest.mark.parametrize(("name", "arguments", "says"), [
    ("search_filings", {"query": "revenue last quarter"}, "Which company do you mean?"),
    ("get_passage", {"passage_id": 999999999}, "no passage with that id"),
    ("get_financial_fact", {"ticker": "TSLA", "name": "revenue"}, "isn't covered"),
    ("get_financial_fact", {"ticker": "NVDA", "name": "vibes"}, "Use one of these names"),
    ("compare_filings", {"first_accession": "a", "second_accession": "b"}, "isn't in the index"),
])  # fmt: skip
def test_mistakes_get_one_useful_sentence(name, arguments, says):
    result = call(name, **arguments)
    assert result.is_error
    assert says in result.content[0].text


def test_long_input_is_refused():
    assert call("search_filings", query="NVIDIA " * 200).is_error


def test_it_answers_over_http_at_the_public_path(loaded):
    from filings import api

    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }}  # fmt: skip
    headers = {"Accept": "application/json, text/event-stream"}
    # The session manager runs once per process, so this uses a fresh one.
    app = mcp.streamable_http_app(stateless_http=True, json_response=True, host="testserver")
    with TestClient(app) as client:
        reply = client.post("/mcp", json=body, headers=headers)
    assert reply.status_code == 200, reply.text
    assert reply.json()["result"]["serverInfo"]["name"] == "goldirham-filings"
    assert any(getattr(r, "path", None) == "" for r in api.app.routes)
