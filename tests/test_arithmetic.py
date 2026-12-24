"""The change between two quoted numbers: right when it is given, refused when in doubt."""

import json
from datetime import date

import pytest

from filings.answer import Bundle, Draft, _split, parse_draft, render, strict_expand
from filings.search import Passage
from filings.verify import Claim, Evidence, Quote, check

EARLIER = (
    "We are monitoring the impact of the geopolitical conflict in and around Israel on our"
    " operations, including the health and safety of our approximately 6,000 employees in the"
    " region who primarily support the research and development, operations, and sales and"
    " marketing of our networking products."
)
LATER = (
    "Our global supply chain for networking products, including our Israel operations, with"
    " approximately 6,200 employees, supporting research and development, operations, and sales"
    " and marketing, has not been significantly impacted by the conflict in the Middle East."
)


def passage(text, end, form="10-Q", year=2027, period="Q2", ticker="NVDA"):
    return Passage(ticker=ticker, company="NVIDIA", form=form, accession=f"{ticker}{end}",
                   period_end=date.fromisoformat(end), fiscal_year=year, fiscal_period=period,
                   section="1A", section_title="Risk Factors", start=100, end=100 + len(text),
                   text=text, source_url="https://www.sec.gov/x")  # fmt: skip


def evidence(old, new):
    held = {"P9": old, "P2": new}
    return Evidence(passages=held, references={}, compares_filings=True,
                    accessions=frozenset(p.accession for p in held.values()))  # fmt: skip


HELD = evidence(passage(EARLIER, "2026-01-25", "10-K", 2026, "FY"), passage(LATER, "2026-07-26"))


def saved_reply(text, earlier="6,000", later="6,200"):
    """What a free model really replied to this question, pointing at its numbers instead of
    subtracting them. The original is `ORIGINAL`."""
    return json.dumps({"action": "answer", "requests": [], "not_found": [], "claims": [{
        "text": text, "fact_ids": [],
        "evidence": [{"passage_id": "P9", "quote": EARLIER}, {"passage_id": "P2", "quote": LATER}],
        "calculations": [{"earlier": earlier, "later": later}],
    }]})  # fmt: skip


# The model did the subtraction itself, so the claim was refused and the answer was partial.
ORIGINAL = json.dumps({"action": "answer", "requests": [], "not_found": [], "claims": [{
    "text": "NVIDIA's reported headcount in Israel was approximately 6,200 employees in its 10-Q"
    " for the quarter ended July 26, 2026, an increase of 200 employees from the fiscal 2026 10-K.",
    "fact_ids": [], "evidence": [{"passage_id": "P2", "quote": LATER}],
}]})  # fmt: skip


def test_a_replayed_reply_gets_the_difference_from_code():
    draft = parse_draft(saved_reply(
        "NVIDIA's reported headcount in Israel increased by {{D1}}, from approximately 6,000"
        " employees in its fiscal 2026 10-K to approximately 6,200 in its latest 10-Q."
    ))  # fmt: skip
    kept, failed, _ = _split(draft, HELD)
    assert failed == []
    shown = render(*kept[0], Bundle(passages=HELD.passages))
    assert shown.text == (
        "NVIDIA's reported headcount in Israel increased by about 200 (about 3%), from"
        " approximately 6,000 employees in its fiscal 2026 10-K to approximately 6,200 in its"
        " latest 10-Q. This is calculated: 6,200 less 6,000."
    )
    assert (shown.computed, len(shown.quotes), shown.facts) == (True, 2, [])


def test_the_model_still_may_not_subtract():
    kept, failed, _ = _split(parse_draft(ORIGINAL), HELD)
    assert kept == []
    assert "200 isn't in the quote." in failed[0][1].problems


def test_a_reference_to_a_calculation_that_was_not_given_is_refused():
    quotes = (Quote("P9", EARLIER), Quote("P2", LATER))
    checked = check(Claim("Headcount in Israel rose by {{D1}}.", quotes), HELD)
    assert "D1 isn't one of the supplied figures" in checked.problems[0]


@pytest.mark.parametrize(("text", "earlier", "later", "problem"), [
    ("Headcount in Israel fell by {{D1}}.", "6,000", "6,200", "went the other way"),
    ("Headcount in Israel rose by {{D1}}.", "6,200", "6,000", "one number from an earlier"),
    ("Headcount in Israel rose by {{D1}}.", "6,100", "6,200", "isn't a number in one of the"),
    ("Headcount in Israel rose by {{D1}}.", "200", "6,200", "isn't a number in one of the"),
    ("Headcount in Texas rose by {{D1}}.", "6,000", "6,200", "must be in both quoted"),
    ("Safety staff in Israel rose by {{D1}}.", "6,000", "6,200", "must be in both quoted"),
])  # fmt: skip
def test_a_wrong_pair_is_refused(text, earlier, later, problem):
    kept, failed, _ = _split(parse_draft(saved_reply(text, earlier, later)), HELD)
    assert kept == []
    assert problem in failed[0][1].problems[0]


