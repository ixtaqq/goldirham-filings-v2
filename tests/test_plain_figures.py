"""Which questions code answers alone, with the reported number, and which it must not."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from filings import facts as fin
from filings.answer import answer
from filings.companies import BY_CIK
from filings.facts import Fact
from filings.resolve import plain_figure
from filings.search import load_filings

JULY = "for the quarter ended July 26, 2026"


@pytest.fixture(scope="module")
def filings(loaded):
    from filings import db

    with db.connect(loaded) as conn:
        return load_filings(conn)


@pytest.mark.parametrize(("question", "name"), [
    (f"What was NVIDIA's revenue {JULY}, per its 10-Q for that quarter?", "revenue"),
    (f"What was NVIDIA's revenue {JULY}, and how did it compare with a year earlier?", "revenue"),
    ("By what percentage did Micron's revenue grow in fiscal 2025?", "revenue"),
    ("How much did Micron's sales go up in its fiscal 2025 10-K?", "revenue"),
    ("What was Micron's net loss in fiscal 2025?", "net income"),
    ("How much profit did Micron make in fiscal 2025?", "net income"),
    ("What were NVIDIA's total current assets as of July 26, 2026?", "current assets"),
    ("How much inventory does NVIDIA hold?", "inventory"),
    ("What was AMD's stock-based compensation expense in its latest 10-K?",
     "stock-based compensation expense"),
    ("What was Micron's income before income taxes in fiscal 2025?", "income before income taxes"),
    ("How much cash, cash equivalents and short-term investments does AMD have?",
     "cash and short-term investments"),
    ("What are AMD's cash and marketable securities?", "cash and short-term investments"),
])  # fmt: skip
def test_ordinary_wordings_are_plain(filings, question, name):
    found = plain_figure(question, filings)
    assert found is not None
    assert (found.concept, len(found.filings)) == (name, 1)


@pytest.mark.parametrize("question", [
    f"What was NVIDIA's Data Center revenue {JULY}?",
    f"What was NVIDIA's data center sales figure {JULY}?",
    f"What was NVIDIA's revenue from China {JULY}?",
    f"What was NVIDIA's expected revenue {JULY}?",
    "What is NVIDIA's revenue target?",
    "What was AMD's revenue excluding Xilinx in its latest 10-Q?",
    "What was AMD's adjusted net income in its latest 10-Q?",
    "How much did AMD spend on sales and marketing for Instinct?",
    "Why did AMD's inventory increase in its latest 10-Q?",
    "How many sales offices does AMD have?",
    "What was AMD's sales tax in its latest 10-Q?",
    "What was AMD's profit margin in its latest 10-Q?",
    "How many days of inventory does AMD hold?",
    "How much long-term cash and investments does AMD have?",
    "What was AWS revenue in Amazon's latest 10-Q?",
    "How many shares were NVIDIA's diluted earnings per share based on?",
])  # fmt: skip
def test_any_unexplained_word_means_it_is_not_plain(filings, question):
    assert plain_figure(question, filings) is None


def test_a_date_that_ends_no_period_does_not_pick_a_filing(filings):
    """Headcounts and share counts are often given as of a date weeks after the period."""
    from filings.resolve import resolve

    loose = resolve("How many shares did NVIDIA have as of August 21, 2026?", filings)
    assert (loose.status, loose.narrowed) == ("ok", False)
    exact = resolve("What did NVIDIA owe as of July 26, 2026?", filings)
    assert [str(f.period_end) for f in exact.filings] == ["2026-07-26"]


def test_the_sites_own_words_for_a_figure_find_that_figure(conn, make_gateway, provider):
    """If an answer says "inventory was $X as of July 26, 2026", asking for that must work."""
    asked = 0
    for filing in load_filings(conn):
        cik = next(c for c, company in BY_CIK.items() if company.ticker == filing.ticker)
        for name in fin.CONCEPTS:
            held = fin.load_facts(conn, cik, fin.tags(name))
            for fact in fin.pick(held, name, filing.period_end, None):
                if fact.length == "other":
                    continue
                when = fin.describe_period(fact)
                when = when if fact.length == "instant" else f"for the {when}"
                result = answer(conn, make_gateway(), f"What was {BY_CIK[cik].name}'s {name}"
                                f" {when}?")  # fmt: skip
                assert result.status == "answered", result.question
                assert result.claims[0].facts[0].value == str(fact.value), result.question
                asked += 1
    assert asked > 200
    assert provider.requests == []


# --- cash and short-term investments ------------------------------------------------------

END = date(2026, 6, 27)


def balance(concept, value, **more):
    held = Fact(2488, concept, concept, "USD", None, END, Decimal(value), "a", "10-Q", 2026, "Q2",
                END)  # fmt: skip
    return replace(held, **more)


CASH = balance("CashAndCashEquivalentsAtCarryingValue", 8)
SHORT = balance("ShortTermInvestments", 5)


def test_a_total_nobody_tags_is_added_up_from_one_balance_sheet():
    found = fin.cash_and_investments([CASH, SHORT], END)
    assert (found.value, found.worked_out_from) == (13, (CASH, SHORT))
    assert fin.how(found) == (
        "cash and cash equivalents plus short-term investments, both as of June 27, 2026"
    )


@pytest.mark.parametrize("held", [
    [CASH],
    [SHORT],
    [CASH, replace(SHORT, accession="another filing")],
    [CASH, replace(SHORT, period_end=date(2025, 12, 27))],
    [CASH, SHORT, replace(SHORT, concept="MarketableSecuritiesCurrent")],
])  # fmt: skip
def test_it_is_not_added_up_when_a_piece_is_missing_or_unclear(held):
    assert fin.cash_and_investments(held, END) is None


def test_the_calculated_total_shows_both_pieces(conn, make_gateway):
    result = answer(conn, make_gateway(), "How much cash, cash equivalents and short-term"
                    " investments does AMD have?")  # fmt: skip
    assert result.claims[0].text.startswith("AMD's cash and short-term investments were $13,111")
    assert "This is calculated: cash and cash equivalents plus" in result.claims[0].text
    assert len(result.claims[0].facts) == 2
