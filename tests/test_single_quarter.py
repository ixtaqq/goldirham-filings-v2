"""A single quarter worked out from two longer totals, and every reason not to."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from filings import facts as fin
from filings.answer import answer
from filings.facts import Fact

START = date(2026, 1, 1)
JUNE, SEPTEMBER = date(2026, 6, 30), date(2026, 9, 30)
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"


def total(value, end, accession, **more):
    held = Fact(1326801, CAPEX, "Payments to Acquire Property, Plant, and Equipment", "USD", START,
                end, Decimal(value), accession, "10-Q", 2026, "Q3", end)  # fmt: skip
    return replace(held, **more)


SIX, NINE = total(50, JUNE, "june"), total(83, SEPTEMBER, "september")


def quarter(*held, name="capital expenditures", end=SEPTEMBER):
    return fin.single_quarter(held, name, end)


def test_nine_months_less_six_is_the_third_quarter():
    found = quarter(SIX, NINE)
    assert (found.value, found.length) == (33, "quarter")
    assert (found.period_start, found.period_end) == (date(2026, 7, 1), SEPTEMBER)
    assert found.worked_out_from == (NINE, SIX)


def test_six_months_less_three_is_the_second_quarter():
    three = total(20, date(2026, 3, 31), "march")
    assert quarter(three, SIX, end=JUNE).value == 30


def test_the_same_total_repeated_a_year_later_is_fine():
    assert quarter(SIX, replace(SIX, accession="a year later"), NINE).value == 33


@pytest.mark.parametrize(("why", "held"), [
    ("the earlier total was restated", [SIX, replace(SIX, value=Decimal(51), accession="b"), NINE]),
    ("the longer total was restated", [SIX, NINE, replace(NINE, value=Decimal(84), accession="b")]),
    ("the earlier total is missing", [NINE]),
    ("the longer total is missing", [SIX]),
    ("the year started on another day", [replace(SIX, period_start=date(2025, 12, 28)), NINE]),
    ("it's another tag", [replace(SIX, concept="PaymentsToAcquireProductiveAssets"), NINE]),
    ("it's another currency", [replace(SIX, unit="EUR"), NINE]),
    ("payments can't be negative", [replace(SIX, value=Decimal(90)), NINE]),
])  # fmt: skip
def test_it_refuses_when(why, held):
    assert quarter(*held) is None, why


def test_amounts_that_do_not_add_up_over_time_are_refused():
    each = {"concept": "EarningsPerShareDiluted", "unit": "USD/shares"}
    assert quarter(replace(SIX, **each), replace(NINE, **each),
                   name="diluted earnings per share") is None  # fmt: skip
    cash = {"concept": "CashAndCashEquivalentsAtCarryingValue", "period_start": None}
    assert quarter(replace(SIX, **cash), replace(NINE, **cash),
                   name="cash and cash equivalents") is None  # fmt: skip


def test_the_fourth_quarter_is_not_worked_out():
    """A year less nine months isn't offered: auditors change things at the end of a year."""
    year = total(120, date(2026, 12, 31), "year", form="10-K")
    assert quarter(NINE, year, end=date(2026, 12, 31)) is None


# --- answers on real filings --------------------------------------------------------------

ASK = "What was NVIDIA's operating cash flow for the quarter ended July 26, 2026?"


def test_a_calculated_quarter_shows_both_reported_totals(conn, make_gateway, provider):
    result = answer(conn, make_gateway(), ASK)
    six, three = (Decimal(f.value) for f in result.claims[0].facts)
    assert (result.status, provider.requests) == ("answered", [])
    assert [f.length for f in result.claims[0].facts] == ["half", "quarter"]
    assert result.claims[0].computed
    assert result.claims[0].text == (
        f"NVIDIA's operating cash flow was {fin.display_value(six - three, 'USD')} for the quarter"
        " ended July 26, 2026. This is calculated: the six months ended July 26, 2026 less the"
        " quarter ended April 26, 2026."
    )
    assert "Net Cash Provided by (Used in) Operating Activities" in result.claims[1].text


@pytest.mark.parametrize("asked", [
    "What was NVIDIA's operating cash flow in Q2 fiscal 2027?",
    "What was NVIDIA's operating cash flow for the quarter ended July 26, 2026?",
])  # fmt: skip
def test_q2_means_the_quarter_not_the_year_to_date(conn, make_gateway, provider, asked):
    assert answer(conn, make_gateway(), asked).claims[0].computed


def test_growth_works_out_the_quarter_a_year_earlier_too(conn, make_gateway):
    result = answer(conn, make_gateway(), "How much did NVIDIA's operating cash flow grow in the"
                    " quarter ended July 26, 2026?")  # fmt: skip
    assert "for the quarter ended July 27, 2025" in result.claims[-1].text
    assert len(result.claims[-1].facts) == 4


def test_a_reported_quarter_is_never_calculated(conn, make_gateway):
    result = answer(conn, make_gateway(), "What was NVIDIA's revenue in Q2 fiscal 2027?")
    assert [c.computed for c in result.claims] == [False]


def test_a_model_is_given_the_calculated_quarter_and_told_what_it_is(conn, make_gateway, provider):
    ask = f"Why did it move? {ASK}"
    provider.replies = [{"action": "answer", "requests": [], "not_found": [], "claims": [
        {"text": "Operating cash flow was {{F1}}.", "fact_ids": ["F1"], "evidence": []}
    ]}]  # fmt: skip
    result = answer(conn, make_gateway(), ask)
    sent = provider.chats[0]["messages"][1]["content"]
    assert "calculated by code: the six months ended July 26, 2026 less the quarter" in sent
    assert result.claims[0].computed
    assert len(result.claims[0].facts) == 2
