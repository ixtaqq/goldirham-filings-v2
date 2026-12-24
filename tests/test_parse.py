"""Filing HTML to sections and passages."""

from itertools import pairwise

import pytest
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


# The contents list, headings and index of Intel's annual reports, shortened. The real ones put
# the parts in a different order each year.
ANNUAL = f"""UNITED STATES
Organization of Our Form 10-K
The order of content in our Form 10-K differs. See "Form 10-K Cross-Reference Index" below.
Forward-Looking Statements | 1
Availability of Company Information | 2
Our Strategy | 3
Management's Discussion and Analysis
Operating Segment Results | 5
Properties | 7
Quantitative and Qualitative Disclosures About Market Risk | 8
Critical Accounting Estimates | 9
Risk Factors and Other Key Information
Risk Factors | 10
Sales and Marketing | 12
Market for Our Common Stock | 13
Rule 10b5-1 Trading Arrangements | 13
Financial Statements and Supplemental Details
Key Terms | 19
Controls and Procedures | 20
Exhibits | 21
Form 10-K Cross-Reference Index | 22
Forward-Looking Statements
We may be wrong.
Availability of Company Information
See www.intc.com.
Our Strategy
We make chips. Sales and Marketing
Management's Discussion and Analysis
{PROSE}
Properties
Two factories.
Quantitative and Qualitative Disclosures About Market Risk
Currencies move.
Critical Accounting Estimates
Inventory is an estimate.
Risk Factors and Other Key Information
Risk Factors
{PROSE}
Sales and Marketing
We sell to laptop makers.
Market for Our Common Stock
Nasdaq.
Rule 10b5-1 Trading Arrangements
None.
Financial Statements and Supplemental Details
Net revenue | $ | 53,101
Key Terms
A wafer is round.
Controls and Procedures
Effective.
Exhibits
A list.
Form 10-K Cross-Reference Index
Item Number | Item
Part I
Item 1. | Business:
General development of business | Pages 2-4, 12
Item 1A. | Risk Factors | Pages 10-11
Item 2. | Properties | Page 7
Item 3. | Legal Proceedings | Pages 17-18
Part II
Item 5. | Market for Registrant's Common Equity | Pages 13
Item 7. | Management's Discussion and Analysis:
Results of operations | Pages 5-6
Critical accounting estimates | Page 9
Item 7A. | Quantitative and Qualitative Disclosures About Market Risk | Pages 8
Item 8. | Financial Statements and Supplementary Data | Pages 14-19
Item 9A. | Controls and Procedures | Page 20
Part IV
Item 15. | Exhibits | Pages 14-19, 21
Signatures | Page 23"""


def test_an_annual_report_that_names_its_parts_is_split_by_its_own_index():
    found = {s.item: s.text for s in split_sections(ANNUAL, "10-K")}
    assert list(found) == ["1", "1A", "2", "5", "7", "7A", "8", "9A", "9B", "15"]
    # Printed in two places, and kept in one section.
    assert found["1"].startswith("Availability of Company Information")
    assert found["1"].endswith("Sales and Marketing\nWe sell to laptop makers.")
    assert found["7"].endswith("Critical Accounting Estimates\nInventory is an estimate.")
    assert "Currencies" not in found["7"]
    assert found["1A"].startswith("Risk Factors and Other Key Information\nRisk Factors\nWe may")
    assert found["2"] == "Properties\nTwo factories."
    assert found["8"].endswith("Key Terms\nA wafer is round.")


@pytest.mark.parametrize(("old", "new"), [
    # no index in the contents, or no index at all
    ("Form 10-K Cross-Reference Index | 22\n", ""),
    ("Form 10-K Cross-Reference Index\nItem Number", "Index\nItem Number"),
    # the index puts market risk on another page
    ("About Market Risk | Pages 8", "About Market Risk | Pages 6"),
    # a heading is printed twice, is missing, or is out of order
    ("Two factories.\n", "Two factories.\nProperties\n"),
    ("Properties\nTwo", "Our properties\nTwo"),
    ("Exhibits\nA list.", "A list."),
    ("Properties | 7\nQuantitative and Qualitative Disclosures About Market Risk | 8",
     "Quantitative and Qualitative Disclosures About Market Risk | 8\nProperties | 7"),
    # a new heading on a page the index gives to another Item
    ("Operating Segment Results | 5", "Operating Segment Results | 5\nOur Climate Plan | 13"),
    # the Item every annual report must have
    ("Controls and Procedures | 20\n", ""),
])  # fmt: skip
def test_an_annual_report_stays_whole_when_a_part_can_not_be_placed(old, new):
    assert old in ANNUAL
    assert [s.item for s in split_sections(ANNUAL.replace(old, new), "10-K")] == ["all"]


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
