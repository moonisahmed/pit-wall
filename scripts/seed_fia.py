"""Seed the official 2027 FIA regulations directly into the database.

Run locally to avoid serverless time limits when embedding the full
667-page corpus, especially Section C (Technical).

Usage:
    set COHERE_API_KEY and DATABASE_URL (copy DATABASE_URL from Vercel
    project settings), then:
    python scripts/seed_fia.py            # all sections A to F
    python scripts/seed_fia.py c          # one section
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.main import FIA_SOURCES, fetch_pdf_text, ingest_document  # noqa: E402


def main() -> None:
    for name in ("COHERE_API_KEY", "DATABASE_URL"):
        if not os.environ.get(name):
            raise SystemExit(f"{name} is not set")
    wanted = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    if wanted not in ("all", "a", "b", "c", "d", "e", "f"):
        raise SystemExit("section must be all or a to f")
    for source in FIA_SOURCES:
        if wanted not in ("all", source["section"]):
            continue
        print(f"Fetching {source['title']} ...", flush=True)
        body = fetch_pdf_text(source["url"])
        count = ingest_document(source["title"], body, replace_existing=True)
        print(f"  seeded {count} passages", flush=True)


if __name__ == "__main__":
    main()
