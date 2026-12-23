"""Exact figures companies reported in XBRL, chosen by period and duration.

The SEC lists every figure a company tagged, in every filing that repeated it, and labels
each with the fiscal year of the *filing*, not of the figure. So a period is found through
the filing that covers it, and a figure's length comes from its own start and end dates.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from filings.companies import BY_CIK
from filings.db import Conn

Length = Literal["quarter", "half", "nine months", "year", "instant", "other"]
FORMS = ("10-K", "10-Q")

# Plain names for the figures people ask about. Companies change tags over the years, so
# each lists every tag in use, and the one reported for the period asked about wins.
CONCEPTS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
    ),
    "cost of revenue": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
    "gross profit": ("GrossProfit",),
    "operating income": ("OperatingIncomeLoss",),
    "operating expenses": ("OperatingExpenses", "CostsAndExpenses"),
    "net income": ("NetIncomeLoss", "ProfitLoss"),
    "research and development expense": ("ResearchAndDevelopmentExpense",),
    "diluted earnings per share": ("EarningsPerShareDiluted",),
    "basic earnings per share": ("EarningsPerShareBasic",),
    "capital expenditures": (
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
    ),
    "operating cash flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "share repurchases": ("PaymentsForRepurchaseOfCommonStock",),
    "cash and cash equivalents": ("CashAndCashEquivalentsAtCarryingValue",),
    "total assets": ("Assets",),
    "total liabilities": ("Liabilities",),
    "shareholders' equity": ("StockholdersEquity",),
    "inventory": ("InventoryNet",),
    "long-term debt": ("LongTermDebtNoncurrent", "LongTermDebt"),
    "income tax expense": ("IncomeTaxExpenseBenefit",),
    "income before income taxes": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFrom"
        "EquityMethodInvestments",
    ),
    "interest expense": ("InterestExpenseNonoperating", "InterestExpense"),
    "selling, general and administrative expense": ("SellingGeneralAndAdministrativeExpense",),
    "sales and marketing expense": ("SellingAndMarketingExpense",),
    "general and administrative expense": ("GeneralAndAdministrativeExpense",),
    "stock-based compensation expense": ("ShareBasedCompensation",),
    "dividends per share": ("CommonStockDividendsPerShareDeclared",),
    "dividends paid": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
    "accounts receivable": ("AccountsReceivableNetCurrent",),
    "accounts payable": ("AccountsPayableCurrent",),
    "current assets": ("AssetsCurrent",),
    "current liabilities": ("LiabilitiesCurrent",),
    "goodwill": ("Goodwill",),
    "cash and short-term investments": ("CashCashEquivalentsAndShortTermInvestments",),
}  # fmt: skip
# Amounts at the end of a period. A 10-K gives them as of the same day as its last quarter would.
BALANCES = frozenset({
    "cash and cash equivalents", "total assets", "total liabilities", "shareholders' equity",
    "inventory", "long-term debt", "accounts receivable", "accounts payable", "current assets",
    "current liabilities", "goodwill", "cash and short-term investments",
})  # fmt: skip
# Balance sheets name this line in three ways. Each counts only investments held as current.
SHORT_TERM = {
    "ShortTermInvestments": "short-term investments",
    "MarketableSecuritiesCurrent": "marketable securities",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent": "short-term investments",
}
CONCEPT_WORDS: tuple[tuple[str, str], ...] = (
    (r"cost of (?:revenue|sales|goods sold)", "cost of revenue"),
    (r"gross profit", "gross profit"),
    (r"operating (?:income|profit)|income from operations", "operating income"),
    (r"(?:total )?operating expenses", "operating expenses"),
    (r"net (?:income|profit|earnings)", "net income"),
    (r"(?:r&d|research and development)(?: (?:expenses?|spending|costs?))?",
     "research and development expense"),
    (r"basic (?:eps|earnings per share)", "basic earnings per share"),
    (r"(?:diluted )?(?:eps|earnings per share)", "diluted earnings per share"),
    (r"cap(?:ital )?ex(?:penditures?)?|capital expenditures?", "capital expenditures"),
    (r"(?:operating cash flow|cash (?:flow )?from operat(?:ions|ing activities))",
     "operating cash flow"),
    (r"(?:share|stock) (?:repurchases?|buybacks?)", "share repurchases"),
    (r"cash and (?:cash )?equivalents", "cash and cash equivalents"),
    (r"total assets", "total assets"),
    (r"total liabilities", "total liabilities"),
    (r"(?:share|stock)holders'? equity", "shareholders' equity"),
    (r"inventor(?:y|ies)", "inventory"),
    (r"long[- ]term debt", "long-term debt"),
    (r"income tax(?:es)?(?: expense)?", "income tax expense"),
    (r"(?:total |net )?(?:revenues?|net sales)", "revenue"),
)  # fmt: skip
# Names and everyday words that only count when they explain a whole question. Most appear in
# questions about text too ("How does it account for goodwill?"), and must not narrow those.
_INVESTED = r"(?:short[- ]term investments|marketable (?:debt )?securities)"
PLAIN_WORDS: tuple[tuple[str, str], ...] = (
    (rf"cash(?: and|,)? cash equivalents,?(?: and| plus)? {_INVESTED}"
     rf"|cash(?: and| plus) {_INVESTED}", "cash and short-term investments"),
    (r"(?:income|earnings|profit) before (?:income )?tax(?:es)?|pre-?tax (?:income|profit)",
     "income before income taxes"),
    (r"interest expenses?", "interest expense"),
    (r"(?:selling|marketing), general(?:,)? and administrative(?: (?:expenses?|costs?))?|sg&a",
     "selling, general and administrative expense"),
    (r"(?:sales|selling) and marketing(?: (?:expenses?|costs?))?", "sales and marketing expense"),
    (r"general and administrative(?: (?:expenses?|costs?))?",
     "general and administrative expense"),
    (r"(?:stock|share)[- ]based compensation(?: (?:expenses?|costs?))?",
     "stock-based compensation expense"),
    (r"dividends?(?: declared)? per share", "dividends per share"),
    (r"dividends paid|dividend payments", "dividends paid"),
    (r"accounts receivable", "accounts receivable"),
    (r"accounts payable", "accounts payable"),
    (r"(?:total )?current assets", "current assets"),
    (r"(?:total )?current liabilities", "current liabilities"),
    (r"goodwill", "goodwill"),
    (r"operating loss(?:es)?", "operating income"),
    (r"net loss(?:es)?|profits?", "net income"),
    (r"sales", "revenue"),
)  # fmt: skip


@dataclass(frozen=True)
class Fact:
    cik: int
    concept: str
    label: str
    unit: str
    period_start: date | None
    period_end: date
    value: Decimal
    accession: str
    form: str
    fiscal_year: int | None
    fiscal_period: str | None
    filed: date
    # The segment or product it covers, such as "AWS". Empty for the whole company.
    part: str = ""
    # The two longer totals a quarter was worked out from. Empty for a reported figure.
    worked_out_from: tuple["Fact", ...] = ()

    @property
    def days(self) -> int | None:
        return (self.period_end - self.period_start).days + 1 if self.period_start else None

    @property
    def length(self) -> Length:
        return length_of(self.days)


def length_of(days: int | None) -> Length:
    if days is None:
        return "instant"
    for name, low, high in (
        ("quarter", 80, 100), ("half", 170, 190), ("nine months", 260, 285), ("year", 350, 380),
    ):  # fmt: skip
        if low <= days <= high:
            return name  # type: ignore[return-value]
    return "other"


class FactView(BaseModel):
    """A figure as shown to people and models. `value` is text so no digit is lost."""

    ticker: str
    company: str
    part: str = Field(default="", description="The segment or product, if not the whole company")
    name: str
    concept: str
    value: str
    display: str
    unit: str
    period: str
    length: Length
    period_start: date | None
    period_end: date
    form: str
    accession: str
    filed: date
    source_url: str
    calculated: str = Field(
        default="", description="How it was worked out, when no filing reports it. Say so"
    )


def parse_company_facts(cik: int, data: dict[str, Any], since: int = 2022) -> list[Fact]:
    """Facts from 10-K and 10-Q filings, from `since` on. Amendments are left out."""
    facts = []
    for concept, body in data.get("facts", {}).get("us-gaap", {}).items():
        for unit, rows in body.get("units", {}).items():
            for row in rows:
                end = date.fromisoformat(row["end"])
                if row.get("form") not in FORMS or end.year < since:
                    continue
                facts.append(Fact(
                    cik=cik, concept=concept, label=body.get("label") or concept, unit=unit,
                    period_start=date.fromisoformat(row["start"]) if row.get("start") else None,
                    period_end=end, value=Decimal(str(row["val"])), accession=row["accn"],
                    form=row["form"], fiscal_year=row.get("fy"), fiscal_period=row.get("fp"),
                    filed=date.fromisoformat(row["filed"]),
                ))  # fmt: skip
    return facts


def own_period_ends(facts: Iterable[Fact]) -> dict[str, date]:
    """Each filing's own period end: the date it reports the most figures for."""
    counts: dict[str, Counter[date]] = defaultdict(Counter)
    for fact in facts:
        counts[fact.accession][fact.period_end] += 1
    return {accession: c.most_common(1)[0][0] for accession, c in counts.items()}


