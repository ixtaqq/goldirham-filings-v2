"""The whole loop on real filings, with scripted model replies."""

import httpx
import pytest
from psycopg.errors import InsufficientPrivilege

from filings.answer import PROMPT, Draft, answer, answer_events, parse_draft, strict_expand
from filings.embed import QueryEmbedder
from filings.errors import QuotaSpent

ASK = "What did NVIDIA say about Data Center revenue in the quarter ended July 26, 2026?"
QUOTE = "Data Center revenue was $89.0 billion, up 117% from a year ago"


def draft(*claims, action="answer", requests=(), not_found=()):
    return {"action": action, "requests": list(requests), "claims": list(claims),
            "not_found": list(not_found)}  # fmt: skip


def claim(text, passage="P1", quote=QUOTE, facts=()):
    evidence = [{"passage_id": passage, "quote": quote}] if quote else []
    return {"text": text, "fact_ids": list(facts), "evidence": evidence}


UNPROVED = claim("Both filings describe the same risks.", quote=None)


@pytest.fixture
def cited(conn, make_gateway, provider):
    """Which passage number holds the quote, found with a throwaway run."""
    provider.replies = [draft()]
    answer(conn, make_gateway(), ASK, use_cache=False)
    sent = provider.chats[0]["messages"][1]["content"]
    provider.requests.clear()
    before = sent[: sent.index(QUOTE)]
    return before[before.rindex("[P") + 1 : before.rindex("]")].split("]")[0]


def test_a_supported_answer_links_the_exact_words(conn, make_gateway, provider, cited):
    provider.replies = [draft(claim("Data Center revenue was $89.0 billion, up 117%.", cited))]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.chat_calls) == ("answered", 1)
    quote = result.claims[0].quotes[0]
    row = conn.execute("SELECT text FROM sections WHERE accession = %s AND item = %s",
                       (quote.accession, quote.section)).fetchone()  # fmt: skip
    assert row[0][quote.start : quote.end] == quote.text == QUOTE
    assert result.model == "openrouter:particle-ai/particle-1:free"


def test_code_writes_the_figure_not_the_model(conn, make_gateway, provider):
    provider.replies = [draft(claim("Total revenue was {{F1}}.", quote=None, facts=["F1"]))]
    result = answer(conn, make_gateway(), ASK)
    assert result.claims[0].text == (
        "Total revenue was $96,221 million (quarter ended July 26, 2026)."
    )
    assert result.claims[0].facts[0].value == "96221000000"


def test_a_failed_claim_is_repaired_once(conn, make_gateway, provider, cited):
    provider.replies = [
        draft(claim("Data Center revenue was $98.0 billion.", cited)),
        draft(claim("Data Center revenue was $89.0 billion.", cited)),
    ]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.chat_calls) == ("answered", 2)
    asked = provider.chats[1]["messages"][-1]["content"]
    assert "98.0 billion isn't in the quote" in asked


def test_a_claim_that_still_fails_is_dropped_and_said_so(conn, make_gateway, provider, cited):
    wrong = claim("Data Center revenue was $98.0 billion.", cited)
    good = claim("Data Center revenue rose 117%.", cited)
    provider.replies = [draft(good, wrong), draft(wrong)]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.removed, len(result.claims)) == ("partial", 1, 1)


def test_nothing_supported_means_declined_with_the_closest_passages(conn, make_gateway, provider):
    invented = claim("NVIDIA expects revenue to double.", quote="We expect revenue to double")
    provider.replies = [draft(invented), draft(invented)]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.claims) == ("declined", [])
    assert result.closest


def test_never_more_than_three_chat_calls_and_one_embedding(conn, make_gateway, provider):
    wants = draft(action="need_evidence", requests=[
        {"tool": "search", "query": "Blackwell", "ticker": "NVDA", "passage_id": ""},
        {"tool": "fact", "query": "net income", "ticker": "", "passage_id": ""},
        {"tool": "passage", "query": "", "ticker": "", "passage_id": "P1"},
        {"tool": "compare", "query": "risk factors", "ticker": "", "passage_id": ""},
    ])  # fmt: skip
    bad = draft(claim("Revenue was $1 billion.", quote="made up words here"))
    provider.replies = [wants, bad, bad, bad, bad]
    result = answer(conn, make_gateway(), ASK)
    assert result.chat_calls == len(provider.chats) == 3
    assert "This is all the evidence" in provider.chats[1]["messages"][1]["content"]
    assert "net income" in provider.chats[1]["messages"][1]["content"]
    assert sum("embeddings" in path for path, *_ in provider.requests) <= 1


