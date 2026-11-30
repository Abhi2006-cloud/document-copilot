# Deployment Project Changelog

All changes made during the GCP deployment project are tracked in this file.

## [Pre-Deployment Cleanup] - Removed Obsolete Supabase Service Role Dependency
### Removed
- Removed `supabase_service_role_key` configuration requirement from `backend/app/config.py` and its validator.
- Removed dead client factory `get_supabase_service_client()` and `_async_service_client` from `backend/app/database/supabase.py`.
- Removed `SUPABASE_SERVICE_ROLE_KEY` placeholder from `backend/.env.example`.
- Minimized runtime Secret Manager requirements from 3 secrets to 2 (`DATABASE_URL`, `OPENAI_API_KEY`), freeing additional headroom in the GCP Secret Manager Always Free allowance (now 33% utilized).
### Added
- Added unit test `test_service_role_key_not_configured` to `backend/tests/test_config.py`.
- Executed full test and build verification: backend pytest 49/49 passed in 8.53s, frontend Vite build succeeded in 1.89s, ruff checks passed.
- Authored pre-provisioning security audit: `deployment/PRE_PROVISIONING_SECRET_AUDIT.md`.
- Updated deployment documentation: `deployment/PHASE4_GCP_FOUNDATION_PLAN.md` (v1.3.0), `deployment/PHASE4_SECURITY_CHECKLIST.md` (v1.3.0), `deployment/PHASE4_COST_ANALYSIS.md` (v1.3.0), and `deployment/PROJECT_STATE.md`.