def tags(name: str) -> list[str]:
    """Every tag needed to find a figure, or to add it up."""
    pieces = [CONCEPTS["cash and cash equivalents"][0], *SHORT_TERM]
    added = pieces if name == "cash and short-term investments" else []
    return [*CONCEPTS.get(name.lower(), (name,)), *added]


def name_concept(text: str, words: Sequence[tuple[str, str]] = CONCEPT_WORDS) -> str | None:
    """The figure a phrase names, if it is one we know."""
    for pattern, name in words:
        if re.search(rf"\b(?:{pattern})(?!\w)", text, re.I):
            return name
    return None


def pick(facts: Sequence[Fact], name: str, period_end: date, length: Length | None) -> list[Fact]:
    """The reported figures for this name ending on this date, newest filing first, one per
    length. Nothing is computed, so a quarter no filing reports isn't returned."""
    concepts = CONCEPTS.get(name.lower(), (name,))
    near = [
        f for f in facts if f.concept in concepts and abs((f.period_end - period_end).days) <= 7
    ]
    best: dict[tuple[Length, str], Fact] = {}
    for fact in near:
        key = (fact.length, fact.unit)
        rank = (-concepts.index(fact.concept), fact.filed)
        held = best.get(key)
        if held is None or rank > (-concepts.index(held.concept), held.filed):
            best[key] = fact
    chosen = [f for f in best.values() if length is None or f.length in (length, "instant")]
    order = {"quarter": 0, "instant": 1, "half": 2, "nine months": 3, "year": 4, "other": 5}
    return sorted(chosen, key=lambda f: order[f.length])