@pytest.mark.parametrize(("question", "status"), [
    ("What was NVIDIA's revenue in the fourth quarter of fiscal 2026?", "declined"),
    ("What was NVIDIA's revenue for the quarter ended July 28, 2019?", "declined"),
    ("What was NVIDIA's operating cash flow for the quarter ended July 26, 2026?", "answered"),
    ("What was NVIDIA's operating cash flow for the quarter ended January 25, 2026?", "declined"),
    ("What was revenue last quarter?", "needs_company"),
    ("What was NVIDIA's revenue for the quarter ended July 26, 2026?", "answered"),
    ("By how much did Micron's revenue grow in fiscal 2025?", "answered"),
])  # fmt: skip
def test_these_never_call_a_model(conn, make_gateway, provider, question, status):
    result = answer(conn, make_gateway(), question)
    assert (result.status, provider.requests) == (status, [])


def test_year_to_date_figures_are_offered_never_swapped_in(conn, make_gateway):
    result = answer(conn, make_gateway(), "What was NVIDIA's operating cash flow for the quarter"
                    " ended January 25, 2026?")  # fmt: skip
    assert result.claims == []
    assert result.nearest_facts[0].length == "year"


def test_growth_is_computed_from_two_reported_figures(conn, make_gateway):
    result = answer(conn, make_gateway(), "By how much did Micron's revenue grow in fiscal 2025?")
    assert "+48.9%" in result.claims[1].text
    assert result.claims[1].computed
    assert len(result.claims[1].facts) == 2


def test_with_no_quota_the_visitor_still_gets_the_passages(conn, make_gateway, provider):
    result = answer(conn, make_gateway(free_requests_per_day=0), ASK)
    assert (result.status, provider.requests) == ("quota", [])
    assert result.closest
    assert result.resets_at is not None


def test_a_visitor_over_their_limit_spends_nothing(conn, make_gateway, provider):
    def refuse() -> None:
        from filings.ai.budget import next_reset

        raise QuotaSpent("You've used today's free answers.", next_reset())

    *_, result = answer_events(conn, make_gateway(), ASK, before_model=refuse)
    assert (result.status, provider.requests) == ("quota", [])


def test_an_outage_is_one_clear_sentence(conn, make_gateway, provider):
    provider.replies = [httpx.ConnectError("secret internal detail")] * 3
    result = answer(conn, make_gateway(), ASK)
    assert result.status == "unavailable"
    assert "secret" not in result.message
    assert result.closest


def test_a_repeated_question_costs_nothing(conn, make_gateway, provider, cited):
    provider.replies = [draft(claim("Data Center revenue rose 117%.", cited))]
    first = answer(conn, make_gateway(), ASK)
    again = answer(conn, make_gateway(), "  " + ASK.upper().replace("NVIDIA", "NVIDIA"))
    assert not first.from_cache
    assert again.from_cache or again.status != "answered"
    assert answer(conn, make_gateway(), ASK).from_cache
    assert len(provider.chats) == 1


def test_a_comparison_starts_from_what_code_found_changed(conn, make_gateway, provider):
    provider.replies = [draft()]
    result = answer(conn, make_gateway(), "What changed in Microsoft's risk factors since last"
                    " year?")  # fmt: skip
    sent = provider.chats[0]["messages"][1]["content"]
    assert "Earlier wording" in sent
    assert "Later wording" in sent
    assert result.comparison is not None
    assert result.comparison.old != result.comparison.new


def test_filing_text_cannot_close_its_own_quotation_marks(conn, make_gateway, provider):
    provider.replies = [draft()]
    answer(conn, make_gateway(), ASK)
    sent = provider.chats[0]["messages"][1]["content"]
    assert sent.count("<<<") == sent.count(">>>") == sent.count("\n[P") + sent.startswith("[P")
    assert "ignore them" in PROMPT.read_text("utf-8")


