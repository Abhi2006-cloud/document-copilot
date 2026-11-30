# Pre-Provisioning Security Audit: Supabase Service Role Key

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.0.0
- **Audit Scope:** Complete read-only audit of `SUPABASE_SERVICE_ROLE_KEY` usage, JWT verification, database access paths, and runtime secret requirements.
- **Operating Constraints:** Read-only inspection; zero application code modifications; zero key rotations; zero cloud provisioning; zero production connections.

---

## 1. Executive Summary & Core Verdict

| Audit Question | Verified Finding | Evidence / Citation |
|---|---|---|
| **Is `SUPABASE_SERVICE_ROLE_KEY` functionally required by the backend?** | **NO. It is 100% dead code at runtime.** | Defined only in `get_supabase_service_client()`, which has **zero callers** in the entire codebase. |
| **Does JWT verification require the service-role key?** | **NO. It already uses the anon key.** | `backend/app/auth/dependencies.py` calls `get_supabase_client()`, which is initialized with `SUPABASE_ANON_KEY`. |
| **Do user data operations use the service-role client?** | **NO. Zero operations use PostgREST.** | All chats, messages, documents, and vectors interact with Postgres via SQLAlchemy (`DATABASE_URL`). |
| **Does any user operation bypass RLS via this key?** | **NO.** | The key is not used for data access. RLS enforcement is governed at the PostgreSQL engine level via `DATABASE_URL`. |
| **Is the key exposed in frontend code, logs, or responses?** | **NO. Completely absent.** | Verified via AST and regex audits across frontend, logging pipelines, and API schemas. |
| **Why is the key present in the backend at all?** | **Pydantic configuration artifact.** | `backend/app/config.py:29` declares `supabase_service_role_key: str = Field(...)`, requiring an env var at boot. |

### Core Architectural Verdict
The real Supabase `service_role` key **should NOT be provisioned in GCP Secret Manager**. Because the backend never executes any administrative actions or PostgREST calls with it, provisioning the high-privilege service-role key introduces unnecessary blast radius without any operational benefit. The backend's Pydantic startup validation can be satisfied safely without exposing a privileged secret.

---

## 2. Files and Functions Inspected (Exhaustive Inventory)

Every file and function referencing Supabase clients, authentication tokens, and database access was inspected:

```
Document Copilot Codebase
├── backend/app/
│   ├── config.py                     [INSPECTED: Settings schema & validator]
│   ├── main.py                       [INSPECTED: Startup & logging middleware]
│   ├── auth/
│   │   ├── dependencies.py           [INSPECTED: get_current_user & JWT verification]
│   │   └── schemas.py                [INSPECTED: AuthenticatedUser model]
│   ├── api/
│   │   ├── threads.py                [INSPECTED: Chat & message endpoints]
│   │   └── schemas.py                [INSPECTED: API request/response contracts]
│   ├── database/
│   │   ├── supabase.py               [INSPECTED: Client factories (anon vs. service)]
│   │   ├── session.py                [INSPECTED: SQLAlchemy engine & sessionmaker]
│   │   ├── models.py                 [INSPECTED: Profile, ChatThread, Message, etc.]
│   │   ├── chats.py                  [INSPECTED: Thread & message CRUD]
│   │   └── documents.py              [INSPECTED: Ingested filings & chunk storage]
│   └── retrieval/
│       ├── retriever.py              [INSPECTED: Hybrid search execution]
│       └── queries.py                [INSPECTED: pgvector & FTS raw SQL queries]
├── backend/ingest/
│   └── ingest_corpus.py              [INSPECTED: SEC filings ingestion CLI]
├── backend/tests/
│   ├── test_auth.py                  [INSPECTED: Auth dependency mock tests]
│   └── test_config.py                [INSPECTED: Configuration unit tests]
└── frontend/src/
    ├── lib/
    │   ├── supabase.ts               [INSPECTED: Browser Supabase JS client]
    │   ├── env.ts                    [INSPECTED: Frontend env validation]
    │   ├── http.ts                   [INSPECTED: Bearer token injection]
    │   └── sse.ts                    [INSPECTED: SSE streaming auth header]
    └── pages/
        └── AuthPage.tsx              [INSPECTED: Client-side login & signup]
```

---

## 3. Deep-Dive Audit Findings

### 3.1 Exact Service-Role Key Usage in the Codebase

A repository-wide search reveals that `SUPABASE_SERVICE_ROLE_KEY` appears in exactly two application source files:

