"""Figures for one part of a company: reading them, naming them, and never mixing them up."""

from datetime import date
from decimal import Decimal

import pytest

from filings.answer import answer
from filings.facts import Fact
from filings.parts import (
    PartFact,
    find_part,
    load_parts,
    mistaken_whole,
    names_for,
    read_names,
    read_tagged,
)

HEAD = """<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:us-gaap="http://fasb.org/us-gaap/2026" xmlns:srt="http://fasb.org/srt/2026"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
 xmlns:amzn="http://www.amazon.com/20260630">
<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>"""
SEGMENT = "us-gaap:StatementBusinessSegmentsAxis"
PRODUCT = "srt:ProductOrServiceAxis"


def context(name, *members, start="2026-04-01", end="2026-06-30"):
    held = "".join(
        f'<xbrldi:explicitMember dimension="{axis}">{member}</xbrldi:explicitMember>'
        for axis, member in members
    )
    return (
        f'<xbrli:context id="{name}"><xbrli:entity><xbrli:segment>{held}</xbrli:segment>'
        f"</xbrli:entity><xbrli:period><xbrli:startDate>{start}</xbrli:startDate>"
        f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>"
    )


def tag(text, of="aws", concept="us-gaap:Revenues", scale="6", more=""):
    return (
        f'<ix:nonFraction name="{concept}" contextRef="{of}" unitRef="usd" scale="{scale}"'
        f' decimals="-6" {more}>{text}</ix:nonFraction>'
    )


AWS = context("aws", (SEGMENT, "amzn:AmazonWebServicesSegmentMember"))


def values(body, contexts=AWS):
    return [f.value for f in read_tagged(f"{HEAD}{contexts}<p>{body}</p></html>")]


def test_scale_sign_and_zero_are_read_as_the_page_shows_them():
    assert values(tag("45,984")) == [Decimal(45_984_000_000)]
    assert values(tag("1,853", more='sign="-"')) == [Decimal(-1_853_000_000)]
    assert values(tag("167,510", scale="3")) == [Decimal(167_510_000)]
    assert values(tag("—", more='format="ixt:fixed-zero"')) == [Decimal(0)]


def test_a_tag_inside_a_tag_gives_both_figures():
    inner = tag("12", concept="us-gaap:OperatingIncomeLoss")
    assert sorted(values(tag(inner))) == [Decimal(12_000_000), Decimal(12_000_000)]


def test_a_figure_given_twice_must_agree():
    assert values(tag("12") + tag("12")) == [Decimal(12_000_000)]
    assert values(tag("12") + tag("13")) == []


def test_a_smaller_slice_is_not_the_part():
    """AWS in one country, or AWS from one customer, isn't AWS."""
    both = context("aws", (SEGMENT, "amzn:AmazonWebServicesSegmentMember"),
                   ("srt:StatementGeographicalAxis", "country:DE"))  # fmt: skip
    assert values(tag("12"), both) == []
    assert values(tag("12"), context("aws")) == []  # the whole company isn't a part


def test_the_filing_names_its_parts_and_the_table_name_comes_first():
    labels = """<link:loc xlink:href="amzn.xsd#amzn_AmazonWebServicesSegmentMember"
      xlink:label="loc_1"/>
     <link:labelArc xlink:from="loc_1" xlink:to="lab_1"/>
     <link:label xlink:label="lab_1" xlink:role="http://www.xbrl.org/2003/role/label"
      >Amazon Web Services Segment [Member]</link:label>
     <link:label xlink:label="lab_1" xlink:role="http://www.xbrl.org/2003/role/terseLabel"
      >AWS</link:label>
     <link:label xlink:label="lab_1" xlink:role="http://www.xbrl.org/2003/role/documentation"
      >Represents the segment.</link:label>"""
    given = read_names(labels)
    member = "AmazonWebServicesSegmentMember"
    assert given == {member: ("AWS", "Amazon Web Services Segment")}
    assert names_for(member, given) == ("AWS", "Amazon Web Services Segment")
    assert names_for("DataCenterMember", {}) == ("Data Center",)


# --- which part a question names ----------------------------------------------------------

END = date(2026, 6, 30)


def part(cik, value, *names, segment="", product="", concept="Revenues"):
    fact = Fact(cik, concept, names[0], "USD", date(2026, 4, 1), END, Decimal(value), "a", "10-Q",
                2026, "Q2", END, names[0])  # fmt: skip
    return PartFact(fact, names, segment, product)


AMAZON = [
    part(1018724, 30, "AWS", "Amazon Web Services Segment", segment="Aws"),
    part(1018724, 30, "AWS", "Amazon Web Services", product="Aws"),
    part(1018724, 9, "AWS", "Amazon Web Services Segment", segment="Aws",
         concept="OperatingIncomeLoss"),
    part(1018724, 15, "Advertising services", product="Ads"),
    part(1018724, 2, "Other", product="Other"),
]  # fmt: skip
AMD = [
    part(2488, 5, "Client and Gaming", segment="Both"),
    part(2488, 3, "Client", segment="Both", product="Client"),
    part(2488, 2, "Gaming", segment="Both", product="Gaming"),
]
KLA = [
    part(319201, 242, "PCB and Component Inspection", segment="Pcb"),
    part(319201, 167, "PCB and Component Inspection", product="Pcb"),
]


