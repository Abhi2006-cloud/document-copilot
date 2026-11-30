# Architectural & Operational Decisions (ADRs)

This document tracks all key decisions made across phases, their context, alternatives considered, and rationale.

## ADR-001: Source Branch Selection for Deployment Project
- **Date:** 2026-11-18
- **Status:** Accepted
- **Context:** Need to select the base branch for `feature/gcp-deployment` without assuming `main` is production.
- **Evidence:** `git remote show origin` reported `HEAD branch: product-ui`. The commit log on `product-ui` contains the latest production features, dynamic auth redirects, and live deployment documentation (`bdeb3e3`).
- **Decision:** Use `product-ui` as the official source branch for `feature/gcp-deployment`.
- **Consequences:** All deployment experiments and configurations will branch off `product-ui` and never touch it directly.

## ADR-002: Zero Out-of-Pocket Budget Constraint
- **Date:** 2026-11-18
- **Status:** Accepted
- **Context:** The deployment project must incur ₹0/month out-of-pocket expenses.
- **Decision:** Architect exclusively within GCP free-tier limits / free credits. Prohibit automated provisioning of paid services. Require explicit user approval before any resource creation.
- **Consequences:** Services must be designed for scale-to-zero or lightweight free allowances (e.g. Cloud Run, Artifact Registry free tiers).

## ADR-003: Selection of Corrected Architecture B (Cloud Run Backend + Firebase Hosting Frontend + Isolated Supabase Free)
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Need to select the deployment architecture adhering to ₹0/month budget target while maintaining code fidelity, vector search, and Supabase Auth.
- **Decision:** Adopt corrected Architecture B: Cloud Run for backend FastAPI service, Firebase Hosting for static React SPA delivery, and an isolated, dedicated Supabase Free Tier project for PostgreSQL, pgvector, and Supabase Auth. Cost verdict: Expected ₹0 with billing and availability risk.
- **Consequences:** Eliminates frontend cold starts, frees Artifact Registry storage for backend alone, and avoids Cloud Run compute consumption on static assets.

## ADR-004: Region Selection & Egress Trade-Off
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Balance free-tier eligibility, lowest unit costs, and inter-service latency for recruiters in India.
- **Findings:**
  - `us-central1` + `us-east-1` delivers expected ₹0 out-of-pocket due to GCP's North American 1 GB free egress policy (`[ESTIMATED]` 25–40ms DB latency).
  - `asia-south1` + `ap-south-1` provides lower handshake latency for Indian users (`[ESTIMATED]` 5–15ms DB latency) but GCP bills internet egress from byte 1 (~₹10/month).
- **Decision:** Selected `us-central1` for Cloud Run backend and `us-east-1` for Supabase Free Tier project (subject to Supabase regional availability). Latency figures are estimates.

## ADR-005: Cloud Run Sizing & Cold-Start Strategy (`min-instances=0`)
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Ensure backend compute remains strictly within free tier while delivering an acceptable recruiter demo experience.
- **Decision:** Configure Cloud Run with `min-instances=0`, `max-instances=2`, `concurrency=80`, and 300s request timeout.
- **Rationale:** Setting `min-instances=1` incurs continuous CPU charges (~$5–$8/mo), violating the ₹0 budget. Frontend has 0ms cold start via Firebase Hosting CDN; backend cold start of 2.5–5.0s (estimated) can be pre-warmed before interviews.

## ADR-006: Artifact Registry Cleanup Policy
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Artifact Registry free tier limit is 0.5 GiB-month. Pushing multiple versions of container images will exceed this limit and incur charges.
- **Decision:** Implement an automated cleanup policy on the Artifact Registry repository that retains only the 1 latest tagged backend image revision.

## ADR-007: Supabase Connectivity via Connection Pooler (Port 5432, Session Mode)
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Supabase Free Tier direct connection hostname (`db.[project-ref].supabase.co`) is IPv6-only. Standard Cloud Run outbound egress cannot route to IPv6-only endpoints.
- **Decision:** Connect Cloud Run to Supabase via the Supavisor Connection Pooler endpoint on **Port 5432 (Session Mode)** over IPv4 with `sslmode=require` and username `postgres.[project-ref]`.
- **Rationale:** Session Mode (Port 5432) preserves full support for prepared statements, Alembic schema migrations, and SQLAlchemy connection pooling, whereas Transaction Mode (Port 6543) breaks migrations.

## ADR-008: Frontend Hosting on Firebase Hosting (Blaze Plan with No-Cost Allowances)
- **Date:** 2026-11-18
- **Status:** Accepted (Updated in Phase 4 for Billing Compatibility)
- **Context:** Original Phase 2 plan packaged the frontend as an Nginx Alpine container on Cloud Run.
- **Decision:** Replace Cloud Run frontend container with Firebase Hosting within the same GCP project. Because Cloud Run requires linking an active Cloud Billing account, the project operates on the **Blaze (Pay as you go) plan, NOT the Spark plan**.
- **Rationale:** Firebase Hosting delivers compiled React SPA assets globally via CDN with 0ms cold start, zero container storage in Artifact Registry, and zero Cloud Run CPU consumption. On Blaze, Firebase Hosting provides generous no-cost usage allowances (10 GB storage, 360 MB/day free transfer). Overage exposure ($0.026/GB/mo storage, $0.15/GB transfer) is monitored via budget alerts and traffic telemetry.

## ADR-009: Data Isolation Mechanism (Option B: Engine-Enforced RLS Defense-in-Depth)
- **Date:** 2026-11-18
- **Status:** Proposed - Selected by User for Implementation (Requires Validation)
- **Context:** Code inspection verified that backend SQLAlchemy connects with the privileged `postgres` superuser, bypassing PostgreSQL RLS policies in `002_rls_policies.py`. Application-level checks cover 100% of user data paths.
- **Decision:** Adopt Option B: proper PostgreSQL RLS with a dedicated non-superuser application database role, transaction-scoped JWT context, connection pool hygiene, and existing application-level ownership checks retained as primary defense.
- **Validation Requirements:** RLS implementation is currently [PROPOSED] and not yet verified in this codebase. The dedicated database role, table grants, role switching (`SET LOCAL role`), JWT claim injection (`SET LOCAL request.jwt.claims`), and transaction isolation under connection pooling still require explicit validation and testing before production rollout.

## ADR-010: Shared Pooler Hostname Sourcing Policy
- **Date:** 2026-11-18
- **Status:** Accepted (Approved by User)
- **Context:** Supabase pooler hostnames vary across project creation dates, multi-tenant cluster assignments, and AWS regions.
- **Decision:** Prohibit hardcoding or programmatically constructing pooler hostnames. Require the operator to copy the exact pooler connection URI directly from the Supabase Dashboard (`Project Settings -> Database -> Connection string -> Pooler -> Session Mode, Port 5432`).