1. **`backend/app/config.py` (Lines 29–31, 113–120):**
   ```python
   supabase_service_role_key: str = Field(
       ..., description="Supabase service-role secret key (backend only)"
   )
   ```
   - Declared as a required field without a default value (`...`).
   - Validated by `@field_validator(..., mode="before")` to verify that the value is non-empty.
   - If the environment variable `SUPABASE_SERVICE_ROLE_KEY` is missing or empty, Pydantic raises a `ValidationError` on startup, preventing the application from booting.

2. **`backend/app/database/supabase.py` (Lines 29–42):**
   ```python
   async def get_supabase_service_client() -> AsyncClient:
       """
       Return a shared async Supabase client initialized with the service-role key.

       Only used server-side for privileged writes (like ingestion) or admin actions.
       Never exposed to client code or sent to the browser.
       """
       global _async_service_client
       if _async_service_client is None:
           _async_service_client = await create_async_client(
               settings.supabase_url,
               settings.supabase_service_role_key,
           )
       return _async_service_client
   ```
   - This factory function initializes `create_async_client` using `settings.supabase_service_role_key`.
   - **Crucial Finding:** An AST and grep audit reveals that `get_supabase_service_client` is **NEVER called anywhere in the entire codebase**.
     - Not in `backend/app/`
     - Not in `backend/ingest/`
     - Not in `backend/tests/`
     - Not in any script, migration, or CLI tool.
   - The comment in `backend/app/database/supabase.py` claiming it is used for "document ingestion" is **factually outdated**: document ingestion was implemented via direct SQLAlchemy session writes in `backend/ingest/ingest_corpus.py` and `backend/app/database/documents.py`.

### 3.2 JWT Verification Architecture & Anon Key Suitability

The audit examined whether JWT authentication requires the service-role key or can function with the anon key:

1. **Inspection of `backend/app/auth/dependencies.py` (Lines 42–52):**
   ```python
   token = credentials.credentials
   supabase = await get_supabase_client()

   try:
       response = await supabase.auth.get_user(token)
   except Exception as exc:
       raise HTTPException(...)
   ```
2. **Client Verification:**
   `get_supabase_client()` is defined in `backend/app/database/supabase.py` (Lines 18–26):
   ```python
   async def get_supabase_client() -> AsyncClient:
       """Return a shared async Supabase client initialized with the anon key."""
       global _async_anon_client
       if _async_anon_client is None:
           _async_anon_client = await create_async_client(
               settings.supabase_url,
               settings.supabase_anon_key,
           )
       return _async_anon_client
   ```
3. **Protocol Analysis:**
   - The dependency **already uses the browser-safe `SUPABASE_ANON_KEY`**.
   - When `supabase.auth.get_user(token)` executes, the Supabase Python SDK sends an HTTP request:
     ```http
     GET /auth/v1/user HTTP/1.1
     Host: <project-ref>.supabase.co
     apikey: <SUPABASE_ANON_KEY>
     Authorization: Bearer <USER_JWT_TOKEN>
     ```
   - Supabase Auth (GoTrue) verifies the JWT signature against the project's secret/JWKS, validates expiry, and returns the authenticated user object.
   - **Verdict:** JWT verification is **already fully operational using the anon key**. The service-role key is neither used nor needed for user authentication.

### 3.3 Database Operations & Row-Level Security (RLS) Inspection

The audit traced how user data, SEC documents, chunks, and embeddings are read and written:

1. **User Profile Creation (`backend/app/auth/dependencies.py:66–70`):**
   ```python
   profile = db.get(Profile, user_id)
   if profile is None:
       profile = Profile(id=user_id, email=email)
       db.add(profile)
       db.commit()
   ```
   - Operates via SQLAlchemy `db: Session`, connecting to PostgreSQL over `DATABASE_URL`.
2. **Chat Threads & Messages (`backend/app/database/chats.py`):**
   - All CRUD functions (`get_user_threads`, `create_thread`, `create_message`, `delete_thread`) operate via SQLAlchemy queries:
     ```python
     stmt = select(ChatThread).where(ChatThread.user_id == user_id)
     ```
   - Direct PostgreSQL connection; zero PostgREST calls.
3. **Hybrid Retrieval (`backend/app/retrieval/retriever.py` & `queries.py`):**
   - Dense vector search executes `SET LOCAL ivfflat.probes` / cosine similarity via SQLAlchemy.
   - Lexical search executes `websearch_to_tsquery` via SQLAlchemy.
   - Direct PostgreSQL connection; zero PostgREST calls.