def work(old, new, claim, earlier, later, **changed):
    a = passage(old, "2025-09-30", **{"year": 2025, "period": "Q3", **changed})
    b = passage(new, "2026-09-30", year=2026, period="Q3")
    checked = check(
        Claim(claim, (Quote("P9", old), Quote("P2", new)), (), ((earlier, later),)),
        evidence(a, b),
    )
    return checked.worked["D1"].shown(signed=True) if checked.ok else checked.problems[0]


@pytest.mark.parametrize(("old", "new", "claim", "earlier", "later", "shown"), [
    ("Alphabet had 183,323 employees as of September 30, 2025.",
     "Alphabet had 190,820 employees as of September 30, 2026.",
     "Employees: {{D1}}.", "183,323", "190,820", "+7,497 (+4.1%)"),
    ("Lease payments not yet recorded were $900 million as of September 30, 2025.",
     "Lease payments not yet recorded were $1.2 billion as of September 30, 2026.",
     "Lease payments not yet recorded: {{D1}}.", "$900 million", "$1.2 billion",
     "about +$300 million (about +33%)"),
    ("Our five largest customers were 40% of revenue for the quarter.",
     "Our five largest customers were 36% of revenue for the quarter.",
     "Share of the five largest customers: {{D1}}.", "40%", "36%", "-4 percentage points"),
])  # fmt: skip
def test_it_is_worked_out_in_the_filings_own_unit(old, new, claim, earlier, later, shown):
    assert work(old, new, claim, earlier, later) == shown


@pytest.mark.parametrize(("old", "new", "earlier", "later", "problem"), [
    # a half year against nine months
    ("Purchases were $10 million for the six months ended September 30, 2025.",
     "Purchases were $15 million for the nine months ended September 30, 2026.",
     "$10 million", "$15 million", "same length of time"),
    # nobody says whether this is the quarter or the year to date
    ("Purchases were $10 million.", "Purchases were $15 million.",
     "$10 million", "$15 million", "what length of time"),
    # money against a count
    ("Purchases were $10 million for the quarter.", "Purchases were 15 million for the quarter.",
     "$10 million", "15 million", "same unit"),
    # these are changes already, not amounts
    ("Purchases rose by $10 million for the quarter.",
     "Purchases rose by $15 million for the quarter.",
     "$10 million", "$15 million", "a change or an older figure"),
    ("Purchases rose $9 million, or 10%, in the quarter.",
     "Purchases rose $9 million, or 15%, in the quarter.", "10%", "15%", "a change or an older"),
    # which of the two is this filing's?
    ("Purchases were $10 million and $8 million in the quarter.",
     "Purchases were $15 million in the quarter.", "$10 million", "$15 million", "more than one"),
    # last year's, quoted from this year's filing
    ("Purchases were $10 million in the quarter ended September 30, 2025.",
     "Purchases were $15 million in the quarter ended September 30, 2025.",
     "$10 million", "$15 million", "from before that filing's period"),
    ("The $10 million change in purchases was in the quarter.",
     "The $15 million change in purchases was in the quarter.",
     "$10 million", "$15 million", "a change or an older figure"),
    # KLA's shares were split ten for one
    ("Purchases covered 130,627,521 shares in the quarter.",
     "Purchases covered 1,306,546,783 shares in the quarter.",
     "130,627,521", "1,306,546,783", "too far apart"),
    # euros against dollars
    ("Purchases were €10 million in the quarter.",
     "Purchases were $12 million in the quarter.",
     "€10 million", "$12 million", "same unit"),
    # six months against nine, counted in quarters
    ("Purchases in the two fiscal quarters ended September 30, 2025 were $10 million.",
     "Purchases in the three fiscal quarters ended September 30, 2026 were $15 million.",
     "$10 million", "$15 million", "same length of time"),
    # how many were sold depends on how long the time was, and nobody says
    ("Purchases covered 40,000 systems.", "Purchases covered 12,000 systems.",
     "40,000", "12,000", "what length of time"),
    ("Purchases brought in 400 hired employees.", "Purchases brought in 200 hired employees.",
     "400", "200", "what length of time"),
    ("Purchases covered 40,000 systems for 300 customers.",
     "Purchases covered 12,000 systems for 200 customers.", "40,000", "12,000", "more than one"),
    ("Purchases may reach $10 million in the quarter.",
     "Purchases may reach $15 million in the quarter.", "$10 million", "$15 million", "may happen"),
    ("Purchases were over $10 million in the quarter.",
     "Purchases were over $15 million in the quarter.", "$10 million", "$15 million", "a limit"),
    ("Purchases are described in Note 7 for the quarter.",
     "Purchases are described in Note 9 for the quarter.", "7", "9", "isn't an amount"),
    ("Currencies positively affected purchases by $10 million in the quarter.",
     "Currencies negatively affected purchases by $15 million in the quarter.",
     "$10 million", "$15 million", "aren't about the same thing"),
    ("Purchases of memory for data centers were $10 million in the quarter.",
     "Purchases of office furniture and art were $15 million in the quarter.",
     "$10 million", "$15 million", "aren't about the same thing"),
    ("Purchases | $10 million | for the quarter", "Purchases | $15 million | for the quarter",
     "$10 million", "$15 million", "in a table"),
    ("Purchases were $10 million in the quarter.", "Purchases were $10 million in the quarter.",
     "$10 million", "$10 million", "are the same"),
])  # fmt: skip
def test_two_numbers_that_do_not_belong_together_are_refused(old, new, earlier, later, problem):
    assert problem in work(old, new, "Purchases: {{D1}}.", earlier, later)


