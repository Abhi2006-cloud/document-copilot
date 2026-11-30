# Project State: Document Copilot GCP Deployment

## Core Metadata
- **Repository URL:** https://github.com/Abhi2006-cloud/document-copilot
- **Deployment Branch:** `feature/gcp-deployment`
- **Source/Production Branch:** `product-ui` (verified from origin remote HEAD and commit history)
- **Current Phase:** Phase 5 (Local RLS Implementation, Strict Database Identity Validation & Three-Stage Authentication Completed; Awaiting Operator Review & Non-Production Supabase Provisioning)
- **Objective:** Recruiter-facing demo environment applying production-engineering practices.

## Fixed Constraints & Approved Decisions
- **Budget:** ₹0 out-of-pocket/month (Strictly free tier / free credits; zero unexpected spend). Cost Verdict: **EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK**.
- **Approved Target Region:**
  - Cloud Run Backend: `us-central1` (GCP Tier 1 Always Free + 1 GB free NA egress).
  - Supabase Database: `us-east-1` (AWS Virginia, subject to Supabase Free regional availability).
  - Estimated Latencies: Client-to-Backend ~160–200 ms, Backend-to-DB ~25–40 ms, Backend-to-OpenAI ~10–25 ms.
- **Approved Data Isolation:** Option B — Proper PostgreSQL RLS with dedicated non-superuser application database role (`dcopilot_app`), transaction-scoped JWT context, connection pool reset hygiene, and retained application-level ownership checks (`where(ChatThread.user_id == user_id)`). Status: `[LOCAL CODE IMPLEMENTED]` — requires empirical validation on live PostgreSQL.
- **Billable Resources Policy:** Never create billable resources without explicit user approval.
- **Data & Credential Isolation:** Zero access or leakage of production credentials, databases, or storage.

## Target Architecture (Final Architecture B: Cloud Run Backend + Firebase Hosting Frontend on Blaze Plan with No-Cost Allowances + Isolated Supabase Free Tier)
- **Backend Service:** Google Cloud Run (FastAPI, 1 vCPU, 512 MiB RAM initial sizing, `min-instances=0`, `max-instances=2`, `concurrency=80`, timeout 300s; independent CPU and memory billing dimensions; mandatory `APP_ENV=production`). `[PROPOSED]`
- **Frontend Service:** Firebase Hosting (Blaze plan with no-cost usage allowances, NOT Spark, global edge CDN with Mumbai/Delhi POPs, 0ms cold start, 10 GB free storage, 360 MB/day transfer). `[PROPOSED]`
- **Database & Auth:** Isolated, dedicated non-production Supabase Free project (500 MB Postgres 15+, pre-installed `pgvector`, 50k MAUs). `[PROPOSED]`
- **Database Connectivity:** Supabase Connection Pooler on **Port 5432 (Session Mode)** over IPv4 with dedicated username `dcopilot_app.<PROJECT_REF>` (Cloud Run runtime) or `postgres.<PROJECT_REF>` (migrations/corpus ingestion). Sourced directly from Supabase Dashboard. Conservative pool sizing: `pool_size=2, max_overflow=3`. `[PROPOSED]`
- **Data Isolation:** Option B (Proper PostgreSQL RLS + Application-level checks). `[LOCAL CODE IMPLEMENTED; PENDING LIVE PG TEST]`
- **Container Registry:** GCP Artifact Registry (`us-central1`, 0.5 GiB free tier, cleanup policy `keep-count=2`, `[ESTIMATED]` ~360 MiB total, subject to empirical measurement). `[PROPOSED]`
- **Secrets Management:** GCP Secret Manager (2 active secret versions: `DATABASE_URL`, `OPENAI_API_KEY`) within 6-version free tier (`SUPABASE_SERVICE_ROLE_KEY` removed as obsolete dead code). `[PROPOSED]`
- **Build System:** Cloud Build (120 free build-minutes/day) or local `docker push`. `[PROPOSED]`

## System & Local Readiness Status (Phase 5 Remediation Verified)
- **Backend Test Suite:** 75/75 unit tests passing via `uv run pytest` (9.24s). Includes regression suites for 3-stage JWT auth, RLS listener lifecycle, dependency caching, parameterization, strict production least-privilege role validation (`dcopilot_app.<PROJECT_REF>` with `^[a-z]{20}$` regex and URL cross-check), and SSE client disconnect cancellation. `[VERIFIED]`
- **Frontend Static Build:** Vite production build successful via `npm run build` (2.00s, 1,964 modules transformed, 0 TypeScript errors). `[VERIFIED]`
- **Frontend SPA Fallback:** `frontend/firebase.json` verified with simulated deep link rewrite to `/index.html` (Simulated locally, not deployed). `[VERIFIED SIMULATED]`
- **Backend Container Build:** Verified multi-stage Dockerfile (`document-copilot-backend:phase3-remediation`) built in 26.8s (619 MB uncompressed, `[ESTIMATED]` ~170–190 MiB compressed on Artifact Registry). `[VERIFIED]`
- **Non-Root Execution:** Verified process running as `uid=10001(appuser) gid=10001(appgroup)`. `[VERIFIED]`
- **Liveness Probe / Healthcheck:** Verified via `curl http://localhost:8082/health` returning `200 OK {"status": "ok"}` under real entrypoint. `[VERIFIED]`
- **Production Startup Limitation:** Container startup and process supervision verified in isolation; full database-backed application startup cannot be claimed without a reachable test database in Phase 5. `[LIMITATION]`
- **Alembic Migration State:**
  - `001_initial_schema.py`: Tables, indexes, pgvector.
  - `002_rls_policies.py`: Initial RLS policies.
  - `003_grant_authenticated_permissions.py`: Explicit table grants, missing policies, write revokes on corpus, defensive `alembic_version` protection. `[AUTHORED]`
- **Operator Setup State:** `deployment/supabase_operator_setup.sql` authored for administrator provisioning of `dcopilot_app` with strong random password. `[AUTHORED]`
- **Auth & RLS Implementation:**
  - 3-stage dependency chain implemented in `backend/app/auth/dependencies.py` (`get_jwt_user` &rarr; `get_authenticated_db` &rarr; `get_current_user`).
  - Protected routes in `backend/app/api/threads.py` strictly declare `Depends(get_authenticated_db)`.
- **Existing Deployment:** Railway (`feisty-vitality-production-0f8b.up.railway.app`) deployed from branch `product-ui`. `[VERIFIED]`
- **Current GCP State:** Zero resources provisioned. `[VERIFIED]`