4. **SEC Filing Ingestion (`backend/ingest/ingest_corpus.py`):**
   - Parses HTML, chunks text, generates embeddings via OpenAI SDK, and writes rows using `SessionLocal()` via SQLAlchemy.
   - Direct PostgreSQL connection; zero PostgREST calls.
5. **Supabase Object Storage:**
   - Zero references to Supabase Storage (`supabase.storage`). Source filings are stored directly in PostgreSQL column `source_documents.content_markdown`.
6. **RLS Bypass Analysis:**
   - Because the backend does NOT use Supabase PostgREST, the Supabase `service_role` key **cannot be used to bypass RLS**.
   - In PostgreSQL, RLS enforcement depends solely on the database role connecting via `DATABASE_URL`.
   - In Phase 3, we designed Option B RLS (`OPTION_B_REVISED_RLS_DESIGN.md`) where the backend executes within transaction-scoped `SET LOCAL ROLE authenticated` and `SET LOCAL request.jwt.claims`.
   - **Verdict:** Ordinary user data operations use the direct PostgreSQL connection and cannot bypass RLS via any HTTP API key.

### 3.4 Leakage & Exposure Audit (Frontend, Logs, Responses)

| Surface | Inspection Method | Result | Evidence |
|---|---|---|---|
| **Frontend Source Code** | `git grep -in "service_role"` in `frontend/src/` | **Zero matches** | Frontend imports only `VITE_SUPABASE_ANON_KEY` via `frontend/src/lib/env.ts`. |
| **Frontend Production Bundle** | Audit of `frontend/dist/` build chunks | **Zero matches** | Vite bundle only contains public anon key. |
| **Application Logging** | Audit of `structlog` calls in `backend/app/` | **Clean** | No logger calls output `settings` or keys. |
| **Error Handlers** | Audit of `HTTPException` detail strings | **Clean** | Auth failures return generic static string `"Invalid or expired authentication token"`. |
| **API Response Models** | Audit of Pydantic schemas in `backend/app/api/schemas.py` | **Clean** | Response models expose thread/message IDs, content, citations, and timestamps only. |

---

## 4. Why `SUPABASE_SERVICE_ROLE_KEY` Exists & Options for GCP

### The Root Cause
The presence of `SUPABASE_SERVICE_ROLE_KEY` is an artifact of early boilerplate design:
1. Early architecture docs envisioned using the Supabase client for administrative ingestion writes.
2. In practice, the team implemented document storage, pgvector queries, and Alembic migrations directly over PostgreSQL via SQLAlchemy (`DATABASE_URL`).
3. The helper `get_supabase_service_client` was left in `backend/app/database/supabase.py` without any callers.
4. `backend/app/config.py` retained `supabase_service_role_key: str = Field(...)` as a required field.

### Options for GCP Secret Manager Deployment

Because our operational rules prohibit modifying application code before deployment approval, we evaluate three paths:

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ Evaluation of Options for SUPABASE_SERVICE_ROLE_KEY                                     │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ Option 1: Provide Anon Key as the Value (RECOMMENDED ZERO-CODE SOLUTION)                │
│ - Set Cloud Run environment variable SUPABASE_SERVICE_ROLE_KEY equal to anon key string.│
│ - Satisfies Pydantic non-empty validation at startup.                                   │
│ - Zero real service-role secret created in Secret Manager (reduces active secrets to 2).│
│ - Zero risk of administrative credential compromise if Cloud Run environment is leaked. │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ Option 2: Provision Real Service Role Key in Secret Manager (LEGACY BACKWARD COMPATIBLE)│
│ - Store real service-role key in Secret Manager as secret #3.                           │
│ - Cloud Run mounts it to container environment.                                         │
│ - Incurs unnecessary blast radius: a super-admin key is stored and mounted for code     │
│   that never executes it.                                                               │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ Option 3: Code Remediation (CLEANEST ARCHITECTURE - REQUIRES USER APPROVAL)             │
│ - In Phase 5/6, remove supabase_service_role_key from backend/app/config.py.            │
│ - Remove dead helper get_supabase_service_client from backend/app/database/supabase.py. │
│ - Permanently eliminates the configuration variable and secret requirement.             │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Recommended Runtime Secret Inventory

Based on the evidence that `SUPABASE_SERVICE_ROLE_KEY` is completely unused at runtime:

### 5.1 Genuinely Required Runtime Secrets (Stored in GCP Secret Manager)

Only **2 active secrets** are genuinely required for production operation:

