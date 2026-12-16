# Pit Wall

Pit Wall is a fan-facing Formula 1 explainer built on retrieval-augmented
generation (RAG). Ask about the 2027 FIA regulations, what's happening in a
race, or how stewards have judged similar incidents, and get answers whose
claims cite the source passages used to generate them. When the documents
don't cover a question, it says so instead of guessing.

Unofficial fan demo. Not affiliated with the FIA or Formula 1.

## Modes

- **Regulations** — all six sections of the official 2027 FIA Formula 1
  Regulations (A General Provisions, B Sporting, C Technical, D Financial
  for Teams, E Financial for PU Manufacturers, F Operational; 667 pages),
  fetched from [fia.com](https://www.fia.com/regulation/category/110) at
  seed time. No sample summaries in this mode.
- **Race companion** — strategy and racecraft explainers: undercut and
  overcut, pit windows, tyre degradation, dirty air, flags, team orders.
- **Stewards' precedents** — sample stewards' decisions showing how similar
  incidents were judged. These cases are fictional and labelled as samples;
  they do not describe real drivers, teams, or races.

## Architecture

- **Backend:** Python, FastAPI. Documents are chunked into passages, embedded
  with Cohere Embed (`embed-v4.0`, `search_document`), and stored in Postgres
  with pgvector (HNSW cosine index).
- **Asking:** the question is embedded with `search_query`, the top passages
  in the selected collection are retrieved by cosine similarity, weak matches
  below a threshold return an explicit refusal, and Cohere Command
  (`command-a-03-2025`) writes the answer with native citations.
- **Frontend:** React and TypeScript, styled to match moonisahmed.com, with
  mode tabs, example questions, cited source cards, and a light/dark theme.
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
seed the sample documents and the FIA regulations:

```powershell
$headers = @{ "X-Admin-Token" = $env:ADMIN_TOKEN }
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/admin/seed" -Headers $headers
# Sections A, B, D, E, F are small enough for the seed endpoint:
foreach ($s in "a","b","d","e","f") {
  Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/admin/seed-fia?section=$s" -Headers $headers
}
# Section C (Technical, 285 pages) is better seeded locally to avoid
# serverless time limits and embedding rate limits:
#   set COHERE_API_KEY and DATABASE_URL, then: python scripts/seed_fia.py c
```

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
- `GET /api/documents` — indexed documents with collection and passage counts.
- `POST /api/ask` — `{ "question": "...", "collection": "all" }` where
  collection is one of `all`, `regulations`, `companion`, `stewards`.
- `POST /api/ingest` — admin only, add a document.
- `POST /api/admin/seed` — admin only, (re)seed bundled sample documents.
- `POST /api/admin/seed-fia?section=a..f` — admin only, fetch and (re)seed
  the official 2027 FIA regulations from fia.com, one section at a time so
  embedding stays under trial-key rate limits.

## Deploy

One Vercel project: React frontend plus the FastAPI backend as a Python
service under `/api`, with Neon Postgres (pgvector). Environment variables:
`COHERE_API_KEY`, `DATABASE_URL`, `ADMIN_TOKEN`, and optionally
`ASK_RATE_LIMIT_PER_HOUR` (default 30). After deploying, run both seed
endpoints once with the admin token.

## Limitations and next steps

- Stewards' cases are fictional samples; real precedent search would ingest
  published stewards' decisions per event.
- Retrieval is vector-only; hybrid keyword search and Cohere Rerank are the
  obvious upgrades, measured with a small eval set.
- No user accounts; ingestion is admin-token only by design.
