"""Filing HTML to sections and passages."""

from itertools import pairwise

from hypothesis import given
from hypothesis import strategies as st

from filings.chunk import HARD_LIMIT, chunk_section, table_headings
from filings.parse import fiscal_focus, html_to_text, section_in, split_sections

PROSE = "We may face supply constraints that harm our business and results. " * 20


def test_cells_stay_in_order_on_one_line():
    html = """<table><tr><td>Revenue</td><td>$</td><td><div>96,221</div></td></tr>
    <tr><td></td><td>Gross&nbsp;margin</td><td>71.2</td><td>%</td></tr></table>"""
    assert html_to_text(html) == "Revenue | $ | 96,221\nGross margin | 71.2 | %"


def test_period_headings_survive_when_running_headers_are_dropped():
    page = """<p>Table of Contents</p><table><tr><td></td><td>Three Months Ended</td></tr>
    <tr><td>Jul 26, 2026</td><td>Jul 27, 2025</td></tr></table><p>12</p>"""
    text = html_to_text(page * 10)
    assert "Table of Contents" not in text
    assert text.count("Three Months Ended") == 10
    assert text.count("Jul 26, 2026 | Jul 27, 2025") == 10
    assert "12" not in text.split("\n")


def test_hidden_text_and_scripts_are_left_out():
    html = '<div style="display: none">secret</div><script>x()</script><p>Shown</p>'
    assert html_to_text(html) == "Shown"


def test_a_10k_is_split_by_its_body_headings_not_its_contents_page():
    toc = "Item 1. | Business\nItem 1A. | Risk Factors\nItem 7. | MD&A\n"
    body = f"Item 1. Business\n{PROSE}\nItem 1A. Risk Factors\n{PROSE}\nItem 7. MD&A\n{PROSE}"
    sections = split_sections(toc + body, "10-K")
    assert [s.item for s in sections] == ["1", "1A", "7"]
    assert all(len(s.text) > 1000 for s in sections)


def test_a_10q_keeps_its_two_item_ones_apart():
    text = (
        f"PART I\nItem 1. Financial Statements\n{PROSE}\nItem 2. MD&A\n{PROSE}\n"
        f"PART II\nItem 1. Legal Proceedings\n{PROSE}\nItem 1A. Risk Factors\n{PROSE}"
    )
    assert [s.item for s in split_sections(text, "10-Q")] == ["I-1", "I-2", "II-1", "II-1A"]


def test_statements_printed_after_the_last_item_belong_to_item_8():
    report = "Report of Independent Registered Public Accounting Firm"
    statements = f"{report}\nTo the Stockholders\n" + PROSE * 40
    front = f"Item 1. Business\n{PROSE}\nItem 1A. Risk Factors\n{PROSE}\nItem 7. MD&A\n{PROSE}\n"
    text = (
        f"{front}Item 8. Financial Statements\nSee Item 15.\n"
        f"Item 15. Exhibits\n{report} | 49\n{statements}"
    )
    found = {s.item: s.text for s in split_sections(text, "10-K")}
    assert found["8"].startswith("Item 8. Financial Statements\nSee Item 15.\n" + report + "\nTo")
    assert found["15"] == f"Item 15. Exhibits\n{report} | 49"
    # A filing that already has its statements in Item 8 is left alone.
    usual = f"{front}Item 8. Financial Statements\n{statements}\nItem 15. Exhibits\n{statements}"
    assert len({s.item: s.text for s in split_sections(usual, "10-K")}["15"]) > 30_000


def test_a_filing_without_item_headings_stays_whole_and_says_so():
    (only,) = split_sections("Our business\n" + PROSE, "10-K")
    assert (only.item, only.title) == ("all", "Whole filing")


# The contents list and headings of Intel's 10-Q for the quarter ended June 27, 2026.
OWN_TITLES = f"""Consolidated Condensed Statements of Operations | 3
Management's Discussion and Analysis (MD&A)
Risk Factors and Other Key Information
Risk Factors | 41
Exhibits | 43
Form 10-Q Cross-Reference Index | 44
Forward-Looking Statements
Consolidated Condensed Statements of Operations
{PROSE}
Legal Proceedings
A note about lawsuits.
Management's Discussion and Analysis
{PROSE}
Risk Factors and Other Key Information
Risk Factors
See our 10-K.
Quantitative and Qualitative Disclosures About Market Risk
Unchanged.
Controls and Procedures
Effective.
Issuer Purchases of Equity Securities
None.
Rule 10b5-1 Trading Arrangements
None.
Exhibits
Form 10-Q Cross-Reference Index
Item 1A. | Risk Factors | Page 41"""


def test_a_10q_that_names_its_parts_is_split_by_those_names():
    found = {s.item: s.text for s in split_sections(OWN_TITLES, "10-Q")}
    assert list(found) == ["I-1", "I-2", "II-1A", "I-3", "I-4", "II-2", "II-5", "II-6"]
    assert found["II-1A"] == "Risk Factors\nSee our 10-K."
    assert found["I-1"].endswith("A note about lawsuits.")
    assert found["I-2"].startswith("Management's Discussion and Analysis\nWe may")


def test_named_parts_are_only_used_when_they_can_be_trusted():
    no_index = OWN_TITLES.replace("Form 10-Q Cross-Reference Index | 44\n", "")
    no_discussion = OWN_TITLES.replace("Analysis\n", "Analysis of results\n")
    for text, form in ((no_index, "10-Q"), (no_discussion, "10-Q"), (OWN_TITLES, "10-K")):
        assert [s.item for s in split_sections(text, form)] == ["all"]


def test_fiscal_year_comes_from_the_cover_page():
    html = """<ix:nonNumeric name="dei:DocumentFiscalYearFocus" id="a">2027</ix:nonNumeric>
    <ix:nonNumeric name="dei:DocumentFiscalPeriodFocus" id="b"><span>Q2</span></ix:nonNumeric>"""
    focus = fiscal_focus(html)
    assert (focus.year, focus.period) == (2027, "Q2")
    assert fiscal_focus("<p>nothing</p>").year is None


def test_the_same_topic_has_different_items_in_each_form():
    assert section_in("risk factors", "10-Q") == "II-1A"
    assert section_in("1A", "10-Q") == "II-1A"
    assert section_in("II-1A", "10-K") == "1A"
    assert section_in("nonsense", "10-K") is None


def test_a_table_cut_in_two_keeps_its_column_headings():
    rows = "\n".join(f"Product {n} | {n},000 | {n},500" for n in range(200))
    text = f"Results\nThree Months Ended\nJul 26, 2026 | Jul 27, 2025\n{rows}"
    later = chunk_section(text)[1]
    assert table_headings(text, later.start, 400) == [
        "Three Months Ended", "Jul 26, 2026 | Jul 27, 2025",
    ]  # fmt: skip


lines = st.lists(st.text(st.sampled_from("ab .;|\t é"), max_size=400), max_size=30)


@given(lines)
def test_every_passage_is_an_exact_slice_and_nothing_is_lost(parts):
    text = "\n".join(parts)
    chunks = chunk_section(text, target=200, limit=300)
    assert all(text[c.start : c.end] == c.text for c in chunks)
    assert all(a.end <= b.start for a, b in pairwise(chunks))
    assert "".join("".join(c.text.split()) for c in chunks) == "".join(text.split())
    assert all(len(c.text) <= max(300, HARD_LIMIT) for c in chunks)
