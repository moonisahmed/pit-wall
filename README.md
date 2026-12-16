# Pit Wall

Pit Wall is a fan-facing Formula 1 regulations explainer built on
retrieval-augmented generation (RAG) over the complete official 2027 FIA
Formula 1 Regulations. Ask a question and get an answer whose claims cite
the source passages used to generate them. When the regulations don't
cover a question, it says so instead of guessing. Real data only: there
are no sample documents.

## Corpus

All six sections of the official 2027 FIA Formula 1 Regulations, 667 pages:

- Section A, General Provisions (88 pages)
- Section B, Sporting (95 pages)
- Section C, Technical (285 pages)
- Section D, Financial for Teams (67 pages)
- Section E, Financial for PU Manufacturers (61 pages)
- Section F, Operational (71 pages)

Fetched from [fia.com](https://www.fia.com/regulation/category/110) at
seed time.

## Architecture

- **Backend:** Python, FastAPI. Documents are chunked into passages, embedded
  with Cohere Embed (`embed-v4.0`, `search_document`), and stored in Postgres
  with pgvector (HNSW cosine index).
- **Asking:** the question is embedded with `search_query`; hybrid search
  merges the top vector matches (pgvector cosine) with the top keyword
  matches (Postgres full-text search, so article numbers and defined terms
  are found exactly); Cohere Rerank (`rerank-v3.5`) picks the best passages;
  weak matches below a threshold return an explicit refusal; and Cohere
  Command (`command-a-03-2025`) writes the answer with native citations.
- **Frontend:** React and TypeScript, styled to match moonisahmed.com, with
  example questions, cited source cards, and a light/dark theme.
- **Guardrails:** ingestion and seeding require an admin token; public
  questions are rate limited per IP.

The FIA regulation text is never committed to this repository. The
`/api/admin/seed-fia` endpoint downloads the current PDFs from fia.com,
extracts the text, and stores only the embedded passages in the database, so
re-seeding picks up new issues when the FIA publishes them.

## Run locally

```powershell
$env:COHERE_API_KEY = "your-key"
$env:ADMIN_TOKEN = "choose-a-long-random-token"
docker compose up --build
```

API at `http://localhost:8000`, docs at `http://localhost:8000/docs`. Then
seed the FIA regulations:

```powershell
$headers = @{ "X-Admin-Token" = $env:ADMIN_TOKEN }
# Sections A, B, D, E, F are small enough for the seed endpoint:
foreach ($s in "a","b","d","e","f") {
  Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/admin/seed-fia?section=$s" -Headers $headers
}
```

Section C (Technical, 285 pages) is better seeded locally to avoid
serverless time limits and embedding rate limits. The seed script imports
the backend, so install its dependencies first:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
$env:COHERE_API_KEY = "your-cohere-key"
$env:DATABASE_URL = "paste-from-vercel-env-vars"
python scripts\seed_fia.py c
```

Environment variables must be set in the same PowerShell session that runs
the script. If activation is blocked by execution policy, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` first. Any section can be
seeded this way (`python scripts\seed_fia.py b`), which is also the
fallback if the seed endpoint hits the embedding rate limit.

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and try: "When can lapped cars unlap themselves
under the safety car?"

## API

- `GET /api/health` — configuration booleans only, never secret values.
- `GET /api/documents` — indexed regulation sections with passage counts.
- `POST /api/ask` — `{ "question": "..." }`, answered from the regulations with citations.
- `POST /api/ingest` — admin only, add a document.
- `POST /api/admin/seed-fia?section=a..f` — admin only, fetch and (re)seed
  the official 2027 FIA regulations from fia.com, one section at a time so
  embedding stays under trial-key rate limits.

## Deploy

One Vercel project: React frontend plus the FastAPI backend as a Python
service under `/api`, with Neon Postgres (pgvector). Environment variables:
`COHERE_API_KEY`, `DATABASE_URL`, `ADMIN_TOKEN`, and optionally
`ASK_RATE_LIMIT_PER_HOUR` (default 30). After deploying, seed each section
once with the admin token (Section C locally via `scripts/seed_fia.py`).

## Limitations and next steps

- Corpus is the 2027 regulations only; re-seed when the FIA publishes a
  new issue of a section.
- Retrieval quality is not yet measured with an eval set; that is the next
  step before further tuning.
- No user accounts; ingestion is admin-token only by design.
