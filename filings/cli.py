"""The owner's command line: load, embed, ask, evaluate. Run `filings --help`."""

import argparse
import gzip
import json
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from filings import evaluate as ev
from filings import prepare as prep
from filings import review
from filings.ai.catalogue import fetch_catalogue, problems
from filings.ai.gateway import ACCOUNT_ID, Gateway
from filings.answer import AnswerResult, answer
from filings.companies import BY_TICKER, COMPANIES
from filings.config import Settings, settings
from filings.coverage import coverage
from filings.db import Conn, connect, migrate
from filings.edgar import Edgar
from filings.embed import QueryEmbedder, embed_pending
from filings.errors import FilingsError
from filings.ingest import (
    check_ciks,
    import_corpus,
    import_parts,
    ingest_company,
    refresh_facts,
    store_companies,
)
from filings.search import load_filings

EXAMPLES = Path("evals/examples.json")
SAMPLE = Path("evals/fixtures")
QUALIFY_QUESTIONS = 20
# The filings answer each of these, so anything but an answer means something broke.
LIVE_QUESTIONS = (
    "What does NVIDIA say about supply constraints in its latest 10-Q?",
    "What changed in Microsoft's risk factors since last year?",
    "What does AMD say about export controls in its latest 10-Q?",
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="filings", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check settings, services, CIKs and models")
    commands.add_parser("migrate", help="create or update the database tables")
    add = commands.add_parser("ingest", help="index new filings and figures")
    add.add_argument("tickers", nargs="*", type=str.upper)
    commands.add_parser("embed", help="embed passages until done or out of today's quota")
    commands.add_parser("prepare", help="before release: index and compare models, for free")
    ask = commands.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    ask.add_argument("--model", help="use only this model, as provider:id")
    commands.add_parser("live", help="ask three questions, and fail unless a model answers all")
    commands.add_parser("coverage", help="list what is indexed")
    commands.add_parser("models", help="check that configured models are still free")
    commands.add_parser("sample", help="load 11 saved filings, with no network or keys")
    commands.add_parser("examples", help="write the saved example answers")
    commands.add_parser("purge", help="delete saved questions older than 30 days")
    test = commands.add_parser("eval", help="measure retrieval or answers")
    test.add_argument("kind", choices=["retrieval", "run", "judge", "score", "check", "review"])
    test.add_argument("--questions", type=Path, default=Path("evals/dev-v2.jsonl"))
    test.add_argument("--words", action="store_true", help="search by words only, with no AI")
    test.add_argument("--model", help="the one model to test, as provider:id")
    test.add_argument("--name", default="", help="names the saved run")
    test.add_argument("--limit", type=int, default=QUALIFY_QUESTIONS)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return _run(args, settings())
    except FilingsError as error:
        print(error, file=sys.stderr)
        return 1


def _run(args: argparse.Namespace, config: Settings) -> int:
    if args.command == "doctor":
        return _doctor(config)
    if args.command == "models":
        return _models(config)
    if args.command == "migrate":
        with connect(config.database_url_direct.get_secret_value() or None) as conn:
            print("Applied:", ", ".join(migrate(conn)) or "nothing new")
        return 0
    with connect() as conn:
        if args.command == "ingest":
            return _ingest(conn, config, args.tickers)
        if args.command == "embed":
            report = embed_pending(conn, Gateway(conn, config))
            print(f"Embedded {report.done} passages in {report.requests} requests.")
            if report.stopped:
                print(f"{report.stopped} {report.left} passages left. Run again to resume.")
            return 0
        if args.command == "prepare":
            gateway = Gateway(conn, config.model_copy(update=prep.SHARES))
            prep.prepare(conn, gateway, prep.pick(conn, ev.load_questions(prep.QUESTIONS)))
            return 0
        if args.command == "ask":
            models = [args.model] if args.model else None
            result = answer(conn, Gateway(conn, config), args.question, models=models)
            show(result)
            return 2 if result.status in ("changes", "quota", "unavailable") else 0
        elif args.command == "live":
            return _live(conn, Gateway(conn, config))
        elif args.command == "coverage":
            found = coverage(conn, config.embedding_model)
            for company in found.companies:
                print(f"{company.ticker:6}{len(company.filings):3} filings"
                      f"{company.passages:7} passages{company.embedded:7} embedded")  # fmt: skip
            print("\n".join(found.gaps))
        elif args.command == "sample":
            _sample(conn)
        elif args.command == "examples":
            return _examples(conn, config)
        elif args.command == "purge":
            print(purge(conn))
        elif args.command == "eval":
            return _eval(conn, config, args)
    return 0


def _live(conn: Conn, gateway: Gateway) -> int:
    """The weekly check. It never accepts a saved answer, which would hide a broken model."""
    broken = []
    for question in LIVE_QUESTIONS:
        print(f"\n## {question}")
        result = answer(conn, gateway, question, use_cache=False)
        show(result)
        if result.status not in ("answered", "partial"):
            broken.append(f"{question} No answer: {result.status}. {result.message}".strip())
        elif not any(claim.quotes for claim in result.claims):
            broken.append(f"{question} The answer is empty, or has no quotes.")
    print("\n" + ("\n".join(["Failed:", *broken]) if broken else "All three were answered."))
    return 1 if broken else 0


def _sample(conn: Conn) -> None:
    """Enough real data to run everything on a new machine, and in CI."""
    ids = import_corpus(conn, SAMPLE / "corpus.jsonl.gz")
    facts = json.loads(gzip.decompress((SAMPLE / "facts.json.gz").read_bytes()))
    for cik, body in facts.items():
        refresh_facts(conn, int(cik), body)
    parts = import_parts(conn, SAMPLE / "parts.json.gz")
    print(f"Loaded {len(ids)} passages, figures for {len(facts)} companies and {parts} figures"
          " for their parts.")  # fmt: skip


def _doctor(config: Settings) -> int:
    failures = 0

    def report(name: str, problem: str = "") -> None:
        nonlocal failures
        failures += bool(problem)
        print(f"{'FAIL' if problem else 'ok':5}{name}{': ' + problem if problem else ''}")

    try:
        with connect() as conn:
            row = conn.execute("SELECT count(*) FROM filings").fetchone()
        report(f"database, {row[0] if row else 0} filings")
    except Exception as error:
        report("database", str(error).splitlines()[0])
    try:
        wrong = check_ciks(Edgar(config.sec_contact))
        report("SEC access and company CIKs", "; ".join(wrong))
    except FilingsError as error:
        report("SEC access", str(error))
    report("OpenRouter key", "" if config.openrouter_api_key.get_secret_value() else "not set")
    groq = bool(config.groq_api_key.get_secret_value())
    if groq and not config.groq_has_no_billing:
        report("Groq", "GROQ_HAS_NO_BILLING isn't true, so Groq is never called")
    else:
        report("Groq key" if groq else "Groq key (optional, not set)")
    cloudflare = config.cloudflare_api_token.get_secret_value() and config.cloudflare_account_id
    if cloudflare and not ACCOUNT_ID.fullmatch(config.cloudflare_account_id):
        report("Cloudflare", "CLOUDFLARE_ACCOUNT_ID needs 32 characters, only 0-9 and a-f")
    elif cloudflare and not config.cloudflare_on_free_plan:
        report("Cloudflare", "CLOUDFLARE_ON_FREE_PLAN isn't true, so search uses words only")
    else:
        report("Cloudflare key" if cloudflare else "Cloudflare key (not set: words only)")
    secret = config.session_secret.get_secret_value()
    report("session secret", "" if len(secret) >= 32 else "needs at least 32 characters")
    try:
        failures += _models(config)
    except httpx.HTTPError as error:
        report("model catalogue", type(error).__name__)
    return min(failures, 1)


def _models(config: Settings) -> int:
    """Used by the daily job, which opens an issue when this fails."""
    named = [*config.answer_models, config.judge_model, config.embedding_model]
    models = sorted({m.removeprefix("openrouter:") for m in named if m.startswith("openrouter:")})
    with httpx.Client() as http:
        found = problems(models, fetch_catalogue(http), datetime.now(UTC).date())
    print("\n".join(found) or f"All {len(models)} OpenRouter models are listed and free.")
    return 1 if found else 0


def _ingest(conn: Conn, config: Settings, tickers: Sequence[str]) -> int:
    unknown = [t for t in tickers if t not in BY_TICKER]
    if unknown:
        raise FilingsError(f"Not covered: {', '.join(unknown)}.")
    edgar = Edgar(config.sec_contact)
    if wrong := check_ciks(edgar):
        raise FilingsError("Company numbers don't match SEC's list. " + "; ".join(wrong))
    store_companies(conn)
    failed = []
    for company in COMPANIES:
        if tickers and company.ticker not in tickers:
            continue
        try:
            report = ingest_company(conn, edgar, company)
        except FilingsError as error:
            conn.rollback()
            failed.append(f"{company.ticker}: {error}")
            continue
        conn.commit()
        failed += report.failed
        print(f"{company.ticker}: {len(report.added)} added, {report.unchanged} unchanged,"
              f" parts read from {len(report.parts)}")  # fmt: skip
    print("\n".join(failed))
    return 1 if failed else 0


def _examples(conn: Conn, config: Settings) -> int:
    """Save only real results. A question that can't be answered today is left out."""
    gateway = Gateway(conn, config)
    kept: list[AnswerResult] = []
    for question in json.loads(EXAMPLES.read_text(encoding="utf-8")):
        result = answer(conn, gateway, question, purpose="eval")
        print(f"{result.status:12} {question}")
        if result.status in ("answered", "partial", "declined", "changes"):
            kept.append(result)
    with conn.transaction():
        conn.execute("UPDATE answers SET is_example = false WHERE is_example")
        for result in kept:
            conn.execute(
                "INSERT INTO answers (cache_key, question, result, model, prompt_version,"
                " is_example) VALUES (%s, %s, %s, %s, %s, true) ON CONFLICT (cache_key) DO UPDATE"
                " SET result = excluded.result, is_example = true, created_at = now()",
                (f"example:{result.question}", result.question, result.model_dump_json(),
                 result.model, result.prompt_version),
            )  # fmt: skip
    print(f"Saved {len(kept)} examples.")
    return 0


def purge(conn: Conn) -> str:
    """Delete visitors' questions after 30 days, as the site promises."""
    answers = conn.execute(
        "DELETE FROM answers WHERE NOT is_example AND created_at < now() - interval '30 days'"
    ).rowcount
    limits = conn.execute(
        "DELETE FROM rate_limits WHERE window_start < now() - interval '2 days'"
    ).rowcount
    conn.commit()
    return f"Deleted {answers} old questions and {limits} old request counts."


def _eval(conn: Conn, config: Settings, args: argparse.Namespace) -> int:
    questions = ev.load_questions(args.questions)
    if args.kind == "review":
        review.serve(conn, args.questions)
        return 0
    if args.kind == "check":
        wrong = ev.check_sources(conn, questions)
        print("\n".join(wrong) or f"All sources of {len(questions)} questions are in the filings.")
        return 1 if wrong else 0
    waiting = sum(q.checked_by is None for q in questions)
    if waiting and args.questions.stem.startswith("heldout"):
        raise FilingsError(f"The owner still has to check {waiting} of these questions. They are"
                           " run once, at release, so they can't be tried out before.")  # fmt: skip
    gateway = Gateway(conn, config)
    if args.kind == "retrieval":
        embedder = None if args.words else QueryEmbedder(conn, gateway, "eval")
        find = ev.finder(conn, config.embedding_model, embedder)
        score, rows = ev.score_retrieval(conn, questions, find)
        how = "by words only" if args.words else "by words, and by meaning where it's ready"
        print(f"{len(load_filings(conn))} filings, {how}")
        print(score.model_dump_json(indent=2))
        for row in rows:
            if row.recall_at_10 < 1 or row.wrong_filing:
                missed = "wrong filing" if row.wrong_filing else "missed"
                print(f"  {missed} {row.id}: {row.recall_at_10:.2f}, searched {row.scope[:90]}")
        return 0
    name = args.name or f"{date.today()}-{(args.model or 'ladder').replace('/', '_')}"
    path = Path("evals/runs") / f"{name.replace(':', '_')}.jsonl"
    if args.kind == "run":
        chosen = ev.mixed(questions)[: args.limit] if args.limit else questions
        return 0 if ev.run_answers(conn, gateway, chosen, path, args.model) else 2
    rows_run = ev.load_run(path)
    if args.kind == "judge":
        return 0 if ev.judge(gateway, rows_run, path.with_suffix(".judge.jsonl")) else 2
    print(ev.score_answers(conn, rows_run, questions).model_dump_json(indent=2))
    return 0


def show(result: AnswerResult) -> None:
    print(f"[{result.status}] {result.message}".rstrip())
    for claim in result.claims:
        print(f"\n- {claim.text}")
        for quote in claim.quotes:
            print(f'    "{quote.text}"\n    {quote.label}, {quote.section_title}')
        for fact in claim.facts:
            print(f"    Reported: {fact.display}, {fact.period}, {fact.form} {fact.accession}")
    for item in result.not_found:
        print(f"\nNot found: {item}")
    for fact in result.nearest_facts:
        print(f"  Reported instead: {fact.display}, {fact.period}")
    for passage in result.closest:
        print(f"  Closest: {passage.company} {passage.form} {passage.period_end},"
              f" {passage.section_title}: {passage.text[:120]!r}")  # fmt: skip
    if result.model:
        print(f"\nWritten by {result.model} in {result.chat_calls} calls.")


if __name__ == "__main__":
    raise SystemExit(main())
