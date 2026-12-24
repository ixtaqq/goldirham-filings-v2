"""Working out which filings a question means, on the 11 real filings in the fixture."""

from dataclasses import replace
from datetime import date

import pytest

from filings import facts as fin
from filings.resolve import Filing, is_plain_figure, resolve, without_filing
from filings.search import load_filings


@pytest.fixture(scope="module")
def filings(loaded):
    from filings import db

    with db.connect(loaded) as conn:
        return load_filings(conn)


@pytest.mark.parametrize(("question", "kind", "found"), [
    ("What was NVIDIA's revenue for the quarter ended July 26, 2026?", "figure",
     [("NVDA", "10-Q", "2026-07-26")]),
    ("What was NVDA's revenue in Q2 fiscal 2027?", "figure", [("NVDA", "10-Q", "2026-07-26")]),
    ("What was Micron's net income in fiscal 2025?", "figure", [("MU", "10-K", "2025-08-28")]),
    ("What changed in Microsoft's risk factors since last year?", "comparison",
     [("MSFT", "10-K", "2025-06-30"), ("MSFT", "10-K", "2026-06-30")]),
    ("What changed in Microsoft's risk factors between its fiscal 2025 and fiscal 2026 10-Ks?",
     "comparison", [("MSFT", "10-K", "2025-06-30"), ("MSFT", "10-K", "2026-06-30")]),
    ("What are AMD's risk factors in its latest 10-Q?", "text", [("AMD", "10-Q", "2026-06-27")]),
])  # fmt: skip
def test_the_right_filings_are_chosen(filings, question, kind, found):
    scope = resolve(question, filings)
    assert (scope.status, scope.kind) == ("ok", kind)
    assert [(f.ticker, f.form, str(f.period_end)) for f in scope.filings] == found


@pytest.mark.parametrize("question", [
    "What was NVIDIA's revenue in fiscal 2019?",
    "What was Micron's revenue for the quarter ended May 30, 2019?",
    "What did Broadcom say about VMware in its latest 10-K?",
    "What is NVIDIA's revenue forecast for fiscal 2029?",
])  # fmt: skip
def test_a_period_nobody_filed_is_declined(filings, question):
    assert resolve(question, filings).status == "not_filed"


def test_a_fourth_quarter_is_declined_and_offers_the_year(filings):
    scope = resolve("What was NVIDIA's revenue in the fourth quarter of fiscal 2026?", filings)
    assert scope.status == "not_filed"
    assert "10-K for the year ended January 25, 2026" in scope.message


def test_a_question_without_a_company_asks_which(filings):
    assert resolve("How much was revenue last quarter?", filings).status == "needs_company"
    # Ordinary words aren't companies: "meta" in lower case, or "mu" inside a sentence.
    assert resolve("What are the meta risks here?", filings).status == "needs_company"


def test_segment_figures_are_not_answered_with_the_company_total(filings):
    for question in ("What was NVIDIA's Data Center revenue last quarter?",
                     "What was NVIDIA's revenue from China in its latest 10-Q?"):  # fmt: skip
        assert not is_plain_figure(question, resolve(question, filings))


@pytest.mark.parametrize(("question", "ticker"), [
    ("What was AWS revenue for the quarter ended June 30, 2026?", "AMZN"),
    ("What was Azure revenue for the fiscal year ended June 30, 2026?", "MSFT"),
])  # fmt: skip
def test_a_part_that_names_its_company_is_still_only_a_part(question, ticker):
    """The live site once answered these with all of Amazon's and all of Microsoft's revenue."""
    end = date(2026, 6, 30)
    held = Filing("x", ticker, "10-K" if ticker == "MSFT" else "10-Q", end, end, 2026, None)
    scope = resolve(question, [held])
    assert (scope.tickers, scope.kind) == ([ticker], "figure")
    assert not is_plain_figure(question, scope)


