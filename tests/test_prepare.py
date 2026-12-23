"""The daily run before release: only free requests, every model alike, and it resumes."""

from pathlib import Path

from filings import evaluate as ev
from filings import prepare as prep
from filings.config import Settings


def question(name, kind="lookup", **more):
    return ev.Question(id=name, type=kind, question=f"About {name}?", **more)


def test_its_shares_stay_inside_the_free_allowance():
    config = Settings(_env_file=None).model_copy(update=prep.SHARES)
    total = sum(config.allowance("openrouter", p) for p in ("live", "mcp", "ingest", "eval"))
    assert total <= config.free_requests_per_day == 50


def test_it_uses_development_questions_and_never_the_release_set():
    root = Path(__file__).parents[1]
    assert prep.QUESTIONS.name == "dev-v2.jsonl"
    release = {q.id for q in ev.load_questions(root / "evals/heldout-v2.jsonl")}
    assert not release & {q.id for q in ev.load_questions(root / prep.QUESTIONS)}


def test_a_short_run_mixes_types_and_skips_missing_sources(conn, monkeypatch):
    monkeypatch.setattr(ev, "check_sources", lambda _, asked: [q.id for q in asked if "x" in q.id])
    asked = [question("a"), question("b"), question("x", "risk"), question("c", "risk"),
             question("d", "unanswerable", answerable=False)]  # fmt: skip
    assert [q.id for q in ev.mixed(asked)] == ["a", "x", "d", "b", "c"]
    assert [q.id for q in prep.pick(conn, asked, 3)] == ["a", "d", "b"]


def test_each_model_gets_the_same_question_in_turn_and_a_stopped_one_rests(
    conn, make_gateway, tmp_path, monkeypatch
):
    asked, said = [], []

    def run(conn, gateway, questions, path, model, say):
        asked.append((questions[0].id, model))
        return not (model == "openrouter:two" and questions[0].id == "b")

    monkeypatch.setattr(ev, "run_answers", run)
    gateway = make_gateway(answer_models=["openrouter:one", "openrouter:two", "groq:three"],
                           ingest_share=0)  # fmt: skip
    done = prep.prepare(conn, gateway, [question(n) for n in "abc"], tmp_path, said.append)
    one, two = "openrouter:one", "openrouter:two"
    assert asked == [("a", one), ("a", two), ("b", one), ("b", two), ("c", one)]
    assert not done
    assert said[-1] == "More is left for tomorrow."


def test_with_no_allowance_nothing_is_sent(conn, make_gateway, provider, tmp_path):
    needs_a_model = question("a").model_copy(
        update={"question": "What does NVIDIA say about supply constraints in its latest 10-Q?"}
    )
    gateway = make_gateway(free_requests_per_day=0)
    assert not prep.prepare(conn, gateway, [needs_a_model], tmp_path, lambda _: None)
    assert provider.requests == []
    assert not any(ev.load_run(path) for path in tmp_path.iterdir())
