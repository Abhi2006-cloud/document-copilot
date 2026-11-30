# Phase 3 Evidence: Local Deployment Readiness & Remediation Audit

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Scope:** Verification of local container packaging, controlled remediation pass, backend startup, frontend build, test suites, environment variable inventory, healthcheck endpoints, SSE compatibility, Alembic migrations, and security/RLS prerequisites.

---

## 1. Controlled Remediation Pass — Implemented Changes

Three local changes were approved by the user and implemented during this pass:

1. **`backend/.env.example` Created:** Complete template containing variable names, descriptions, and safe dummy examples. Zero secrets copied.
2. **`backend/Dockerfile` Remediated:**
   - Transformed into a clean multi-stage build (`builder` with `uv`, `runner` without `uv`).
   - Configured non-root execution (`appuser:appgroup`, UID/GID 10001).
   - Eliminated unnecessary build tools and caches from the runtime image (`uv`, `uvx`, wheel build caches removed).
   - Removed `alembic upgrade head` from web-server startup command (`CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]`).
3. **`frontend/firebase.json` Created:** Production Firebase Hosting configuration with single-page application fallback rewrite (`"source": "**", "destination": "/index.html"`) and immutable caching headers for static assets.

---

## 2. Container & Packaging Readiness Verification

### 2.1 Remediated Backend Dockerfile Build
- **Build Command Executed:**
  ```bash
  docker build -t document-copilot-backend:phase3-remediation ./backend
  ```
- **Build Result:**
  - Status: `[VERIFIED]` Success (exited code 0 in 26.8s)
  - Uncompressed Local Image Size: **619 MB** (Reduced by 70 MB from 689 MB)
  - Estimated Compressed Storage on Artifact Registry: `[ESTIMATED]` **~170–190 MiB** (well within GCP 512 MiB free tier allowance)
  - Build Tool Removal: `which uv` inside runner image returns `no uv` (exit code 1).

### 2.2 Container Startup & Non-Root Execution Verification
- **Run Command Executed (Default Entrypoint):**
  ```bash
  docker run -d --name test-dcopilot-remediated -p 8082:8080 \
    -e PORT=8080 \
    -e SUPABASE_URL=https://dummy.supabase.co \
    -e SUPABASE_ANON_KEY=dummyanonkey12345678901234567890 \
    -e SUPABASE_SERVICE_ROLE_KEY=dummyservicerole1234567890 \
    -e DATABASE_URL=postgresql://user:pass@localhost:5432/dummy \
    -e OPENAI_API_KEY=dummyopenai1234567890 \
    document-copilot-backend:phase3-remediation
  ```
- **Non-Root User Verification:**
  ```bash
  docker exec test-dcopilot-remediated id
  ```
  - **Result:** `[VERIFIED]` `uid=10001(appuser) gid=10001(appgroup) groups=10001(appgroup)`
- **Liveness Probe / Healthcheck Verification:**
  ```bash
  curl -i http://localhost:8082/health
  ```
  - **Result:** `[VERIFIED]`
    ```http
    HTTP/1.1 200 OK
    date: Wed, 18 Nov 2026 11:34:59 GMT
    server: uvicorn
    content-length: 15
    content-type: application/json
    vary: Origin

    {"status":"ok"}
    ```
- **Operational Limitation Statement:**
  > [!IMPORTANT] Distinction Between Container Startup vs. Database-Backed Application Startup
  > While the container startup, non-root process supervision, and `/health` probe are verified `[VERIFIED]`, **a successful production startup cannot be claimed without a reachable test database**. Real database-backed queries, profile initialization, and schema migrations will only be validated when an isolated non-production Supabase instance is provisioned and reachable in Phase 5.

---

## 3. Frontend Build & SPA Fallback Verification

### 3.1 Production Bundle Build
```bash
pnpm --prefix frontend build
```
- **Result:** `[VERIFIED]` Success in 1.74s (`tsc -b && vite build`, exit code 0).
- **Bundle Output:**
  - `dist/index.html`: 1.30 kB (gzip: 0.60 kB)
  - `dist/assets/index-u9gubRlM.css`: 52.26 kB (gzip: 9.41 kB)
  - Static vendor chunks: `vendor-supabase` (58.97 kB gzip), `vendor-markdown` (50.86 kB gzip), `vendor-react` (45.80 kB gzip).
  - Total compressed transfer size: **< 220 kB gzipped**.

### 3.2 Firebase SPA Fallback Verification [SIMULATED - NOT DEPLOYED]
- Validated `frontend/firebase.json` syntax and simulated fallback request via local HTTP proxy:
  - Deep link tested: `http://localhost:8083/threads/non-existent-thread`
  - Result: HTTP 200 OK, payload returned `dist/index.html` containing `<div id="root"></div>`.
  - Client-side React Router loads and handles subpaths cleanly.
  - Note: This test is **simulated locally**; live deployment to Firebase Hosting will occur in Phase 7.