def test_periods_and_lengths_pick_the_right_figure(conn):
    held = fin.load_facts(conn, 6951, fin.CONCEPTS["revenue"])
    end = date(2026, 7, 26)
    quarter = fin.pick(held, "revenue", end, "quarter")
    nine = fin.pick(held, "revenue", end, "nine months")
    assert [f.length for f in quarter + nine] == ["quarter", "nine months"]
    assert quarter[0].value < nine[0].value
    assert fin.change(quarter[0], nine[0]) is None


def test_figures_are_shown_exactly():
    from decimal import Decimal

    assert fin.display_value(Decimal(96_221_000_000), "USD") == "$96,221 million"
    assert fin.display_value(Decimal(-1_234_567), "USD") == "-$1,234,567"
    assert fin.display_value(Decimal("24.67"), "USD/shares") == "$24.67 per share"


@pytest.fixture
def two_quarters(filings):
    """The saved set has one 10-Q for most companies, so add the quarter before."""
    newest = next(f for f in filings if f.ticker == "NVDA" and f.form == "10-Q")
    before = replace(newest, accession="earlier", period_end=date(2026, 4, 26), fiscal_period="Q1")
    return [*(f for f in filings if f.ticker == "NVDA" and f.form == "10-K"), before, newest]


@pytest.mark.parametrize("question", [
    "What changed in NVIDIA's risk factors since the last quarter?",
    "What changed in NVIDIA's risk factors since last quarter?",
    "What changed in NVIDIA's risk factors since the previous 10-Q?",
    "What changed in NVIDIA's latest 10-Q?",
    "How did NVIDIA's revenue change since last quarter?",
])  # fmt: skip
def test_since_last_quarter_compares_the_newest_two(two_quarters, question):
    scope = resolve(question, two_quarters)
    assert scope.kind == "comparison"
    assert [(f.form, str(f.period_end)) for f in scope.filings] == [
        ("10-Q", "2026-04-26"), ("10-Q", "2026-07-26"),
    ]  # fmt: skip


def annual(ticker, year, end):
    return Filing(accession=f"{ticker}-{year}", ticker=ticker, form="10-K", period_end=end,
                  filed_at=end, fiscal_year=year, fiscal_period="FY")  # fmt: skip


@pytest.fixture
def three_years():
    """Annual reports whose years end in December, June and January, and one newer 10-Q."""
    newer = Filing(accession="q", ticker="INTC", form="10-Q", period_end=date(2026, 9, 26),
                   filed_at=date(2026, 10, 30), fiscal_year=2026, fiscal_period="Q3")  # fmt: skip
    return [
        newer,
        annual("INTC", 2025, date(2025, 12, 27)), annual("INTC", 2024, date(2024, 12, 28)),
        annual("MSFT", 2025, date(2025, 6, 30)), annual("NVDA", 2025, date(2025, 1, 26)),
    ]  # fmt: skip


@pytest.mark.parametrize(("question", "chosen", "note"), [
    ("What was Intel's revenue in 2025?", ["INTC-2025"], ""),
    ("What was Intel's revenue for the full year 2024?", ["INTC-2024"], ""),
    ("How much did Intel spend on research and development during 2025?", ["INTC-2025"], ""),
    ("How did Intel's revenue change from 2024 to 2025?", ["INTC-2024", "INTC-2025"], ""),
    ("What was Microsoft's net income in 2025?", ["MSFT-2025"],
     "Microsoft's fiscal 2025 ended June 30, 2025."),
    ("What was NVIDIA's revenue in 2025?", ["NVDA-2025"],
     "NVIDIA's fiscal 2025 ended January 26, 2025. Most of calendar 2025 is in its fiscal 2026."),
])  # fmt: skip
def test_a_year_on_its_own_means_that_fiscal_year(three_years, question, chosen, note):
    scope = resolve(question, three_years)
    assert ([f.accession for f in scope.filings], scope.note) == (chosen, note)
    assert is_plain_figure(question, scope) is (len(chosen) == 1)


def test_a_year_nobody_filed_is_not_swapped_for_the_newest_report(three_years):
    scope = resolve("What was Intel's revenue in 2019?", three_years)
    assert (scope.status, scope.filings) == ("not_filed", [])


