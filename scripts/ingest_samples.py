"""Load the bundled sample documents into a running Pit Wall API.

Usage:
    python scripts/ingest_samples.py

Set PIT_WALL_API_URL to target an API other than http://localhost:8000/api.
For the hosted demo, use https://pitwall.moonisahmed.com/api.
Set ADMIN_TOKEN to the backend's admin token before running this script.
Run this once per fresh database; ingesting again creates duplicate passages.
"""

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_URL = os.environ.get("PIT_WALL_API_URL", "http://localhost:8000/api").rstrip("/")
SAMPLE_DIR = Path(__file__).resolve().parents[1] / "sample_docs"


def ingest(path: Path) -> int:
    payload = json.dumps(
        {"title": path.stem, "text": path.read_text(encoding="utf-8")}
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    admin_token = os.environ.get("ADMIN_TOKEN")
    if admin_token:
        headers["X-Admin-Token"] = admin_token
    request = Request(
        f"{API_URL}/ingest",
        data=payload,
        headers=headers,
        method="POST",
    )
    with urlopen(request, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))
    return int(result["ingested"])


def main() -> None:
    documents = sorted(SAMPLE_DIR.glob("*.md"))
    if not documents:
        raise SystemExit(f"No sample documents found in {SAMPLE_DIR}")

    try:
        for document in documents:
            passages = ingest(document)
            print(f"{document.name}: {passages} passage(s)")
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Ingestion failed with HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise SystemExit(
            f"Could not reach {API_URL}. Start the backend with Docker Compose first."
        ) from error


if __name__ == "__main__":
    main()
