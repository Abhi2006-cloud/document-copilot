# Risks & Blockers

## Active Blockers

| ID | Category | Description | Impact | Resolution Strategy |
|---|---|---|---|---|
| **BLOCKER-01** | Decision | Region selection (`us-central1` + `us-east-1`). | **Resolved** | Approved by user: `us-central1` for Cloud Run, `us-east-1` for Supabase (subject to availability). |
| **BLOCKER-02** | Decision | Data isolation mechanism (Option B RLS). | **Resolved** | Approved by user: Option B (proper PostgreSQL RLS with dedicated non-superuser role and retained app-level checks). |
| **BLOCKER-03** | Build Order | Frontend requires backend API URL (`VITE_API_BASE_URL`) at build time. | Cannot build production static assets until backend service URL is known. | Deploy backend Cloud Run service first in Phase 6, capture `.run.app` URL, configure build args, and deploy to Firebase Hosting in Phase 7. |
| **BLOCKER-04** | Credentials | Isolated non-production credentials required from user. | Cannot configure Secret Manager or test DB migrations without demo project credentials. | Scheduled for Phase 4 (GCP project ID) and Phase 5 (Supabase demo URL/keys). |

## Identified Risks & Tracking

| ID | Category | Description | Severity | Mitigation Strategy | Status |
|---|---|---|---|---|---|
| RISK-01 | Cost | Accidental creation of paid GCP resources or overage exceeding ₹0 budget | High | Strict manual approval gates; scale-to-zero (`min-instances=0`); `max-instances=2`; ₹1 budget alert in Phase 4. Note: Budget alerts do not stop billing. | Open |
| RISK-02 | Secrets / Data | Accidental leakage of production credentials or data into deployment branch | High | Isolation rule in `GEMINI.md`; separate non-production credentials; `.gitignore` audits. | Open |
| RISK-03 | Compatibility | Database / vector extension requirements (e.g. pgvector) under free tier constraints | High | Formally resolved via ADR-003 (Supabase Free provides native pgvector & 1536-dim HNSW cosine indexing). | Resolved |
| RISK-04 | Branch Drift | Divergence between `product-ui` and `feature/gcp-deployment` during project | Low | Systematic tracking and rebasing/merging protocol. | Open |
| RISK-05 | Auth Isolation | Backend JWT verification requires active Supabase Auth instance (`supabase.auth.get_user`) | High | Never reuse production Supabase keys/project in GCP demo; configure dedicated demo Supabase instance in Phase 4/5. | Open |
| RISK-06 | Cost / Artifact Registry | Accumulating multiple container revisions exceeds 0.5 GiB free tier ($0.10/GiB-mo). | Medium | Decoupled frontend to Firebase Hosting; Artifact Registry only holds backend image; cleanup policy retains only latest 1 tagged version. | Mitigated |
| RISK-07 | Availability | Supabase Free tier project pauses after 7 days of inactivity. | Medium | Manual dashboard unpause takes 2–5 min. Pre-demo verification required. Standard Cloud Run `/health` pings do NOT prevent database pausing unless `/health` executes a database query. | Open |
| RISK-08 | Network / IPv6 | Supabase Free direct connection (`db.[ref].supabase.co:5432`) is IPv6-only. Standard Cloud Run egress cannot route to IPv6-only endpoints. | High | **Resolved via ADR-007**: Cloud Run connects via Supabase Connection Pooler (`Port 5432, Session Mode`) over IPv4. Hostname copied from Supabase Dashboard. | Resolved |
| RISK-09 | Billing Quota Aggregation | GCP Always Free quotas are pooled across all projects on the user's Billing Account. Existing projects can deplete free limits. | Medium | User must verify during Phase 4 that the billing account is not already consuming Secret Manager versions (>6) or Artifact Registry storage (>0.5 GiB). | Open |
| RISK-10 | Network Egress | Deploying Cloud Run in `asia-south1` incurs internet egress charges from byte 1 ($0.12/GB+); 1 GB free egress applies only to North America. | Medium | **Resolved via user approval**: Selected `us-central1` + `us-east-1` for expected ₹0 out-of-pocket spend. | Resolved |
| RISK-11 | Backup & Disaster Recovery | Supabase Free does not include automated daily backups or PITR. Database drop/corruption cannot be restored via snapshot. | Low | Local corpus markdown files in `data/corpus/` can be re-ingested at any time via `backend/ingest/ingest_corpus.py` in under 2 minutes. Manual `pg_dump` backups recommended before milestones. | Mitigated |
| RISK-12 | RLS Bypass & Isolation | SQLAlchemy connects as privileged `postgres` user, bypassing RLS. | Medium | **Selected Option B**: Proper PostgreSQL RLS with dedicated non-superuser role, transaction-scoped JWT context, and connection reset hygiene. Status: Proposed, requires validation in Phase 5. | In Progress |
| RISK-13 | Connection Pool Exhaustion | Supabase Free shared pooler allocates ~15–20 slots. Multiple Cloud Run instances could starve pool. | Medium | Clamped backend engine: `pool_size=2, max_overflow=3`, `max-instances=2` (maximum 10 connections total). | Mitigated |
| RISK-14 | Container Startup Migration Race | Coupling `alembic upgrade head` with web server startup can fail Cloud Run startup probe if DB is cold or cause race condition on scale-up. | Medium | Separate migration execution into a pre-deployment step or Cloud Run Job rather than container entrypoint CMD. | Open |
| RISK-15 | Missing Grants for Option B Role | Existing migrations do not grant table privileges to `authenticated` or custom app roles. `SET LOCAL role` will fail with permission denied without explicit grants. | Medium | Create a dedicated migration in Phase 5 granting table permissions before enabling role switching. | Open |
| RISK-16 | Missing Firebase SPA Config | Missing `firebase.json` causes deep link 404s on browser refresh in Firebase Hosting. | Low | Propose and create `firebase.json` with SPA rewrite rules in Phase 7. | Open |
