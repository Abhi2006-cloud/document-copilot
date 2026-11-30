# Phase 01 Audit Evidence: Repository & Architecture Inspection

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Head Commit:** `bdeb3e3`
- **Auditor:** Antigravity Agent

---

## 1. Backend Runtime & Dependencies

### Runtime & Packaging [VERIFIED]
- **Language / Runtime:** Python 3.12 (`backend/pyproject.toml` requires `>=3.12`)
- **Container Base Image:** `python:3.12-slim-bookworm` (`backend/Dockerfile`)
- **Package Manager:** Astral `uv` (`backend/uv.lock`, `pyproject.toml`)
- **ASGI Framework:** FastAPI `0.146.0` with `uvicorn[standard]==0.54.0`
- **Startup Command:** `uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`
- **Port Binding:** Reads `PORT` environment variable (default: `8000`)

### Backend Dependencies (`backend/pyproject.toml`) [VERIFIED]
- `alembic==1.20.0`
- `fastapi==0.146.0`
- `httpx==0.28.1`
- `openai==3.35.1`
- `pgvector==0.5.1`
- `psycopg[binary]==3.3.6`
- `pydantic==2.14.1`
- `pydantic-ai==2.57.0`
- `pydantic-settings==2.16.0`
- `sqlalchemy==2.1.5`
- `structlog==26.1.0`
- `supabase==2.33.0`
- `uvicorn[standard]==0.54.0`
- Dev deps: `hatchling==1.32.4`, `pytest==9.1.1`, `ruff==0.17.1`

### Backend Test Results [VERIFIED]
- **Command:** `cd backend && uv run pytest -m "not integration"`
- **Result:** `48 passed in 9.41s`
- **Test Details:**
  - `tests/test_agent.py` (2 passed)
  - `tests/test_auth.py` (3 passed)
  - `tests/test_config.py` (4 passed)
  - `tests/test_embedder.py` (3 passed)
  - `tests/test_fusion.py` (5 passed)
  - `tests/test_grounding.py` (3 passed)
  - `tests/test_ingest.py` (8 passed)
  - `tests/test_main.py` (3 passed)
  - `tests/test_quality_grounding.py` (4 passed)
  - `tests/test_retriever.py` (3 passed)
  - `tests/test_streaming.py` (4 passed)
  - `tests/test_threads.py` (6 passed)
- **Integration Tests:** `uv run pytest -m "integration" --collect-only` returned 0 collected tests (all 48 are isolated unit tests).

---

## 2. Frontend Client & Build

### Framework & Tooling [VERIFIED]
- **Framework:** React 18.3.1 SPA (Strict TypeScript, Vite 6.1.0)
- **Package Manager:** `pnpm` 11.28.13 (`pnpm-lock.yaml`, `.npmrc` enforcing `minimum-release-age=10080` min / 7 days)
- **Styling:** Tailwind CSS v4 (`@tailwindcss/vite` 4.0.6, `@theme` OKLCH tokens in `src/index.css`)
- **Key Client Libraries:** `@tanstack/react-query` 5.106.1, `@supabase/supabase-js` 2.48.1, `react-router-dom` 7.1.5, `react-markdown` 10.1.0, `remark-gfm` 4.0.1, `lucide-react` 0.475.0
- **Testing Policy:** Explicitly documented in `frontend/AGENTS.md` ("No frontend tests. Do not write *.test.ts... We verify the frontend manually in the browser plus pnpm tsc --noEmit and pnpm lint").

### Frontend Verification [VERIFIED]
- **Command:** `cd frontend && ./node_modules/.bin/tsc --noEmit`
- **Result:** Code 0, 0 errors.

### Containerization & Web Server [VERIFIED]
- **Multi-stage Dockerfile:**
  - Build stage: `node:20-slim`, takes build ARGs (`VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`) and runs `pnpm build`.
  - Runner stage: `nginx:alpine` serving static output from `/usr/share/nginx/html`.
- **Nginx Configuration (`nginx.conf.template`):**
  - Dynamic `listen ${PORT};`
  - Gzip compression enabled (level 6)
  - 1-year immutable cache header for `/assets/`
  - Strict `no-cache, no-store, must-revalidate` for `/index.html`
  - SPA fallback: `error_page 404 =200 /index.html`
  - Health probe: `GET /health` returns `200 healthy\n`