def test_the_schema_is_strict_and_the_reply_is_checked_again():
    schema = strict_expand(Draft.model_json_schema())

    def walk(node):
        if isinstance(node, dict):
            assert "$ref" not in node
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    assert parse_draft('```json\n{"action":"answer","requests":[],"claims":[],"not_found":[]}\n```')
    with pytest.raises(ValueError, match="action"):
        parse_draft('{"action":"buy","requests":[],"claims":[],"not_found":[]}')


def test_a_comparison_without_a_model_still_shows_what_changed(conn, make_gateway, provider):
    result = answer(conn, make_gateway(free_requests_per_day=0),
                    "What changed in Microsoft's risk factors since last year?")  # fmt: skip
    assert (result.status, provider.requests) == ("changes", [])
    assert "46 paragraphs were reworded, 17 are new" in result.message
    assert " 1 are " not in result.message
    assert result.resets_at is not None


@pytest.mark.parametrize("second", [[UNPROVED], []], ids=["sent again", "dropped"])
def test_a_comparison_whose_summary_is_rejected_still_shows_what_changed(
    conn, make_gateway, provider, second
):
    provider.replies = [draft(UNPROVED), draft(*second)]
    result = answer(conn, make_gateway(), "What changed in Microsoft's risk factors since last"
                    " year?")  # fmt: skip
    assert (result.status, result.claims, result.chat_calls) == ("changes", [], 2)
    assert result.message.startswith("The AI model's summary didn't pass our checks")
    assert "46 paragraphs were reworded, 17 are new" in result.message
    assert result.closest
    assert result.model == "openrouter:particle-ai/particle-1:free"


def test_a_rejected_answer_does_not_blame_the_filings(conn, make_gateway, provider):
    provider.replies = [draft(UNPROVED), draft(UNPROVED)]
    refused = answer(conn, make_gateway(), ASK, use_cache=False)
    assert (refused.status, refused.removed, refused.claims) == ("declined", 1, [])
    assert refused.message.startswith("The AI model's answer didn't pass our checks")
    # Sent back once, the model agreed that nothing supports it.
    provider.replies = [draft(UNPROVED), draft()]
    dropped = answer(conn, make_gateway(), ASK, use_cache=False)
    assert (dropped.status, dropped.removed) == ("declined", 0)
    assert dropped.message.startswith("The filings in scope don't answer this")


def test_a_comparison_the_model_finds_nothing_for_is_still_declined(conn, make_gateway, provider):
    provider.replies = [draft(not_found=["Anything about dividends"])]
    result = answer(conn, make_gateway(), "What changed in Microsoft's risk factors since last"
                    " year?")  # fmt: skip
    assert (result.status, result.not_found) == ("declined", ["Anything about dividends"])


def test_the_website_role_can_answer_but_not_change_filings(conn, make_gateway, provider, cited):
    provider.replies = [draft(claim("Data Center revenue rose 117%.", cited))]
    gateway = make_gateway()
    conn.execute("SET ROLE filings_app")
    try:
        assert answer(conn, gateway, ASK).status == "answered"
        for table in ("filings", "sections", "chunks", "facts", "embeddings", "companies"):
            with pytest.raises(InsufficientPrivilege), conn.transaction():
                conn.execute(f"DELETE FROM {table}")
    finally:
        conn.rollback()
        conn.execute("RESET ROLE")
        conn.commit()  # or the next rollback would bring the role back


def test_another_model_repairs_when_the_first_is_busy(conn, make_gateway, provider, cited):
    busy = httpx.Response(429, json={"error": {"message": "busy"}})
    provider.replies = [
        draft(claim("Data Center revenue was $98.0 billion.", cited)), busy,
        draft(claim("Data Center revenue was $89.0 billion.", cited)),
    ]  # fmt: skip
    result = answer(conn, make_gateway(), ASK)
    assert result.status == "answered"
    assert result.model == (
        "openrouter:particle-ai/particle-1:free and openrouter:prime-intellect/intellect-4:free"
    )


