"""The comparison engine."""

from hypothesis import given
from hypothesis import strategies as st

from filings.compare import compare, paragraphs, word_changes

A = "We depend on a small number of suppliers for advanced wafers, and any shortage harms us."
B = "Our customers may cancel orders with little notice, which makes demand hard to predict."
C = "New export controls could stop us from selling some data center products in China."
D = "Cyberattacks on our systems could expose confidential information and damage our name."


def text(*parts):
    return "\n".join(parts)


def test_new_dates_alone_are_not_a_change():
    old = "As of January 26, 2025, fiscal year 2025 supply was tight across all of our products."
    new = "As of January 25, 2026, fiscal year 2026 supply was tight across all of our products."
    result = compare(old, new)
    assert (result.unchanged, result.changes) == (1, [])


def test_added_removed_edited_and_moved_are_told_apart():
    edited = A.replace("a small number of", "two")
    result = compare(text(A, B, D), text(D, edited, C))
    assert {(c.kind, c.new_text or c.old_text) for c in result.changes} == {
        ("edited", edited), ("added", C), ("removed", B),
    }  # fmt: skip
    assert result.unchanged == 1
    assert compare(text(A, B, D), text(D, A, B)).moved == 1


def test_a_short_quarterly_update_does_not_look_like_a_mass_removal():
    result = compare(text(A, B, D, *[f"Risk {n}: {B}" for n in range(9)]), text(C, A))
    assert result.update_only
    assert result.removed == 0
    assert [c.new_text for c in result.changes] == [C]


def test_a_paragraph_cut_by_a_page_break_is_read_as_one():
    first, second = A[:60] + " and other parts that we cannot replace", "quickly or cheaply at all."
    long = "The company relies on them for all of its products. " + first
    (joined,) = paragraphs(text(long, second))
    source = text(long, second)
    assert source[joined.start : joined.end] == joined.text
    assert compare(source, f"{long} {second}").changes == []


def test_offsets_point_at_the_wording():
    old, new = text("Heading", A, B), text("Heading", A, C)
    for change in compare(old, new).changes:
        if change.old_text:
            assert old[change.old_start : change.old_end] == change.old_text
        if change.new_text:
            assert new[change.new_start : change.new_end] == change.new_text


sentences = st.lists(
    st.sampled_from("we may face new supply risk in China now".split()), min_size=1
)


@given(sentences, sentences)
def test_word_changes_rebuild_both_versions(old, new):
    pieces = word_changes(" ".join(old), " ".join(new))
    assert "".join(p.text for p in pieces if p.op != "old").split() == new
    assert "".join(p.text for p in pieces if p.op != "new").split() == old


@given(st.lists(st.sampled_from([A, B, C, D]), unique=True))
def test_a_filing_compared_with_itself_has_no_changes(parts):
    result = compare(text(*parts), text(*parts))
    assert result.changes == []
    assert result.moved == 0