@pytest.mark.parametrize(("question", "held", "concept", "found"), [
    ("What was AWS revenue?", AMAZON, "revenue", [[("AWS", 30)]]),
    ("How much were Amazon Web Services sales?", AMAZON, "revenue",
     [[("Amazon Web Services", 30)]]),
    ("What was Amazon's ad revenue?", AMAZON, "revenue", [[("Advertising services", 15)]]),
    ("What was AMD's client & gaming revenue?", AMD, "revenue", [[("Client and Gaming", 5)]]),
    ("What was AMD's Gaming segment revenue?", AMD, "revenue", [[("Gaming", 2)]]),
    ("KLA's PCB and component inspection revenue", KLA, "revenue",
     [[("PCB and Component Inspection (segment)", 242),
       ("PCB and Component Inspection (product line)", 167)]]),
])  # fmt: skip
def test_the_part_a_question_names(question, held, concept, found):
    asked = find_part(question, held)
    assert asked.concept == concept
    assert [
        [(line[0].part, int(line[0].value)) for line in group] for group in asked.among(held)
    ] == found


def test_words_that_only_look_like_a_part():
    assert find_part("What was Amazon's other revenue?", AMAZON) is None
    assert find_part("What was Amazon's revenue?", AMAZON) is None
    assert find_part("What did Amazon say about AWS?", AMAZON).concept is None
    assert find_part("What was Amazon's total revenue and AWS revenue?", AMAZON).whole_too


@pytest.mark.parametrize(("sentence", "mistaken"), [
    ("AWS revenue was {{F1}}.", "AWS"),
    ("Revenue from AWS was {{F1}}.", "AWS"),
    ("AWS made up a third of Amazon's revenue of {{F1}}.", None),
    ("Amazon's revenue was {{F1}}.", None),
])  # fmt: skip
def test_the_companys_figure_is_never_given_to_a_part(sentence, mistaken):
    whole = Fact(1018724, "Revenues", "Revenues", "USD", date(2026, 4, 1), END, Decimal(200), "a",
                 "10-Q", 2026, "Q2", END)  # fmt: skip
    assert mistaken_whole(sentence, AMAZON, [whole]) == mistaken


# --- answers on real filings --------------------------------------------------------------


@pytest.mark.parametrize(("question", "says"), [
    ("What was NVIDIA's Data Center revenue for the quarter ended July 26, 2026?",
     ["NVIDIA's Data Center revenue was $89,023 million for the quarter ended July 26, 2026."]),
    ("How much did NVIDIA's data center sales grow in its latest 10-Q?",
     ["NVIDIA's Data Center revenue was $89,023 million for the quarter ended July 26, 2026.",
      "That is a change of +$47,927 million, or +116.6% from $41,096 million for the quarter"
      " ended July 27, 2025."]),
])  # fmt: skip
def test_a_plain_part_question_needs_no_model(conn, make_gateway, provider, question, says):
    result = answer(conn, make_gateway(), question)
    assert (result.status, [c.text for c in result.claims]) == ("answered", says)
    assert provider.requests == []
    assert result.claims[0].facts[0].part == "Data Center"


def test_a_part_the_filing_gives_no_such_figure_for_is_left_to_the_model(
    conn, make_gateway, provider
):
    """NVIDIA gives no operating income for Data Center. All of NVIDIA's must not stand in."""
    provider.replies = [{"action": "answer", "requests": [], "claims": [], "not_found": []}]
    result = answer(conn, make_gateway(), "What was NVIDIA's Data Center operating income for the"
                    " quarter ended July 26, 2026?")  # fmt: skip
    assert (result.status, len(provider.chats)) == ("declined", 1)


def test_a_model_that_gives_a_part_the_companys_figure_is_corrected(conn, make_gateway, provider):
    ask = "What did NVIDIA say about Data Center revenue in the quarter ended July 26, 2026?"

    def says(key):
        return {"action": "answer", "requests": [], "not_found": [], "claims": [
            {"text": f"Data Center revenue was {{{{{key}}}}}.", "fact_ids": [key], "evidence": []}
        ]}  # fmt: skip

    provider.replies = [says("F1"), says("F2")]
    result = answer(conn, make_gateway(), ask)
    assert "whole company's, not Data Center's" in provider.chats[1]["messages"][-1]["content"]
    assert [c.text for c in result.claims] == [
        "Data Center revenue was $89,023 million (quarter ended July 26, 2026)."
    ]


def test_part_figures_are_replaced_with_their_filing(conn):
    accession = "0001045810-26-000075"
    held = load_parts(conn, [accession])
    assert {p.fact.form for p in held} == {"10-Q"}
    assert {p.names[0] for p in held} >= {"Data Center", "Compute & Networking", "Graphics"}
