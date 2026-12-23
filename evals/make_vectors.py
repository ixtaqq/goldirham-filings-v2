"""Make the saved vectors behind the search check in CI, with the model that visitors use.

    DATABASE_URL=<an empty local database> uv run python evals/make_vectors.py

Run it when the embedding model, the passages or the practice questions change. It needs the
Cloudflare settings and sends about 140 free requests, fewer when the database already has them.
Set LIVE_SHARE=0.3 and EVAL_SHARE=0.2 so that the questions fit."""

import hashlib
import json
from pathlib import Path

import numpy as np

from filings import evaluate as ev
from filings.ai.gateway import Gateway
from filings.config import settings
from filings.db import connect, migrate
from filings.embed import QueryEmbedder, embed_pending
from filings.ingest import import_corpus
from filings.resolve import without_filing

EVALS = Path(__file__).parent
FIXTURES = EVALS / "fixtures"
SETS = ("dev-v2", "dev-everyday")


def main() -> None:
    model = settings().embedding_model
    with connect() as conn:
        migrate(conn)
        ids = import_corpus(conn, FIXTURES / "corpus.jsonl.gz")
        gateway = Gateway(conn, settings())
        report = embed_pending(conn, gateway)
        if report.left:
            raise SystemExit(f"{report.left} passages still need a vector. {report.stopped}")
        rows = conn.execute(
            "SELECT c.id, c.text, e.vector::text FROM chunks c"
            " JOIN embeddings e ON e.chunk_id = c.id AND e.model = %s WHERE c.id = ANY(%s)",
            (model, ids),
        ).fetchall()
        held = {int(i): (text, json.loads(vector)) for i, text, vector in rows}
        ask = QueryEmbedder(conn, gateway, "eval")
        asked = {}
        for name in SETS:
            for question in ev.load_questions(EVALS / f"{name}.jsonl"):
                wanted = question.gold_spans
                if wanted and len(ev.locate(conn, wanted)) == len(wanted):
                    asked[question.question] = ask(without_filing(question.question))
    missing = [question for question, vector in asked.items() if vector is None]
    if missing:
        raise SystemExit(f"{len(missing)} questions still need a vector. Run this again later.")
    texts = "\n".join(held[i][0] for i in ids)
    np.save(FIXTURES / "passage_vectors.npy", np.array([held[i][1] for i in ids], "float16"))
    np.save(FIXTURES / "question_vectors.npy", np.array(list(asked.values()), "float16"))
    manifest = {
        "embedding_model": model,
        "passages": len(ids),
        "passages_sha256": hashlib.sha256(texts.encode()).hexdigest(),
        "questions": list(asked),
    }
    (FIXTURES / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Saved {len(ids)} passages and {len(asked)} questions for {model}.")


if __name__ == "__main__":
    main()