| Secret Name | Purpose | Nature | Risk if Compromised |
|---|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string for Supabase Session Pooler (contains DB password). | Database Credential | Direct database read/write access. |
| `OPENAI_API_KEY` | API key for OpenRouter or OpenAI (contains billing attachment). | API Billing Credential | Third-party LLM API spend. |

*Secret Manager Headroom:* Utilizing only 2 secrets leaves **4 free secret versions** (33% utilization of the 6-version Always Free allowance), providing ample headroom for rotation.

### 5.2 Ordinary Runtime Configuration (Injected as Cloud Run Plain Environment Variables)

All remaining variables are non-sensitive configuration parameters:

| Variable Name | Recommended Value | Nature / Justification |
|---|---|---|
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | Public project endpoint. |
| `SUPABASE_ANON_KEY` | `sb_publishable_...` (or standard JWT anon key) | Browser-safe public API key designed for client distribution. |
| `SUPABASE_SERVICE_ROLE_KEY` | Same value as `SUPABASE_ANON_KEY` (or dummy string) | Satisfies Pydantic startup validation without exposing admin credentials. |
| `OPENAI_BASE_URL` | `https://openrouter.ai/api/v1` | Public API gateway URL. |
| `OPENAI_CHAT_MODEL` | `openrouter/free` | Model identifier string. |
| `OPENAI_EMBEDDING_MODEL`| `openai/text-embedding-3-small` | Embedding model identifier string. |
| `OPENAI_EMBEDDING_DIMENSIONS` | `1536` | Integer vector dimension. |
| `ALLOWED_ORIGINS` | `https://<firebase-app>.web.app,https://<firebase-app>.firebaseapp.com` | CORS domain whitelist. |
| `AGENT_MAX_TOOL_CALLS` | `5` | Integer execution limit. |
| `AGENT_MAX_ITERATIONS` | `6` | Integer reasoning loop limit. |
| `RETRIEVAL_MAX_CHUNKS` | `8` | Integer retrieval limit. |
| `RETRIEVAL_MAX_NEIGHBORS`| `2` | Integer context window limit. |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Integer token limit. |
| `HTTP_TIMEOUT_SECONDS` | `60.0` | Float timeout parameter. |
| `MAX_RETRIES` | `2` | Integer retry limit. |
| `PORT` | `8080` | Container listening port (injected by Cloud Run). |

---

## 6. Remaining Security Risks & Mitigation

1. **`DATABASE_URL` is the True Master Credential:**
   - Because all application data paths (chats, users, SEC filings) interact directly with PostgreSQL via SQLAlchemy, `DATABASE_URL` is the primary high-value secret.
   - *Mitigation:* Ensure `DATABASE_URL` is strictly stored in Secret Manager, mounted via Cloud Run `secretKeyRef`, and scoped with Option B non-superuser database roles in Phase 5.
2. **Supabase Auth Network Dependency:**
   - Every authenticated request calls `supabase.auth.get_user(token)` over HTTP to `<project-ref>.supabase.co`.
   - *Mitigation:* If Supabase Auth experiences latency or network hiccups, requests can time out. The 60-second HTTP timeout and health check separation (`/health` does not check Supabase) prevent cascading container restarts.
3. **Pydantic Validation Failure on Empty Secret:**
   - If an operator leaves `SUPABASE_SERVICE_ROLE_KEY` unset in Cloud Run environment variables, the container will crash immediately on boot with `pydantic_core._pydantic_core.ValidationError`.
   - *Mitigation:* Document explicitly in the Phase 6 deployment runbook that `SUPABASE_SERVICE_ROLE_KEY` must be populated with the browser-safe anon key string to satisfy startup checks without provisioning a real service-role secret.

---

## 7. Audit Conclusion & Next Steps

1. **Conclusion:** `SUPABASE_SERVICE_ROLE_KEY` is not required by Document Copilot's runtime logic. JWT verification uses `SUPABASE_ANON_KEY`, and all data queries execute via SQLAlchemy over `DATABASE_URL`.
2. **Next Steps:** Await user instruction on whether to:
   - A) Keep `SUPABASE_SERVICE_ROLE_KEY` populated with the safe `SUPABASE_ANON_KEY` in Cloud Run plain env vars (reducing Secret Manager secrets from 3 to 2).
   - B) Maintain the original 3-secret plan in Secret Manager.
   - C) Approve a future 2-line code remediation to remove the dead configuration in Phase 5.
   - **No code or cloud resources were modified during this audit.**
