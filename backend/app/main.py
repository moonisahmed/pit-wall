"""Pit Wall: fan-facing F1 regulations Q&A with Cohere Embed + Command, FastAPI + pgvector.

Pipeline: chunk -> embed (search_document) -> pgvector store;
question -> embed (search_query) -> cosine top-k -> Command A with documents
-> cited answer.

The public demo intentionally exposes only document listing and question
answering. Ingestion and regulation seeding require an admin token so visitors
cannot alter the corpus or spend the owner's Cohere credits on ingestion.
"""

import hmac
import re
import io
import os
import time
import urllib.request
from collections import defaultdict, deque
from functools import lru_cache
from threading import Lock

import cohere
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text
from pypdf import PdfReader
from sqlalchemy.pool import NullPool

EMBED_MODEL = "embed-v4.0"
CHAT_MODEL = "command-a-03-2025"
RERANK_MODEL = "rerank-v3.5"
CANDIDATES = 20
TOP_K = 4
THRESHOLD = 0.30
ASK_RATE_LIMIT = int(os.environ.get("ASK_RATE_LIMIT_PER_HOUR", "30"))
ASK_RATE_WINDOW_SECONDS = 3600

# Official 2027 FIA Formula 1 Regulations, fetched from fia.com at seed time
# so the corpus can be refreshed when a new issue is published. The text is
# stored only in the database, never committed to this repository.
FIA_SOURCES = [
    {
        "section": "a",
        "title": "reg_fia2027_section_a_general",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_a_general_provisions_-_iss_01_-_2026-12-10.pdf",
    },
    {
        "section": "b",
        "title": "reg_fia2027_section_b_sporting",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_b_sporting_-_iss_02_-_2026-12-10.pdf",
    },
    {
        "section": "c",
        "title": "reg_fia2027_section_c_technical",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf",
    },
    {
        "section": "d",
        "title": "reg_fia2027_section_d_financial_teams",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_d_financial_-_f1_teams_-_iss_01_-_2026-12-10.pdf",
    },
    {
        "section": "e",
        "title": "reg_fia2027_section_e_financial_pu",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_e_financial_-_pu_manufacturers_-_iss_01_-_2026-12-10.pdf",
    },
    {
        "section": "f",
        "title": "reg_fia2027_section_f_operational",
        "url": "https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_f_operational_-_iss_02_-_2026-12-10.pdf",
    },
]

app = FastAPI(title="Pit Wall")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://pitwall.moonisahmed.com",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)

_ask_history: dict[str, deque[float]] = defaultdict(deque)
_ask_history_lock = Lock()


class IngestRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=100_000)





class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


def _database_url() -> str:
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://north:north@localhost:5432/north",
    )
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgres://")
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


@lru_cache(maxsize=1)
def get_engine():
    # NullPool is deliberate for serverless deployments: each invocation
    # opens the connection it needs instead of retaining a local pool.
    return create_engine(_database_url(), poolclass=NullPool)


@lru_cache(maxsize=1)
def get_cohere_client():
    api_key = os.environ.get("COHERE_API_KEY")
    if not api_key:
        raise HTTPException(503, "Cohere API key is not configured")
    return cohere.ClientV2(api_key=api_key)


def require_admin(x_admin_token: str | None) -> None:
    expected = os.environ.get("ADMIN_TOKEN")
    if not expected:
        raise HTTPException(503, "Admin access is not configured")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(401, "Invalid admin token")


def enforce_ask_rate_limit(request: Request) -> None:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else ""
    if not client_ip and request.client:
        client_ip = request.client.host
    client_ip = client_ip or "unknown"

    now = time.monotonic()
    cutoff = now - ASK_RATE_WINDOW_SECONDS
    with _ask_history_lock:
        history = _ask_history[client_ip]
        while history and history[0] <= cutoff:
            history.popleft()
        if len(history) >= ASK_RATE_LIMIT:
            raise HTTPException(429, "Question limit reached. Please try again later.")
        history.append(now)


def extract_cited_document_ids(citations) -> set[str]:
    """Return document IDs from Cohere's current citation response shape."""
    return {
        source.id
        for citation in (citations or [])
        for source in (getattr(citation, "sources", None) or [])
        if getattr(source, "id", None)
    }


