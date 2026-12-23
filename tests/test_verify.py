"""Each check has a test for the exact mistake it exists to catch."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from filings.facts import Fact
from filings.search import Passage
from filings.verify import Claim, Evidence, Quote, check, figures, find_quote, without_absence

Q2 = date(2026, 7, 26)
TEXT = (
    "Three Months Ended | Nine Months Ended\n"
    "Data Center revenue was $89.0 billion, up 117% from a year ago.\n"
    "Net sales for the nine months were $24,037 million.\n"
    "We had approximately 42,000 employees."
)


def passage(text=TEXT, ticker="NVDA", company="NVIDIA", end=Q2, accession="A-1", **more):
    return Passage(
        ticker=ticker, company=company, form="10-Q", accession=accession, period_end=end,
        fiscal_year=2027, fiscal_period="Q2", section="I-2", section_title="MD&A", start=100,
        end=100 + len(text), text=text, source_url="https://www.sec.gov/x", **more,
    )  # fmt: skip


def fact(value=96_221_000_000, start=date(2026, 4, 27), end=Q2, cik=1045810, unit="USD"):
    return Fact(cik, "Revenues", "Revenues", unit, start, end, Decimal(value), "A-1", "10-Q",
                2027, "Q2", end)  # fmt: skip


def run(text, quote=None, evidence=None, references=(), passage_id="P1"):
    quotes = (Quote(passage_id, quote),) if quote else ()
    evidence = evidence or Evidence(passages={"P1": passage()}, references={"F1": (fact(),)})
    return check(Claim(text, quotes, tuple(references)), evidence)


REAL = "Data Center revenue was $89.0 billion, up 117% from a year ago."


def test_a_supported_claim_passes_with_exact_offsets():
    result = run("Data Center revenue was $89.0 billion, up 117%.", REAL)
    assert result.ok
    found = result.located[0]
    assert TEXT[found.start - 100 : found.end - 100] == REAL


@pytest.mark.parametrize(("text", "quote", "options", "problem"), [
    ("Revenue rose.", REAL, {"passage_id": "P9"}, "isn't one of the supplied passages"),
    ("Revenue was {{F7}}.", None, {}, "isn't one of the supplied figures"),
    ("Revenue rose.", "Data Center revenue was $98.0 billion", {}, "isn't in that passage"),
    ("Data Center revenue was $98.0 billion.", REAL, {}, "98.0 billion isn't in the quote"),
    ("Data Center revenue was $89.0 million.", REAL, {}, "89.0 million isn't in the quote"),
    ("It has 42,000 employees and 7 sites.", "We had approximately 42,000 employees.", {},
     "7 isn't in the quote"),
    ("Revenue rose.", None, {}, "no evidence"),
    ("Revenue rose.", "up 117%", {}, "too short"),
    ("Data Center revenue was $89.0 billion in the quarter ended April 26, 2026.", REAL, {},
     "April 26, 2026 doesn't match"),
    ("Data Center revenue was $89.0 billion in fiscal 2025.", REAL, {}, "Fiscal 2025"),
    ("Data Center revenue was $89.0 billion in the first quarter of fiscal 2027.", REAL, {},
     "isn't for the first quarter of fiscal 2027"),
    ("AMD's Data Center revenue was $89.0 billion.", REAL, {}, "another company"),
])  # fmt: skip
def test_each_mistake_is_caught(text, quote, options, problem):
    result = run(text, quote, **options)
    assert not result.ok
    assert problem in " ".join(result.problems)


def test_a_nine_month_total_cannot_be_given_as_the_quarters():
    nine = fact(24_037_000_000, start=date(2025, 10, 27))
    evidence = Evidence(passages={"P1": passage()}, references={"F1": (nine,)},
                        filing_facts=(nine,), length="quarter")  # fmt: skip
    quote = "Net sales for the nine months were $24,037 million."
    typed = run("Net sales were $24,037 million.", quote, evidence)
    assert "covers nine months" in " ".join(typed.problems)
    referenced = run("Net sales for the quarter were {{F1}}.", None, evidence, ["F1"])
    assert "covers nine months" in " ".join(referenced.problems)
    assert run("Net sales for the nine months were $24,037 million.", quote,
               Evidence({"P1": passage()}, {}, (nine,), "nine months")).ok  # fmt: skip


def test_a_table_figure_takes_the_scale_the_table_states():
    table = "Revenue | 96,221 | 81,615"
    held = passage(table, table_headings=["(In millions)", "Three Months Ended"])
    evidence = Evidence(passages={"P1": held}, references={})
    assert run("Revenue was $96,221 million.", table, evidence).ok
    assert not run("Revenue was $96,221 billion.", table, evidence).ok


def test_a_filing_outside_the_question_is_refused():
    evidence = Evidence({"P1": passage()}, {}, accessions=frozenset({"B-2"}))
    assert "isn't the filing asked about" in run("It rose 117%.", REAL, evidence).problems[0]


def test_a_comparison_needs_both_sides_unless_code_checked_the_other():
    old = passage("Supply is adequate for our needs today.", end=date(2025, 7, 27), accession="B-2")
    evidence = Evidence({"P1": passage("Supply is now constrained across our products."),
                         "P2": old}, {}, compares_filings=True)  # fmt: skip
    quote = "Supply is now constrained across our products."
    text = "The filing changed to say supply is constrained."
    assert "both filings" in run(text, quote, evidence).problems[0]
    both = Claim(text, (Quote("P1", quote), Quote("P2", old.text)))
    assert check(both, evidence).ok
    added = Evidence(evidence.passages, {}, compares_filings=True, one_sided=frozenset({"P1"}))
    assert run(text, quote, added).ok


def test_typed_figures_are_only_for_clients_that_write_their_own_text():
    text = "NVIDIA's revenue was $96.2 billion."
    given = {"passages": {}, "references": {"F1": (fact(),)}}
    assert not run(text, None, Evidence(**given), ["F1"]).ok
    assert run(text, None, Evidence(**given, typed_figures=True), ["F1"]).ok
    wrong = run("NVIDIA's revenue was $96.3 billion.", None,
                Evidence(**given, typed_figures=True), ["F1"])  # fmt: skip
    assert not wrong.ok


def test_dates_forms_and_items_are_not_amounts():
    text = "In fiscal 2026, Item 1A of the 10-K filed July 26, 2026 cites 42,000 people and 5.5%."
    assert [str(f.value) for f in figures(text)] == ["42000", "5.5"]


words = st.text(st.characters(codec="utf-8", exclude_categories=("Cs", "Cc")), min_size=1)


@given(before=words, quote=words.filter(lambda q: q.strip()), after=words)
def test_a_copied_quote_is_always_found(before, quote, after):
    text = f"{before} {quote} {after}"
    at = find_quote(quote, text)
    assert at is not None
    assert " ".join(text[at[0] : at[1]].split()).translate(STRAIGHT) == " ".join(
        quote.split()
    ).translate(STRAIGHT)


@given(st.lists(st.sampled_from(["supply", "demand", "“AI”", "it’s", "10%"]), min_size=4))
def test_spacing_and_curly_quotes_do_not_matter(parts):
    text = "  \n ".join(parts)
    assert find_quote(" ".join(parts).translate(STRAIGHT), text) is not None


@given(quote=st.text("abc ", min_size=3).filter(lambda q: q.strip()))
def test_a_quote_that_is_not_there_is_never_found(quote):
    assert find_quote(quote + "z", "abc cab bca " * 5) is None


STRAIGHT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def test_a_percent_sign_in_its_own_table_cell_counts():
    row = "Data Center | $ | 89,023 | $ | 41,096 | 18 | % | 117 | % | (3) | %"
    assert {(str(f.value), f.unit) for f in figures(row)} >= {("18", "%"), ("117", "%"), ("3", "%")}
    assert ("89023", "%") not in {(str(f.value), f.unit) for f in figures(row)}


def test_a_quote_shortened_with_dots_must_be_exact_in_every_piece():
    text = "Data Center revenue was $89.0 billion. Supply was tight. Demand rose across products."
    evidence = Evidence({"P1": passage(text)}, {})

    def says(quote):
        return run("NVIDIA describes supply and demand.", quote, evidence)

    joined = says("Supply was tight. ... Demand rose across products.")
    assert joined.ok
    assert [item.text for item in joined.located] == [
        "Supply was tight.", "Demand rose across products.",
    ]  # fmt: skip
    assert says("Data Center revenue … Demand rose across products").ok
    assert not says("Supply was tight. ... Demand fell across products.").ok
    assert not says("Supply was tight. ... rose").ok


def test_a_quote_cannot_prove_that_something_is_missing():
    text = "The filing does not disclose average selling prices."
    assert not run(text, "Supply is now constrained across our products.",
                   Evidence({"P1": passage("Supply is now constrained across our products.")}, {})
                   ).ok  # fmt: skip
    said = "We do not disclose average selling prices for any product."
    assert run(text, said, Evidence({"P1": passage(said)}, {})).ok


def test_a_short_month_in_a_table_heading_is_the_same_date():
    held = passage("Data Center | 89,023 | 41,096 | 117 | %\n($ in millions)",
                   table_headings=("Jul 26, 2026 | Jul 27, 2025",))  # fmt: skip
    text = "Data Center revenue was up 117% from $41,096 million in the quarter ended {}, 2025."
    for month, fine in (("July 27", True), ("June 27", False)):
        checked = run(text.format(month), "Data Center | 89,023 | 41,096 | 117 | %",
                      Evidence({"P1": held}, {}))  # fmt: skip
        assert checked.ok is fine, checked.problems


def test_only_the_clause_about_what_is_missing_is_dropped():
    text = "The 10-Q added a warning about power; the 10-K did not mention it."
    kept = without_absence(Claim(text, ()))
    assert kept
    assert kept.text == "The 10-Q added a warning about power."
    assert without_absence(Claim("The 10-K did not mention it.", ())) is None


def test_saying_a_filing_added_or_kept_wording_needs_the_other_filing():
    words = "Delays could reduce our revenue and harm our business."
    old = passage(words, end=date(2026, 1, 25), accession="A-0")
    both = Evidence({"P1": passage(words), "P2": old}, {}, compares_filings=True)
    added = "The 10-Q added new risk language about delays."
    kept = "The 10-Q retained the 10-K's warning about delays."
    assert not run(added, words, both).ok
    assert not run(kept, words, both).ok
    # Code found the paragraph in one filing only: that proves an addition, not a repeat.
    one_sided = Evidence(both.passages, {}, compares_filings=True, one_sided=frozenset({"P1"}))
    assert run(added, words, one_sided).ok
    assert not run(kept, words, one_sided).ok
    assert check(Claim(kept, (Quote("P1", words), Quote("P2", words))), both).ok
