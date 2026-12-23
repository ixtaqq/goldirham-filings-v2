"""Read the part figures of the saved filings from SEC again.

    uv run python evals/make_parts.py

Needed only when the reader in filings/parts.py changes. It needs SEC_CONTACT.
"""

import gzip
import json
from datetime import date
from pathlib import Path

from filings.config import settings
from filings.edgar import Edgar, FilingRef
from filings.parse import decode
from filings.parts import names_for, read_names, read_tagged

FIXTURES = Path(__file__).parent / "fixtures"


def main() -> None:
    edgar = Edgar(settings().sec_contact)
    saved = {}
    with gzip.open(FIXTURES / "corpus.jsonl.gz", "rt", encoding="utf-8") as lines:
        for line in lines:
            row = json.loads(line)
            filing = FilingRef(
                cik=row["cik"], accession=row["accession"], form=row["form"],
                period_end=date.fromisoformat(row["period_end"]),
                filed_at=date.fromisoformat(row["filed_at"]),
                document=row["source_url"].rpartition("/")[2],
            )  # fmt: skip
            html = decode(edgar.get(filing.url))
            names = read_names(edgar.labels(filing, html))
            saved[filing.accession] = [
                {
                    "concept": t.concept, "segment": t.segment, "product": t.product,
                    "names": names_for(t.product or t.segment, names), "unit": t.unit,
                    "start": t.period_start and str(t.period_start), "end": str(t.period_end),
                    "value": str(t.value),
                }
                for t in read_tagged(html)
            ]  # fmt: skip
            print(filing.accession, len(saved[filing.accession]))
    body = json.dumps(saved, ensure_ascii=False).encode()
    (FIXTURES / "parts.json.gz").write_bytes(gzip.compress(body, mtime=0))


if __name__ == "__main__":
    main()