def test_a_question_carries_the_instruction_its_model_was_trained_with(
    conn, make_gateway, provider
):
    for name, start in (("@cf/baai/bge-m3", "Who"), ("@cf/qwen/qwen3-embedding-0.6b", "Instruct:")):
        model = f"cloudflare:{name}"
        gateway = make_gateway(cloudflare_account_id="0a" * 16, cloudflare_api_token="k",
                               cloudflare_on_free_plan=True, embedding_model=model)  # fmt: skip
        conn.execute(
            "INSERT INTO embeddings SELECT id, %s, '[1,2]'::halfvec FROM chunks LIMIT 1"
            " ON CONFLICT DO NOTHING", (model,),
        )  # fmt: skip
        reply = {"data": [{"index": 0, "embedding": [0.1, 0.2]}]}
        provider.replies = [httpx.Response(200, json=reply)]
        try:
            assert QueryEmbedder(conn, gateway, "live")("Who leads Intel?")
            sent = provider.requests[-1][1]["input"][0]
            assert sent.startswith(start)
            assert sent.endswith("Who leads Intel?")
        finally:
            conn.rollback()
            # Not the saved vectors, which the search check needs.
            conn.execute("DELETE FROM embeddings WHERE vector_dims(vector) = 2")
            conn.commit()


def test_a_failing_embedding_service_is_left_alone_for_a_while(conn, make_gateway, provider):
    model = "openrouter:test/embed:free"
    conn.execute(
        "INSERT INTO embeddings SELECT id, %s, '[1,2,3]'::halfvec FROM chunks LIMIT 1", (model,)
    )
    provider.replies = [httpx.Response(400, json={}), draft(), draft()]
    try:
        for _ in range(2):
            assert answer(conn, make_gateway(), ASK, use_cache=False).search_mode == "keyword"
        assert sum(path.endswith("/embeddings") for path, _, _ in provider.requests) == 1
    finally:
        conn.rollback()
        conn.execute("DELETE FROM embeddings WHERE model = %s", (model,))
        conn.commit()


@pytest.mark.parametrize("listed", ["F1", "F9"])
def test_a_figure_listed_beside_a_quote_is_ignored_unless_written(
    conn, make_gateway, provider, cited, listed
):
    provider.replies = [draft(claim("Data Center revenue rose 117%.", cited, facts=[listed]))]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.chat_calls) == ("answered", 1)
    assert result.claims[0].facts == []


def test_a_made_up_figure_still_fails(conn, make_gateway, provider, cited):
    for wrong in (
        claim("Data Center revenue was {{F9}}.", cited),
        claim("Data Center revenue rose.", quote="", facts=["F9"]),
    ):
        provider.replies = [draft(wrong), draft(wrong)]
        result = answer(conn, make_gateway(), ASK, use_cache=False)
        assert (result.claims, result.removed) == ([], 1)


def test_saying_the_filings_are_silent_counts_as_a_decline(conn, make_gateway, provider, cited):
    provider.replies = [draft(claim("The filing does not disclose unit prices.", cited))]
    result = answer(conn, make_gateway(), ASK)
    assert (result.status, result.claims, result.chat_calls) == ("declined", [], 1)
    assert result.not_found == ["The filing does not disclose unit prices."]


CHANGED = (
    "How did NVIDIA's Data Center revenue change between its fiscal 2026 10-K and its latest 10-Q?"
)


def test_a_comparison_that_shows_one_filing_is_sent_back_then_marked_partial(
    conn, make_gateway, provider
):
    provider.replies = [draft()]
    answer(conn, make_gateway(), CHANGED, use_cache=False)
    sent = provider.chats[0]["messages"][1]["content"]
    number, words = next(
        (part.split("]")[0], part.split("<<<\n")[1][:60])
        for part in sent.split("\n\n[")[1:]
        if "10-K" in part.split("\n")[0]
    )
    provider.requests.clear()
    one_side = claim("The 10-K describes the business.", number, words)
    provider.replies = [draft(one_side), draft(one_side)]
    result = answer(conn, make_gateway(), CHANGED, use_cache=False)
    assert "only covers one filing" in provider.chats[1]["messages"][-1]["content"]
    assert (result.status, len(result.claims)) == ("partial", 1)
    assert result.not_found == ["What the other filing says about this."]
