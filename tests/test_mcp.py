"""The MCP server through a real client, and over HTTP as Claude reaches it."""

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client

from filings.mcp_server import mcp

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


def passages(**arguments):
    found = call("search_filings", **arguments)
    assert not found.is_error, found.content
    return found.structured_content["passages"]


def test_filters_are_exact():
    found = passages(query="supply constraints", ticker="nvda", form="10-K", limit=15)
    assert {(p["ticker"], p["form"]) for p in found} == {("NVDA", "10-K")}
    found = passages(query="supply constraints", ticker="NVDA", period_from="2026-07-01", limit=15)
    assert {p["period_end"] for p in found} == {"2026-07-26"}
    found = passages(query="supply constraints", ticker="NVDA", period_to="2026-07-01", limit=15)
    assert all(p["period_end"] <= "2026-07-01" for p in found)
    for section in ("risk factors", "1A", "II-1A"):
        found = passages(query="supply constraints", ticker="NVDA", section=section, limit=15)
        assert {p["section"] for p in found} == {"1A", "II-1A"}


def test_the_ticker_wins_over_a_company_the_query_only_mentions():
    found = passages(query="What does it say about competing with NVIDIA?", ticker="AMD")
    assert {p["ticker"] for p in found} == {"AMD"}


def test_a_section_with_nothing_in_it_is_not_swapped_for_another():
    assert passages(query="Mellanox zebra", ticker="NVDA", section="Mine safety disclosures") == []


def test_dates_search_every_filing_in_the_range():
    """A question for a figure means the newest filing, unless dates say otherwise."""
    asked = {"query": "revenue", "ticker": "NVDA", "limit": 15}
    assert len({p["period_end"] for p in passages(**asked)}) == 1
    asked = {"query": "NVIDIA revenue", "limit": 15}
    assert len({p["period_end"] for p in passages(**asked)}) == 1
    found = passages(**asked, period_from="2020-01-01")
    assert {p["period_end"] for p in found} == {"2026-01-25", "2026-07-26"}


@pytest.mark.parametrize(("arguments", "says"), [
    ({"ticker": "TSLA"}, "TSLA isn't covered. Covered tickers: NVDA, "),
    ({"ticker": "NVDA", "period_to": "2020-12-31"},
     "The index has no NVIDIA filing for a period that ended on or before 2020-12-31. Covered: 2,"
     " for periods that ended from 2026-01-25 to 2026-07-26."),
    ({"ticker": "NVDA", "form": "10-Q", "period_from": "2026-08-01", "period_to": "2026-09-01"},
     "no NVIDIA 10-Q for a period that ended on or after 2026-08-01 and on or before 2026-09-01."),
    ({"ticker": "NVDA", "period_from": "2026-08-01", "period_to": "2026-01-01"}, "is after"),
    ({"ticker": "NVDA", "section": "poetry"}, "No section is called 'poetry'. Use risk factors, "),
    ({"query": "supply constraints"}, "Which company do you mean?"),
])  # fmt: skip
def test_a_filter_that_fits_nothing_says_what_is_covered(arguments, says):
    result = call("search_filings", **{"query": "supply constraints", **arguments})
    assert result.is_error
    assert says in result.content[0].text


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