---

## 4. Test Suite Execution & Code Quality Audit Results

### 4.1 Backend Pytest Execution
```bash
cd backend && uv run pytest
```
- **Result:** `[VERIFIED]` **48 passed in 9.01s** (exit code 0).
- **Test Details:** 48 unit tests covering agent tools, schemas, retrieval algorithms, embedder, SQLite thread persistence, and SSE streaming passed without failures.

### 4.2 Backend Code Quality & Linter Audit (Visible Finding)
```bash
cd backend && uv run ruff check
```
- **Result:** `[VISIBLE FINDING]` Found 19 errors (13 line lengths > 100 characters in tests/evals/orchestrator, and 6 import sort orders).
- **Status:** Unmodified. Deferred to future code quality cleanups per Rule 7 and Rule 9.

### 4.3 Frontend Linter Audit (Visible Finding)
```bash
pnpm --prefix frontend lint
```
- **Result:** `[VISIBLE FINDING]` Failed with `sh: eslint: command not found`.
- **Reason:** `frontend/package.json` specifies `"lint": "eslint ."`, but `eslint` is not listed in `devDependencies`. TypeScript typechecking (`tsc -b`) and Vite production bundling succeed without error.

---

## 5. Security & Option B RLS Implementation Prerequisites

Full specification produced in: [OPTION_B_REVISED_RLS_DESIGN.md](file:///Users/abhisuryawanshi/DCopilot/deployment/architecture/OPTION_B_REVISED_RLS_DESIGN.md) (v2.2.0).

### Core Architectural Findings:
1. **Critical Review of Existing Flow:** Identified that `get_current_user` currently queries the protected `Profile` table on the raw session before the route handler runs. In Option B, the dependency chain is restructured into 3 discrete stages:
   - Stage 1: `get_jwt_user` validates Supabase JWT via HTTP, establishing the verified user UUID prior to any DB transaction.
   - Stage 2: `get_authenticated_db` checks out the session and registers an `after_begin` listener that automatically sets `SET LOCAL ROLE authenticated` and `SET LOCAL request.jwt.claim.sub = :user_id` on every transaction.
   - Stage 3: `get_current_user` performs the profile lookup/creation *under* the active authenticated RLS context.
2. **Transaction Hygiene Across Repository `db.commit()` Calls:** By binding to SQLAlchemy's `after_begin` event, transactions can commit and restart without nested transaction errors (`InvalidRequestError`) and without losing `SET LOCAL` context.
3. **Phase 5 Security Validation Plan:** Documented the 7 explicit checks required against an isolated non-production Supabase project before Option B can be considered verified.

---

## 6. FastAPI Dependency Sharing Verification & Route Migration Inventory

### 6.1 Empirical Verification of Dependency Callable Caching
FastAPI caches dependencies using the **dependency callable object itself** as the lookup key. An isolated test confirmed:
- Mismatched dependencies (`get_authenticated_db` in auth vs. `get_db` in route) create **two distinct database sessions**, causing the route to execute on an unauthenticated session and doubling pool consumption.
- Matching dependencies (`get_authenticated_db` in both auth and route) share the **exact same Session instance** (`is True`), ensuring profile verification and endpoint queries execute within the identical RLS context on a single connection.

### 6.2 Routes Requiring Migration to `get_authenticated_db` (Phase 5)
1. `backend/app/auth/dependencies.py` (`get_current_user`)
2. `GET /api/threads` (`list_threads`)
3. `POST /api/threads` (`new_thread`)
4. `GET /api/threads/{thread_id}` (`get_thread`)
5. `PATCH /api/threads/{thread_id}` (`update_thread`)
6. `DELETE /api/threads/{thread_id}` (`remove_thread`)
7. `GET /api/threads/{thread_id}/messages` (`list_messages`)
8. `POST /api/threads/{thread_id}/messages` (`send_message`)
9. `POST /api/threads/{thread_id}/messages/stream` (`stream_message`)

---

## 7. SQLAlchemy Event Listener Proof of Concept Verification

An isolated test harness verified the `after_begin` session event mechanics:
- Listener attached via `event.listen(db, "after_begin", receive_after_begin)` executed before the first query.
- Listener re-executed automatically after `db.commit()` began a new transaction.
- Listener re-executed automatically after `db.rollback()` began a new transaction.
- Explicit listener removal via `event.remove(db, "after_begin", receive_after_begin)` cleanly decoupled the hook upon session close without leaking across session instances.
- **Separation Confirmed:** Event dispatch and dependency caching are locally verified; PostgreSQL `SET LOCAL ROLE` and `auth.uid()` engine filtering are deferred to Phase 5.