@pytest.mark.parametrize("question", [
    "How much long-term debt does Intel have due in 2027?",
    "What revenue does Intel expect in 2027?",
    "What was Intel's net income for the first nine months of 2026?",
    "What does Intel say about its factories in 2025?",
])  # fmt: skip
def test_other_years_do_not_pick_an_annual_report(three_years, question):
    scope = resolve(question, three_years)
    assert (scope.status, scope.filings[0].accession, scope.note) == ("ok", "q", "")


def test_a_year_that_the_chosen_filing_is_not_for_is_no_plain_figure(three_years):
    question = "What was Intel's revenue in 2025 in its latest 10-Q?"
    assert not is_plain_figure(question, resolve(question, three_years))


@pytest.fixture
def after_a_year_end(two_quarters):
    """The newest filing is a 10-K, as Broadcom's was in December 2026."""
    annual = replace(two_quarters[-1], accession="annual", form="10-K", fiscal_period="FY",
                     period_end=date(2026, 10, 25))  # fmt: skip
    return [*two_quarters, annual]


@pytest.mark.parametrize("question", [
    "What changed in NVIDIA's risk factors since last quarter?",
    "What changed at NVIDIA since the last quarter?",
    "How did NVIDIA's inventory change since last quarter?",
    "How did NVIDIA's goodwill change since last quarter?",
])  # fmt: skip
def test_since_last_quarter_includes_a_new_annual_report(after_a_year_end, question):
    scope = resolve(question, after_a_year_end)
    assert scope.kind == "comparison"
    assert [(f.form, str(f.period_end)) for f in scope.filings] == [
        ("10-Q", "2026-07-26"), ("10-K", "2026-10-25"),
    ]  # fmt: skip
    assert scope.note == (
        "NVIDIA's newest report is its 10-K, so this compares it with the 10-Q before it."
    )


@pytest.mark.parametrize("figure", [
    "revenue", "sales", "profit", "net loss", "interest expense", "inventory and sales",
])  # fmt: skip
def test_a_year_is_never_compared_with_a_quarter(after_a_year_end, figure):
    scope = resolve(f"How did NVIDIA's {figure} change since last quarter?", after_a_year_end)
    assert [(f.form, str(f.period_end)) for f in scope.filings] == [
        ("10-Q", "2026-04-26"), ("10-Q", "2026-07-26"),
    ]  # fmt: skip
    assert "no separate figure for the last quarter" in scope.note


@pytest.mark.parametrize("question", [
    "What changed in NVIDIA's risk factors since the previous 10-Q?",
    "What changed in NVIDIA's latest 10-Q?",
])  # fmt: skip
def test_a_question_about_10_qs_still_compares_10_qs(after_a_year_end, question):
    scope = resolve(question, after_a_year_end)
    assert ([f.form for f in scope.filings], scope.note) == (["10-Q", "10-Q"], "")


@pytest.mark.parametrize("question", [
    "What was NVIDIA's revenue last quarter?",
    "What did NVIDIA say about export controls last quarter?",
    "How did NVIDIA's Data Center revenue change in its latest 10-Q?",
])  # fmt: skip
def test_last_quarter_alone_means_the_newest_one(two_quarters, question):
    assert [str(f.period_end) for f in resolve(question, two_quarters).filings] == ["2026-07-26"]


@pytest.mark.parametrize(("question", "left"), [
    ("How long do customers take to pay KLA, in its 10-Q for the quarter ended March 31, 2026?",
     "How long do customers take to pay KLA?"),
    ("How fast is Azure growing, according to Microsoft's fiscal 2026 10-K?",
     "How fast is Azure growing, according to Microsoft's?"),
    ("What deals do AMD (10-K for the year ended December 27, 2025) and Microsoft (10-K for the"
     " year ended June 30, 2026) have?", "What deals do AMD and Microsoft have?"),
    ("How many people work at Alphabet?", "How many people work at Alphabet?"),
    ("Intel 10-K for fiscal 2025", "Intel 10-K for fiscal 2025"),
])  # fmt: skip
def test_the_words_that_only_pick_a_filing_are_left_out(question, left):
    assert without_filing(question) == left
