"""Before release: spend the day's free requests on indexing and on comparing answer models.

Nobody visits yet, so testing takes most of the visitors' share. Every call still goes through
the gateway, which refuses anything that isn't free. The release questions are never used."""

from collections.abc import Callable, Sequence
from pathlib import Path

from filings import evaluate as ev
from filings.ai.gateway import Gateway
from filings.db import Conn
from filings.embed import embed_pending

QUESTIONS = Path("evals/dev-v1.jsonl")
RUNS = Path("evals/runs")
COUNT = 20
SHARES = {"live_share": 0.1, "mcp_share": 0.0, "ingest_share": 0.4, "eval_share": 0.5}
FINISHED = "ALL DONE"


def run_path(runs: Path, model: str) -> Path:
    return runs / f"qualify-{model.replace('/', '_').replace(':', '_')}.jsonl"


def pick(conn: Conn, questions: Sequence[ev.Question], count: int = COUNT) -> list[ev.Question]:
    """A mix of every type, leaving out questions whose sources aren't in the loaded filings."""
    chosen: list[ev.Question] = []
    for question in ev.mixed(questions):
        if len(chosen) == count:
            break
        if not ev.check_sources(conn, [question]):
            chosen.append(question)
    return chosen


def prepare(
    conn: Conn, gateway: Gateway, questions: Sequence[ev.Question], runs: Path = RUNS,
    say: Callable[[str], None] = print,
) -> bool:  # fmt: skip
    """Continue where yesterday stopped. True when nothing is left to do."""
    report = embed_pending(conn, gateway, say=lambda _: None)
    say(f"Indexed {report.done} passages in {report.requests} requests, {report.left} left."
        f" {report.stopped}".rstrip())  # fmt: skip
    models = [m for m in gateway.config.answer_models if m.startswith("openrouter:")]
    active = list(models)
    # One question at a time to every model, so all of them search the same index.
    for question in questions:
        for model in list(active):
            if not ev.run_answers(conn, gateway, [question], run_path(runs, model), model, say):
                active.remove(model)
        if not active:
            break
    for model in models:
        rows = ev.load_run(run_path(runs, model))
        asked = {row.id for row in rows}
        s = ev.score_answers(conn, rows, [q for q in questions if q.id in asked])
        say(f"{model}: {len(rows)} of {len(questions)} questions."
            f" Wrongly declined {s.wrongly_declined.hits} of {s.wrongly_declined.of}."
            f" Rightly declined {s.declined_unanswerable.hits} of {s.declined_unanswerable.of}."
            f" Quotes from an accepted place {s.citation_precision.hits}"
            f" of {s.citation_precision.of}."
            f" Comparisons using both sides {s.both_sides.hits} of {s.both_sides.of}."
            f" {s.chat_calls} calls.")  # fmt: skip
    done = not report.left and len(active) == len(models)
    say(FINISHED if done else "More is left for tomorrow.")
    return done