def test_a_year_of_sales_is_never_set_against_a_quarter():
    old, new = "We sold 40,000 systems.", "We sold 12,000 systems."
    annual = {"form": "10-K", "period": "FY"}
    assert "same length of time" in work(
        old, "We sold 12,000 systems in the quarter.", "Systems sold: {{D1}}.", "40,000", "12,000",
        **annual,
    )  # fmt: skip
    assert "what length of time" in work(
        old, new, "Systems sold: {{D1}}.", "40,000", "12,000", **annual
    )


def test_staff_can_be_compared_between_a_year_and_a_quarter():
    old, new = "We had 40,000 full-time employees.", "We had 42,000 full-time employees."
    assert work(
        old, new, "Full-time employees: {{D1}}.", "40,000", "42,000", form="10-K", period="FY"
    ) == "+2,000 (+5.0%)"  # fmt: skip


def test_the_month_of_may_is_not_a_maybe():
    old = "At May 25, 2025, unpaid grants were $10 million."
    new = "At May 31, 2026, unpaid grants were $12 million."
    a = passage(old, "2025-05-25", year=2025, period="Q3")
    b = passage(new, "2026-05-31", year=2026, period="Q3")
    checked = check(
        Claim("Unpaid grants: {{D1}}.", (Quote("P9", old), Quote("P2", new)), (),
              (("$10 million", "$12 million"),)), evidence(a, b),
    )  # fmt: skip
    assert checked.problems == ()
    assert checked.worked["D1"].shown(signed=True) == "about +$2 million (about +20%)"


def test_broadcoms_two_quarters_are_not_set_against_its_three():
    said = (
        "The amount of revenue recognized during the {} fiscal quarters ended {} that was included"
        " in the contract liabilities balance as of November 2, 2025 was ${} million."
    )
    old, new = (
        said.format("two", "May 3, 2026", "6,445"),
        said.format("three", "August 2, 2026", "8,309"),
    )
    a = passage(old, "2026-05-03", year=2026, period="Q2")
    b = passage(new, "2026-08-02", year=2026, period="Q3")
    claim = Claim("Revenue recognized from contract liabilities: {{D1}}.",
                  (Quote("P9", old), Quote("P2", new)), (),
                  (("$6,445 million", "$8,309 million"),))  # fmt: skip
    assert "what length of time" in check(claim, evidence(a, b)).problems[0]


def test_euros_in_a_filing_are_not_retold_as_dollars():
    text = "Unpaid grants were €10 million in the quarter."
    held = evidence(passage(text, "2025-09-30"), passage(text, "2026-09-30"))
    for shown, right in (("€10 million", True), ("10 million", True), ("$10 million", False)):
        claim = Claim(f"Unpaid grants were {shown} in the quarter.", (Quote("P2", text),), ())
        assert any("isn't in the quote" in p for p in check(claim, held).problems) != right, shown


def test_two_companies_are_never_subtracted():
    old, new = "Staff: 10 employees at work.", "Staff: 15 employees at work."
    assert "one number from an earlier filing" in work(
        old, new, "Staff: {{D1}}.", "10", "15", ticker="AMD"
    )


def test_an_unused_calculation_is_ignored_and_old_replies_still_read():
    quotes = (Quote("P2", LATER),)
    checked = check(Claim("NVIDIA has staff in Israel.", quotes, (), (("1", "2"),)), HELD)
    assert (checked.ok, checked.worked) == (True, {})
    schema = strict_expand(Draft.model_json_schema())
    claims = schema["properties"]["claims"]["items"]
    assert claims["required"] == ["text", "fact_ids", "evidence", "calculations"]