## [Phase 4] - Final Billing Compatibility Correction (v1.2.0 - Documentation Only)
### Added
- Corrected Firebase billing model: documented that linking an active Cloud Billing account (mandatory for Cloud Run) automatically transitions the shared project to the **Blaze (Pay as you go) plan, NOT the Spark plan**.
- Documented that Firebase Hosting on Blaze retains no-cost usage allowances (10 GB storage, 360 MB/day transfer), but unlike Spark which hard-caps, Blaze bills overages ($0.026/GB/month storage, $0.15/GB data transfer). Added this overage risk to the project risk register. Cited official Firebase pricing plans documentation (https://firebase.google.com/docs/projects/billing/firebase-pricing-plans).
- Clarified Cloud Run independent billing dimensions: CPU (180,000 vCPU-seconds) and memory (360,000 GiB-seconds) are billed independently ($0.00002400/vCPU-s and $0.00000250/GiB-s). Removed claims of guaranteed zero cost when upgrading from 512 MiB to 1 GiB; documented that 1 GiB instances consume memory quota at double the rate of 512 MiB ($1.0\text{ GiB-sec/s}$ vs. $0.5\text{ GiB-sec/s}$), increasing overage liability if compute expands.
- Refined Artifact Registry storage caveats: removed claims that two images will definitely fit within 0.5 GiB; retained image sizes as estimates (`[ESTIMATED] ~170–190 MiB` per revision, ~360 MiB total for `keep-count=2`), noting that actual layer compression and deduplication in GCP Artifact Registry determine physical storage and must be empirically measured.
- Updated `deployment/PHASE4_GCP_FOUNDATION_PLAN.md` (v1.2.0), `deployment/PHASE4_COST_ANALYSIS.md` (v1.2.0), `deployment/PHASE4_SECURITY_CHECKLIST.md` (v1.2.0), `deployment/PROJECT_STATE.md`, `deployment/DECISIONS.md` (ADR-008), and `deployment/PHASE_STATUS.md`.

## [Phase 4] - Pricing Corrections & Architecture Review (v1.1.0)
### Added
- Corrected official Always Free pricing baselines against current documentation: Cloud Run (180,000 vCPU-seconds, 360,000 GiB-seconds, 2.0M requests/mo), Cloud Build (2,500 build-minutes/mo on `e2-standard-2` in default pool), Secret Manager (6 active versions, 10,000 access ops), Artifact Registry (0.5 GiB-month), Firebase Hosting (10 GB storage, 360 MB/day egress on Spark Plan). Cited official documentation URLs and access dates.
- Corrected cost safety claims: explicitly documented that Cloud Run `max-instances` is not a spending cap, budget alerts do not throttle or halt spending, free-tier quotas are aggregated across the billing account, and external LLM/embedding calls incur separate costs. Formally stated that ₹0 is an operational target, never a mathematical guarantee.
- Clarified environment variable classification: classified 3 runtime secrets (`DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `OPENAI_API_KEY`) in Secret Manager, with all other variables as ordinary Cloud Run configuration. Confirmed 100% backend env var coverage.
- Evaluated Cloud Run memory sizing: recommended 512 MiB initial deployment with a zero-cost upgrade path to 1 GiB (1024 MiB) if concurrency warrants.
- Evaluated Artifact Registry retention: recommended `keep-count=2` (~360 MiB total) to preserve immediate rollback to revision N-1 while staying well under the 512 MiB free tier limit.
- Formally clarified subsequent phase boundaries: Phase 5 (Isolated Supabase setup, database role, table grants, RLS), Phase 6 (Backend deployment), Phase 7 (Frontend deployment), Phase 8 (E2E security, tenant isolation, streaming & production readiness).
- Updated `deployment/PHASE4_GCP_FOUNDATION_PLAN.md` (v1.1.0), `deployment/PHASE4_COST_ANALYSIS.md` (v1.1.0), `deployment/PHASE4_SECURITY_CHECKLIST.md` (v1.1.0), and `deployment/PHASE_STATUS.md`.

## [Phase 4] - GCP Foundation Planning & Safety Audit (v1.0.0 - Zero Provisioning)
### Added
- Completed comprehensive GCP foundation architecture plan (`deployment/PHASE4_GCP_FOUNDATION_PLAN.md`) specifying required services (Cloud Run, Artifact Registry, Secret Manager, Firebase Hosting), `us-central1` region selection, deployment topology, and conservative resource boundaries.
- Formulated itemized cost model & billing safety analysis (`deployment/PHASE4_COST_ANALYSIS.md`) detailing Always Free tier limits across all services, potential incurred charge triggers, and explaining why Google Cloud budget alerts do not stop spending (relying on infrastructure hard caps `max-instances=2`, `min-instances=0`, `keep-count=1`). Reaffirmed verdict: EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK.
- Authored security checklist and least-privilege IAM matrix (`deployment/PHASE4_SECURITY_CHECKLIST.md`) defining the unprivileged runtime service account (`dcopilot-runner`), resource-level secret bindings, network boundaries (public ingress, IPv4 egress without expensive NAT/VPC connectors), and prohibited roles.
- Compiled pre-provisioning checklist and rollback procedures.
- Confirmed zero GCP or Supabase cloud resources provisioned, zero APIs enabled, and zero billing changes made.
- Updated `deployment/PHASE_STATUS.md` and `deployment/PROJECT_STATE.md`.

## [Phase 3] - Critical Flow Review & Security Validation Plan (v2.2.0)
### Added
- Completed critical review of FastAPI auth and DB dependency chains (`backend/app/auth/dependencies.py`, `backend/app/database/session.py`, `backend/app/database/chats.py`).
- Verified FastAPI dependency caching behavior: proved that mismatched dependency callables (`get_db` vs. `get_authenticated_db`) spawn distinct sessions, whereas matched callables inject the exact same session instance.
- Documented full migration inventory of all 8 authenticated routes in `backend/app/api/threads.py` plus `get_current_user` in `backend/app/auth/dependencies.py` requiring migration to `Depends(get_authenticated_db)`.
- Verified SQLAlchemy `after_begin` event listener proof of concept locally: proved execution before initial queries, automatic re-execution across `db.commit()` and `db.rollback()`, and explicit listener removal on session close.
- Documented 7-step Security Validation Plan for Phase 5 to verify role attributes, privileges, RLS policies, `auth.uid()` over Session Pooler, multi-tenant isolation, connection reuse safety, and rollback isolation against a live non-production Supabase instance.
- Applied required documentation corrections: marked Firebase SPA verification as simulated, kept frontend ESLint and backend Ruff findings visible, labeled Artifact Registry compressed image size as an estimate (~170–190 MiB), and preserved container startup vs. database startup distinction.
- Updated `deployment/architecture/OPTION_B_REVISED_RLS_DESIGN.md` (v2.2.0), `deployment/evidence/phase3_readiness_audit.md`, and `deployment/PROJECT_STATE.md`.

## [Phase 3] - Controlled Remediation Pass & Design-First RLS Specification
### Added
- Implemented approved local remediation changes:
  1. Created `backend/.env.example` documenting all configuration keys with safe dummy values.
  2. Remediated `backend/Dockerfile` with multi-stage build, non-root user `appuser` (UID 10001), removal of `uv` from runner, and decoupled migration execution from server startup CMD.
  3. Created `frontend/firebase.json` with SPA fallback rewrites to `/index.html` and static asset caching headers.
- Re-built backend Docker image (`document-copilot-backend:phase3-remediation`): size reduced to 619 MB (uncompressed), ~170–190 MiB (compressed).
- Verified container startup under real entrypoint, non-root execution (`uid=10001(appuser)`), and probed `/health` (HTTP 200 OK `{"status": "ok"}`). Documented that full database connectivity cannot be claimed without a reachable test database.
- Verified frontend SPA fallback configuration using deep-link simulation resolving to `dist/index.html`.
- Re-ran test suites: Backend pytest 48/48 passed in 9.01s; frontend Vite production build passed in 1.74s.
- Authored design-first Option B RLS technical specification (`OPTION_B_REVISED_RLS_DESIGN.md`) detailing explicit transaction scoping (`SET LOCAL ROLE authenticated`), automatic rollback isolation without disruptive `RESET ALL` hooks, table grant requirements, and Phase 5 live validation items.
- Updated `deployment/evidence/phase3_readiness_audit.md`, `deployment/PHASE_STATUS.md`, and `deployment/PROJECT_STATE.md`.

## [Phase 3] - Local Deployment Readiness Audit & Packaging Verification
### Added
- Corrected Phase 2 documentation per user instructions: removed guaranteed/100% ₹0 claims, marked latency figures as estimates, recorded Option B RLS implementation as proposed, and recorded that dedicated role, grants, role switching, and transaction isolation require validation.
- Recorded formal user approval of Phase 2 decisions: Corrected Architecture B, Cloud Run in `us-central1`, Supabase in `us-east-1`, Session Pooler on Port 5432, Option B RLS with application-level checks retained, budget target ₹0, cost verdict EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK.
- Verified backend container build: Built `document-copilot-backend:local-test` (689 MB uncompressed, ~190–220 MiB compressed for Artifact Registry). Tested container startup and probed `/health`, confirming HTTP 200 OK `{"status": "ok"}`.
- Verified frontend static build: Executed `pnpm build` (`tsc -b && vite build`) in 2.79s, producing optimized static chunks under 220 kB gzipped. Verified frontend container build (95 MB, 10.9s).
- Ran backend unit test suite: 48/48 unit tests passing via `uv run pytest` in 9.23s using in-memory SQLite and mocks.
- Completed full environment variable audit for backend (`backend/app/config.py`) and frontend (`frontend/src/lib/env.ts`), categorizing build-time vs. runtime secrets with zero exposed values.
- Verified SSE streaming headers (`text/event-stream`, `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`) for Cloud Run native streaming compatibility.
- Audited Alembic migrations (`001_initial_schema.py`, `002_rls_policies.py`) for Supabase Session Pooler (Port 5432) compatibility.
- Identified Option B RLS implementation prerequisites: existing schema lacks table grants to `authenticated` role; designed Phase 5 migration and connection pool reset hygiene.
- Documented packaging and configuration gaps (coupling `alembic upgrade head` to container startup, container running as root, missing `backend/.env.example`, missing `firebase.json` for SPA rewrites, missing `eslint` package).
- Generated complete readiness evidence artifact: `deployment/evidence/phase3_readiness_audit.md`.
- Updated `deployment/PHASE_STATUS.md`, `deployment/PROJECT_STATE.md`, `deployment/RISKS_AND_BLOCKERS.md`, `deployment/DECISIONS.md`, and `deployment/architecture/PHASE2_ARCHITECTURE_EVALUATION.md`.

## [Phase 2] - Final Decision Review (Security, Connectivity, Regional Trade-Offs & Reliability)
### Added
- Completed comprehensive database security audit covering 100% of backend database access paths (auth, chat persistence, agent tool execution, retrieval queries, ingestion CLI). Confirmed application-level ownership checks cover all user data paths.
- Formally designed a transaction-scoped RLS implementation pattern using `SET LOCAL role = 'authenticated'` and `SET LOCAL request.jwt.claims` in SQLAlchemy with pool reset listeners (`RESET ALL; DISCARD TEMP;`) and 5 automated isolation verification tests.
- Mandated policy requiring the Supabase pooler URI to be copied directly from the Supabase Dashboard, prohibiting hardcoded or constructed hostnames. Confirmed Session Mode (Port 5432) compatibility with SQLAlchemy and Alembic. Sized pool conservatively (`pool_size=2, max_overflow=3`, `max-instances=2` = max 10 connections).
- Produced rigorous regional comparison between US and India deployments for an Indian recruiter: separated verified pricing facts (GCP 1 GB free egress in North America vs. $0.12/GB in Asia) from estimated latencies, presenting the decision trade-off between strict ₹0 and ~150ms faster initial handshake.
- Updated budget and operational verdict to **EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK**. Documented that GCP budget alerts do not stop spending; detailed Supabase 7-day inactivity pause and disaster recovery via local corpus re-ingestion and `pg_dump`.
- Reaffirmed Final Architecture B (Cloud Run Backend + Firebase Hosting Frontend + Isolated Supabase Free Pooler).
- Authored final approval checklist and updated ADR-007 through ADR-010 in `deployment/DECISIONS.md`.
- Updated `deployment/architecture/PHASE2_ARCHITECTURE_EVALUATION.md` (v1.2.0), `deployment/evidence/phase2_targeted_validation.md` (v1.2.0), `deployment/PROJECT_STATE.md`, `deployment/RISKS_AND_BLOCKERS.md`, and `deployment/PHASE_STATUS.md`.

## [Phase 2] - Targeted Validation & Architecture Corrections
### Added
- Audited `get_current_user`, JWT validation, SQLAlchemy session lifecycle, and RLS policies. Confirmed RLS is bypassed by `postgres` superuser connection.
- Discovered that Supabase Free direct database connections are IPv6-only; confirmed Cloud Run must connect via Supabase Connection Pooler over IPv4.
- Evaluated region trade-offs between `us-central1` and `asia-south1`.
- Reassessed frontend hosting: Decoupled frontend from Cloud Run to **Firebase Hosting (Spark Plan)**.

## [Phase 2] - Architecture, Free-Tier Research & Cost Modeling
### Added
- Completed free-tier pricing research and regional evaluation for GCP Cloud Run, Artifact Registry, Secret Manager, Cloud Build, and Cloud SQL.
- Evaluated 3 candidate architectures: Option A (GCP-First), Option B (Hybrid Cloud Run + Isolated Supabase Free), and Option C (Multi-Cloud Alternative).
- Recommended Architecture B with ₹0/month out-of-pocket cost model and billing risk analysis.

## [Phase 1] - Existing Deployment & Architecture Audit
### Added
- Completed systematic read-only inspection of backend, frontend, database, auth, storage, environment variables, secrets handling, and existing Railway deployment.
- Executed backend pytest suite: 48 passing unit tests (0 failures, 0 integration tests requiring credentials).
- Executed frontend TypeScript check: 0 errors (`tsc --noEmit`). Verified frontend test policy.
- Generated comprehensive audit evidence artifact: `deployment/evidence/phase01_repo_audit.md`.

## [Phase 0] - Bootstrap & Protective Setup
### Added
- Created `GEMINI.md` defining persistent operational constraints, zero-cost rules, and branch isolation.
- Created `deployment/` tracking structure (`PROJECT_STATE.md`, `PHASE_STATUS.md`, `CHANGELOG.md`, `DECISIONS.md`, `RISKS_AND_BLOCKERS.md`).
- Branch `feature/gcp-deployment` created from verified production branch `product-ui` at commit `bdeb3e3`.