---

## 3. Database, Vector Store, & Schema Migrations

### Database Engine & Schema [VERIFIED]
- **Engine:** PostgreSQL 15+ (currently Supabase PostgreSQL)
- **Schema Management:** Alembic migrations (`backend/alembic/versions/`):
  - `001_initial_schema.py`:
    - `CREATE EXTENSION IF NOT EXISTS vector`
    - Tables: `profiles`, `chat_threads`, `chat_messages`, `message_citations`, `source_documents`, `document_chunks`
    - Embedding column: `vector(1536)` (OpenAI `text-embedding-3-small` compatible)
    - Full-text search column: `search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(chunk_text, ''))) STORED`
    - Vector index: `CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)`
    - Lexical index: `CREATE INDEX ix_document_chunks_search_vector ON document_chunks USING gin (search_vector)`
  - `002_rls_policies.py`:
    - Row-Level Security policies enforcing `auth.uid() = user_id` on threads, messages, and citations
    - Note: Uses Supabase PostgreSQL auth functions (`auth.uid()`, `authenticated` role).
- **Connection Type:** Direct session connection (`postgresql://...:5432`) required for Alembic DDL.

---

## 4. Authentication & Storage

### Authentication [VERIFIED]
- **Provider:** Supabase Auth (email authentication).
- **Client Handling:** `@supabase/supabase-js` manages JWT in `localStorage`, passes Bearer token on API requests.
- **Backend Handling:** `app.auth.dependencies.get_current_user` calls `supabase.auth.get_user(token)` to validate JWT. Creates local `Profile` record matching `auth.users.id`.

### Storage Architecture [VERIFIED]
- **Document Content:** Stored directly in PostgreSQL table `source_documents` (`content_markdown` text column) and `document_chunks` (`chunk_text` text column).
- **Object Storage:** None. There is NO S3, Supabase Storage bucket, or GCS bucket used in runtime.
- **Client Cache:** Browser `localStorage` used for theme preference and Supabase auth token.

---

## 5. Environment Variables & Secrets Audit

### Backend Variables (`backend/app/config.py`) [VERIFIED]
| Variable Name | Required | Default / Expected | Sensitive |
|---|---|---|---|
| `DATABASE_URL` | Yes | Direct PostgreSQL connection string | Yes |
| `SUPABASE_URL` | Yes | `https://<ref>.supabase.co` | No |
| `SUPABASE_ANON_KEY` | Yes | Public browser-safe key | No |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Supabase server administrative key | Yes |
| `OPENAI_API_KEY` | Yes | OpenRouter / OpenAI API key | Yes |
| `OPENAI_BASE_URL` | No | `https://openrouter.ai/api/v1` | No |
| `OPENAI_CHAT_MODEL` | No | `openrouter/free` | No |
| `OPENAI_EMBEDDING_MODEL` | No | `openai/text-embedding-3-small` | No |
| `OPENAI_EMBEDDING_DIMENSIONS` | No | `1536` | No |
| `ALLOWED_ORIGINS` | No | `http://localhost:5173` | No |
| `PORT` | No | `8000` | No |

### Frontend Variables (`frontend/src/lib/env.ts`) [VERIFIED]
| Variable Name | Required | Description | Sensitive |
|---|---|---|---|
| `VITE_API_BASE_URL` | No (default `http://localhost:8000`) | Backend API base URL | No |
| `VITE_SUPABASE_URL` | Yes | Supabase project URL | No |
| `VITE_SUPABASE_ANON_KEY` | Yes | Supabase public anon key | No |

---

## 6. Existing Deployment Configuration [VERIFIED]

- **Current Hosting:** Railway (`feisty-vitality-production-0f8b.up.railway.app`)
- **Deployment Source Branch:** `product-ui`
- **Services:**
  1. Backend container (`backend/Dockerfile`)
  2. Frontend Nginx container (`frontend/Dockerfile`)
- **External Dependencies:**
  - Supabase PostgreSQL + Auth
  - OpenRouter API (LLM + Embeddings)