def chunk(text_body: str, size: int = 700, overlap: int = 80) -> list[str]:
    words = text_body.split()
    chunks, i = [], 0
    step = max(1, (size - overlap) // 6)
    while i < len(words):
        chunks.append(" ".join(words[i : i + size // 6]))
        i += step
    return [c for c in chunks if len(c) > 40]


def ensure_schema(conn) -> None:
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS passages (
                id SERIAL PRIMARY KEY,
                doc_title TEXT NOT NULL,
                text TEXT NOT NULL,
                embedding vector(1536) NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS passages_embedding_idx "
            "ON passages USING hnsw (embedding vector_cosine_ops)"
        )
    )
    # Hybrid search: a generated tsvector gives exact-match retrieval for
    # article numbers and defined terms that vector search can miss.
    conn.execute(
        text(
            "ALTER TABLE passages ADD COLUMN IF NOT EXISTS text_search tsvector "
            "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS passages_text_search_idx "
            "ON passages USING gin (text_search)"
        )
    )


def ingest_document(title: str, body: str, *, replace_existing: bool = False) -> int:
    passages = chunk(body)
    if not passages:
        raise HTTPException(400, "document produced no passages")

    client = get_cohere_client()
    vectors = []
    try:
        # Cohere accepts at most 96 texts per embed request; the FIA
        # regulations chunk into hundreds of passages.
        for start in range(0, len(passages), 96):
            batch = passages[start : start + 96]
            for attempt in range(6):
                try:
                    response = client.embed(
                        model=EMBED_MODEL,
                        texts=batch,
                        input_type="search_document",
                        embedding_types=["float"],
                    )
                    break
                except Exception as error:
                    # Trial keys cap embedding at 100k tokens per minute;
                    # seeding a large section brushes that limit. The
                    # error text does not always contain "429", so check
                    # the status code and message too.
                    status = getattr(error, "status_code", None)
                    if attempt < 5 and (status == 429 or "rate limit" in str(error).lower()):
                        time.sleep(20 * (attempt + 1))
                        continue
                    raise
            vectors.extend(response.embeddings.float_)
            # Pace batches so large sections stay under the trial limit
            # instead of relying on retries alone.
            if start + 96 < len(passages):
                time.sleep(10)
    except Exception as error:
        raise HTTPException(502, "Embedding service request failed") from error

    try:
        with get_engine().begin() as conn:
            ensure_schema(conn)
            if replace_existing:
                conn.execute(
                    text("DELETE FROM passages WHERE doc_title = :title"),
                    {"title": title},
                )
            conn.execute(
                text(
                    "INSERT INTO passages (doc_title, text, embedding) "
                    "VALUES (:title, :passage, :embedding)"
                ),
                [
                    {"title": title, "passage": passage, "embedding": str(vector)}
                    for passage, vector in zip(passages, vectors)
                ],
            )
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(503, "Database request failed") from error

    return len(passages)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "cohere_configured": bool(os.environ.get("COHERE_API_KEY")),
        "database_configured": bool(os.environ.get("DATABASE_URL")),
        "admin_configured": bool(os.environ.get("ADMIN_TOKEN")),
    }


@app.post("/api/ingest")
def ingest(
    req: IngestRequest,
    x_admin_token: str | None = Header(default=None),
):
    require_admin(x_admin_token)
    return {"ingested": ingest_document(req.title, req.text)}


def fetch_pdf_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "PitWall/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@app.post("/api/admin/seed-fia")
def seed_fia(
    section: str = "all",
    x_admin_token: str | None = Header(default=None),
):
    require_admin(x_admin_token)
    if section not in ("all", "a", "b", "c", "d", "e", "f"):
        raise HTTPException(400, "section must be all or a to f")
    sources = [
        source for source in FIA_SOURCES if section == "all" or source["section"] == section
    ]
    seeded = {}
    for source in sources:
        try:
            body = fetch_pdf_text(source["url"])
        except Exception as error:
            raise HTTPException(502, f"Could not fetch {source['title']}") from error
        seeded[source["title"]] = ingest_document(
            source["title"], body, replace_existing=True
        )
    return {"seeded": seeded, "passages": sum(seeded.values())}


def merge_candidates(vector_rows, keyword_rows):
    """Union vector and keyword hits by passage id, keeping vector scores."""
    merged = {}
    for row in keyword_rows:
        merged[row["id"]] = dict(row)
    for row in vector_rows:
        merged[row["id"]] = dict(row)
    return list(merged.values())


def extract_article_refs(passages) -> list[str]:
    """Article numbers cited by retrieved passages, in first-seen order."""
    refs = []
    for row in passages:
        for match in re.findall(r"Article\s+(\d+(?:\.\d+)+)", row["text"]):
            if match not in refs:
                refs.append(match)
    return refs


def article_pattern(ref: str) -> str:
    """Postgres regex matching an article heading or citation.

    Headings in the regulations are bare numbers ("1.2.2"), while citations
    read "Article 1.2.2". Matching only the citation form finds references
    to the article, not the article itself. The lookarounds also keep
    "A1.2.2" (a different article) from matching "1.2.2".
    """
    return r"(^|[^A-Za-z0-9.])" + ref.replace(".", r"\.") + r"([^0-9.]|\.(?![0-9])|$)"


@app.post("/api/ask")
def ask(req: AskRequest, request: Request):
    enforce_ask_rate_limit(request)
    client = get_cohere_client()

    try:
        query_embedding = client.embed(
            model=EMBED_MODEL,
            texts=[req.question],
            input_type="search_query",
            embedding_types=["float"],
        )
    except Exception as error:
        raise HTTPException(502, "Embedding service request failed") from error

    query_vector = query_embedding.embeddings.float_[0]
    try:
        with get_engine().begin() as conn:
            ensure_schema(conn)
            vector_rows = conn.execute(
                text(
                    "SELECT id, doc_title, text, "
                    "1 - (embedding <=> :query) AS score "
                    "FROM passages "
                    "ORDER BY embedding <=> :query LIMIT :limit"
                ),
                {"query": str(query_vector), "limit": CANDIDATES},
            ).mappings().all()
            keyword_rows = []
            direct_rows = []
            # A question naming an article directly should find it exactly,
            # even when full-text ranking buries the definition passage.
            for ref in extract_article_refs([{"text": req.question}]):
                direct_rows.extend(
                    conn.execute(
                        text(
                            "SELECT id, doc_title, text, "
                            "1 - (embedding <=> :query) AS score "
                            "FROM passages WHERE text ~* :pattern "
                            "ORDER BY id LIMIT :limit"
                        ),
                        {
                            "query": str(query_vector),
                            "pattern": article_pattern(ref),
                            "limit": CANDIDATES,
                        },
                    ).mappings().all()
                )
            keyword_rows.extend(direct_rows)
            keyword_rows.extend(conn.execute(
                text(
                    "SELECT id, doc_title, text, "
                    "1 - (embedding <=> :query) AS score "
                    "FROM passages "
                    "WHERE text_search @@ websearch_to_tsquery('english', :question) "
                    "ORDER BY ts_rank(text_search, websearch_to_tsquery('english', :question)) DESC "
                    "LIMIT :limit"
                ),
                {
                    "query": str(query_vector),
                    "question": req.question,
                    "limit": CANDIDATES,
                },
            ).mappings().all())
    except Exception as error:
        raise HTTPException(503, "Database request failed") from error

    candidates = merge_candidates(vector_rows, keyword_rows)
    best_vector = max((row["score"] for row in vector_rows), default=0)
    if not candidates or (best_vector < THRESHOLD and not keyword_rows):
        return {
            "answer": "I don't know - no passage in the regulations covers that.",
            "sources": [],
        }

    # Rerank the hybrid candidates down to the passages Command will cite.
    # If reranking is unavailable, fall back to vector order.
    try:
        reranked = client.rerank(
            model=RERANK_MODEL,
            query=req.question,
            documents=[row["text"] for row in candidates],
            top_n=TOP_K,
        )
        top = [candidates[result.index] for result in reranked.results]
    except Exception:
        top = sorted(candidates, key=lambda row: row["score"], reverse=True)[:TOP_K]

    # Passages for an article named in the question are always included;
    # reranking alone can bury a short definition passage.
    for row in direct_rows[:2]:
        if row["id"] not in {r["id"] for r in top}:
            top.insert(0, dict(row))

    # Cross-reference expansion: rulebook answers often depend on a cited
    # article (a definition three chunks away, say). Pull passages that
    # mention each cited article from the same section into the context.
    refs = extract_article_refs(top)
    if refs:
        try:
            with get_engine().connect() as conn:
                for ref in refs[:4]:
                    rows = conn.execute(
                        text(
                            "SELECT id, doc_title, text, "
                            "1 - (embedding <=> :query) AS score "
                            "FROM passages WHERE doc_title = ANY(:docs) "
                            "AND text ~* :pattern ORDER BY id LIMIT 2"
                        ),
                        {
                            "query": str(query_vector),
                            "docs": list({row["doc_title"] for row in top}),
                            "pattern": article_pattern(ref),
                        },
                    ).mappings().all()
                    for row in rows:
                        if row["id"] not in {r["id"] for r in top} and len(top) < TOP_K + 4:
                            top.append(dict(row))
        except Exception:
            pass  # Expansion is best effort; the reranked passages still answer.

    documents = [
        {"id": str(row["id"]), "data": {"text": row["text"]}} for row in top
    ]
    try:
        response = client.chat(
            model=CHAT_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are Pit Wall, a fan-facing Formula 1 "
                        "regulations explainer. Answer only from the "
                        "provided passages of the official 2027 FIA "
                        "Formula 1 Regulations and cite the passages you "
                        "use. Explain in plain language for a fan, and "
                        "name the regulation section or article when the "
                        "cited passage gives one. If the regulations do "
                        "not cover the question, say so."
                    ),
                },
                {"role": "user", "content": req.question},
            ],
            documents=documents,
        )
    except Exception as error:
        raise HTTPException(502, "Answer service request failed") from error

    answer = "".join(
        part.text for part in response.message.content if part.type == "text"
    )
    cited = extract_cited_document_ids(response.message.citations)
    by_id = {str(row["id"]): row for row in top}
    sources = [
        {
            "doc": by_id[document_id]["doc_title"],
            "score": round(by_id[document_id]["score"], 3),
            "text": by_id[document_id]["text"],
        }
        for document_id in cited
        if document_id in by_id
    ]
    return {"answer": answer, "sources": sources}


@app.get("/api/documents")
def documents():
    try:
        with get_engine().connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT doc_title, COUNT(*) AS passages FROM passages "
                    "GROUP BY doc_title ORDER BY doc_title"
                )
            ).mappings().all()
    except Exception as error:
        raise HTTPException(503, "Database request failed") from error
    return {"documents": [dict(row) for row in rows]}