def single_quarter(facts: Sequence[Fact], name: str, period_end: date) -> Fact | None:
    """The second or third quarter, from two totals that start on the same day: nine months
    less six, or six less three. Cash flow is often reported only as such totals.

    None unless both are reported under the same tag, neither was ever restated, and the
    amount adds up over time. A balance or a figure per share doesn't."""
    shorter: dict[Length, Length] = {"nine months": "half", "half": "quarter"}
    for longer in pick(facts, name, period_end, None):
        if longer.length not in shorter or longer.unit != "USD" or longer.part:
            continue
        alike = [
            f for f in facts
            if (f.concept, f.unit, f.period_start, f.part)
            == (longer.concept, longer.unit, longer.period_start, "")
        ]  # fmt: skip
        whole = [f for f in alike if f.period_end == longer.period_end]
        before = [f for f in alike if f.length == shorter[longer.length]]
        if (
            len({f.value for f in whole}) != 1
            or len({(f.value, f.period_end) for f in before}) != 1
        ):
            continue
        earlier = min(before, key=lambda f: f.filed)
        value = longer.value - earlier.value
        found = replace(
            longer, value=value, period_start=earlier.period_end + timedelta(days=1),
            worked_out_from=(longer, earlier),
        )  # fmt: skip
        if found.length == "quarter" and not (value < 0 and longer.concept.startswith("Payments")):
            return found
    return None


def cash_and_investments(facts: Sequence[Fact], period_end: date) -> Fact | None:
    """Cash plus short-term investments from one balance sheet, for companies that print the
    total but don't tag it. None unless exactly one line of investments is tagged there."""
    cash = pick(facts, "cash and cash equivalents", period_end, None)[:1]
    held = [
        f for f in facts
        if cash and f.concept in SHORT_TERM and f.unit == cash[0].unit and f.period_start is None
        and (f.accession, f.period_end) == (cash[0].accession, cash[0].period_end)
    ]  # fmt: skip
    if len(held) != 1:
        return None
    return replace(
        cash[0], concept=CONCEPTS["cash and short-term investments"][0],
        label="cash and short-term investments", value=cash[0].value + held[0].value,
        worked_out_from=(cash[0], held[0]),
    )  # fmt: skip


def work_out(
    facts: Sequence[Fact], name: str, period_end: date, length: Length | None
) -> Fact | None:
    """A figure no filing reports, from two that it does. None when it can't be done safely."""
    if name == "cash and short-term investments":
        return cash_and_investments(facts, period_end)
    return single_quarter(facts, name, period_end) if length == "quarter" else None


def reported(facts: Iterable[Fact]) -> list[Fact]:
    """The figures as filings report them: the two totals in place of a worked-out quarter."""
    return list(dict.fromkeys(r for f in facts for r in (f.worked_out_from or (f,))))


def how(fact: Fact) -> str:
    """'the nine months ended September 30, 2026 less the six months ended June 30, 2026'"""
    if fact.worked_out_from and fact.length == "instant":
        names = " plus ".join(view(f).name for f in fact.worked_out_from)
        return f"{names}, both {describe_period(fact)}"
    return " less ".join(f"the {describe_period(f)}" for f in fact.worked_out_from)


