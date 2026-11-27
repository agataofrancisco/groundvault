# GroundVault

**Permission-aware RAG that cites every claim and says "I don't know" when the evidence isn't there.**

GroundVault answers questions over a team's private documents. It only searches documents the user
is allowed to read, links every statement to the passage that supports it, and abstains instead of
guessing. It is built for legal and compliance teams, where a confident wrong answer, or a leaked
document from another client, costs more than no answer.

> All documents are synthetic. The tenants (`vm-advogados`, `norte-compliance`) are fictional.

## Highlights

- **Authorization runs before retrieval, not after.** Tenant and group filters apply inside the
  search, so a forbidden chunk never reaches the prompt. The evaluation gate fails the build on any
  cross-tenant leak.
- **Hybrid search, measured.** Dense, BM25 and hybrid (Reciprocal Rank Fusion) retrieval, compared
  on the same 75-question golden set instead of assuming hybrid wins.
- **Grounded answers with a verifier.** The model must return claims with citations. A lexical and
  numeric verifier checks each claim against its chunk. A relevance gate catches true-but-off-topic
  answers.
- **Prompt-injection defence.** Instructions embedded in documents are detected and treated as data.
- **Production habits.** Versioned, deduplicated ingestion, JSON logs with redaction, `/health`,
  Prometheus `/metrics`, CI, and a written security review.

## Architecture

```mermaid
flowchart LR
    U[User / persona] --> FE[Next.js UI]
    FE -->|JWT| API[FastAPI]
    API --> AUTH{Tenant and group filter}
    AUTH --> D[Dense search<br/>Chroma]
    AUTH --> B[BM25]
    D --> F[RRF fusion<br/>+ optional reranker]
    B --> F
    F --> G[LLM: claims + citations]
    G --> V{Verifier and<br/>relevance gate}
    V -->|supported| A[Answer with sources]
    V -->|not supported| X[Abstain]
```

More detail in [`docs/architecture.md`](docs/architecture.md).

## Results

Reference run: 75 questions, three retrieval modes, commit `4de946e`.

| Mode | recall@5 | MRR | Correct abstention | Cross-tenant leaks |
|---|---|---|---|---|
| dense | 0.720 | 0.594 | 92.0% | 0 |
| bm25 | 0.920 | 0.766 | 92.0% | 0 |
| hybrid | 0.810 | 0.694 | 92.0% | 0 |

- **Reproducible:** two independent runs on the same commit gave identical numbers.
- **In-process latency** on a local Windows machine without a GPU: p50 5–17 ms, p95 16–34 ms.
- **Honest caveat:** these use a simulated LLM and fallback embeddings. That is why dense loses to
  BM25 here. Real-model quality, semantic embeddings, the reranker effect and cost are recorded as
  `TODO: measure` in [`eval/reports/latest.md`](eval/reports/latest.md).

The [case study](docs/case-study.md) covers what went wrong and what was learned: a
non-deterministic BM25 tie-break, false abstention, and year-based versions that lexical search
can't separate.

## Tech stack

Python 3.12 · FastAPI · Pydantic v2 · ChromaDB · rank-bm25 · SQLite · optional
sentence-transformers (embeddings and cross-encoder) · Next.js 15 / React 19 · pytest · Ruff ·
Docker Compose · GitHub Actions

## Run it locally (demo mode, no API keys)

Requirements: Python 3.12 and Node 24.

**Docker** (verified on 2026-11-27: backend healthy, UI served):

```powershell
docker compose up --build    # UI http://localhost:13000 · API http://localhost:18000/health
```

**Without Docker** (PowerShell):

```powershell
python -m venv .venv; .venv\Scripts\activate
pip install -e "backend[dev]"
$env:DEMO_MODE="true"; $env:PYTHONPATH="backend"; python -m app.scripts.seed      # index the demo corpus
$env:DEMO_MODE="true"; uvicorn app.main:create_app --factory --app-dir backend --port 18000
```

```powershell
cd frontend; npm ci; npm run dev    # http://localhost:13000
```

Demo personas: `ana@vm` (labour team), `rui@vm` (tax team), `admin@vm` (tenant admin), and
`ines@norte` (a different tenant, useful for checking isolation).

## Quality checks

The same commands run in CI (`.github/workflows/ci.yml`):

```powershell
ruff check backend eval
pytest -q                      # 277 tests, including end-to-end
python eval/run_eval.py        # golden-set evaluation; exits 1 on any leak
cd frontend; npm run build
```

## API

| Route | Who | Purpose |
|---|---|---|
| `POST /auth/demo-login` | public (`DEMO_MODE` only) | demo token |
| `GET /documents`, `GET /documents/{id}` | authenticated | visible metadata |
| `POST /documents`, `DELETE /documents/{id}` | tenant admin | upload and delete |
| `POST /search` | authenticated | `dense`, `bm25` or `hybrid` search |
| `POST /ask` | authenticated | answer with claims, citations and abstention |
| `GET /health` | public | component status |
| `GET /metrics` | admin | Prometheus format |

## Known limitations

- **Single process:** local Chroma and SQLite, with no horizontal scaling.
- **Demo auth only:** no SSO, the token lives in `sessionStorage`, and `/ask` has no rate limit.
- **Self-review:** the security review was done by the author, not a third party
  ([`docs/security-review.md`](docs/security-review.md)).

## Documentation

- [`docs/architecture.md`](docs/architecture.md): components, request flow, trust boundaries.
- [`docs/decisions.md`](docs/decisions.md): decisions and the alternatives considered.
- [`docs/case-study.md`](docs/case-study.md): what was built, measured, and what's next.
- [`docs/learn/`](docs/learn/) (Portuguese): step-by-step explanations covering chunking,
  embeddings, BM25, RRF, authorization, citations, verification and prompt injection, plus
  interview questions.
- [`openspec/`](openspec/): proposal, design, specs and task list.