def year_earlier(facts: Sequence[Fact], fact: Fact) -> Fact | None:
    """The same figure for the period one year before, if filings report it."""
    then = fact.period_end - timedelta(days=364)
    if fact.worked_out_from and fact.length == "instant":
        return cash_and_investments(facts, then)
    if fact.worked_out_from:
        return single_quarter([f for f in facts if f.concept == fact.concept], fact.concept, then)
    found = pick([f for f in facts if f.concept == fact.concept], fact.concept, then, fact.length)
    return next((f for f in found if f.length == fact.length and f.unit == fact.unit), None)


def describe_period(fact: Fact) -> str:
    end = f"{fact.period_end:%B} {fact.period_end.day}, {fact.period_end.year}"
    return {
        "quarter": f"quarter ended {end}",
        "half": f"six months ended {end}",
        "nine months": f"nine months ended {end}",
        "year": f"fiscal year ended {end}",
        "instant": f"as of {end}",
        "other": f"{fact.days} days ended {end}",
    }[fact.length]


def display_value(value: Decimal, unit: str) -> str:
    """Exact, never rounded: 96221000000 USD is '$96,221 million'."""
    sign = "-" if value < 0 else ""
    size = abs(value)
    if unit == "USD":
        if size >= 1_000_000 and size % 1_000_000 == 0:
            return f"{sign}${size / 1_000_000:,.0f} million"
        return f"{sign}${_plain(size)}"
    if unit == "USD/shares":
        return f"{sign}${size:,.2f} per share" if size == round(size, 2) else f"{sign}${size}"
    if unit == "shares":
        if size >= 1_000_000 and size % 1_000_000 == 0:
            return f"{sign}{size / 1_000_000:,.0f} million shares"
        return f"{sign}{_plain(size)} shares"
    return f"{sign}{_plain(size)} {unit}"


def _plain(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral() else f"{value:,f}"


def view(fact: Fact) -> FactView:
    company = BY_CIK[fact.cik]
    names = [n for n, concepts in CONCEPTS.items() if fact.concept in concepts]
    name = names[0] if names else SHORT_TERM.get(fact.concept, fact.label)
    folder = fact.accession.replace("-", "")
    return FactView(
        ticker=company.ticker, company=company.name, part=fact.part,
        name=f"{fact.part} {name}" if fact.part else name,
        concept=fact.concept, value=str(fact.value), display=display_value(fact.value, fact.unit),
        unit=fact.unit, period=describe_period(fact), length=fact.length,
        period_start=fact.period_start, period_end=fact.period_end, form=fact.form,
        accession=fact.accession, filed=fact.filed,
        source_url=f"https://www.sec.gov/Archives/edgar/data/{fact.cik}/{folder}/",
        calculated=how(fact),
    )  # fmt: skip


class Change(BaseModel):
    """Arithmetic on two reported figures. Always shown as computed, with both inputs."""

    difference: str
    percent: str | None


def change(old: Fact, new: Fact) -> Change | None:
    """None when the two aren't alike: another unit, or a quarter against a year."""
    if old.unit != new.unit or old.length != new.length or old.length == "other":
        return None
    difference = new.value - old.value
    percent = None
    if old.value > 0:
        rate = difference / old.value * 100
        percent = f"{'+' if rate >= 0 else ''}{rate:.1f}%"
    sign = "+" if difference >= 0 else ""
    return Change(difference=sign + display_value(difference, new.unit), percent=percent)


# --- storage --------------------------------------------------------------------------

COLUMNS = (
    "cik, concept, label, unit, period_start, period_end, value, accession, form,"
    " fiscal_year, fiscal_period, filed"
)


def store_facts(conn: Conn, cik: int, facts: Sequence[Fact]) -> int:
    """Replace one company's figures in a single transaction."""
    with conn.transaction(), conn.cursor() as cursor:
        cursor.execute("DELETE FROM facts WHERE cik = %s", (cik,))
        cursor.executemany(
            f"INSERT INTO facts ({COLUMNS}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [
                (f.cik, f.concept, f.label, f.unit, f.period_start, f.period_end, f.value,
                 f.accession, f.form, f.fiscal_year, f.fiscal_period, f.filed)
                for f in facts
            ],
        )  # fmt: skip
    return len(facts)


def load_facts(conn: Conn, cik: int, concepts: Sequence[str]) -> list[Fact]:
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM facts WHERE cik = %s AND concept = ANY(%s)", (cik, list(concepts))
    ).fetchall()
    return [Fact(*row) for row in rows]


def facts_in_filing(conn: Conn, accessions: Sequence[str]) -> list[Fact]:
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM facts WHERE accession = ANY(%s)", (list(accessions),)
    ).fetchall()
    return [Fact(*row) for row in rows]
