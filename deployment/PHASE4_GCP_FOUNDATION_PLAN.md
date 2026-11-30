# Phase 4: GCP Foundation Plan & Infrastructure Specification (NO PROVISIONING)

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.3.0 (Removed Obsolete Service-Role Key; Minimized Runtime Secrets to 2)
- **Status:** Planning Complete (Strictly Read-Only / Zero Cloud Resources Provisioned)
- **Target Architecture:** Corrected Architecture B (Cloud Run Backend + Firebase Hosting Frontend on Blaze Plan with No-Cost Allowances + Isolated Supabase Free Tier)
- **Target Region:** `us-central1` (Iowa, USA)

---

## 1. Required GCP Services & Verified Pricing Baselines

To deploy Document Copilot in full accordance with the approved Architecture B and ₹0 out-of-pocket target, exactly four GCP services (plus optional Cloud Build) are required. All pricing baselines have been verified against official Google Cloud documentation as of **November 2026**:

| Service Name | API Identifier | Purpose in Document Copilot | Verified Always Free Allowance | Incurred Charge Trigger & Overage Rate | Official Documentation Link |
|---|---|---|---|---|---|
| **Cloud Run** | `run.googleapis.com` | Hosts backend FastAPI service container; scales to zero when idle. | **180,000 vCPU-seconds**, **360,000 GiB-seconds**, 2.0M requests/mo, 1.0 GB/mo free NA egress. | Usage beyond free quotas ($0.00002400/vCPU-s, $0.00000250/GiB-s, $0.40/million requests). | [Cloud Run Pricing](https://cloud.google.com/run/pricing) |
| **Artifact Registry** | `artifactregistry.googleapis.com` | Stores backend container image revisions in `us-central1`. | **0.5 GiB-month (512 MiB)** free storage aggregated across billing account. | Storage exceeding 0.5 GiB is billed at $0.10/GiB-month. | [Artifact Registry Pricing](https://cloud.google.com/artifact-registry/pricing) |
| **Secret Manager** | `secretmanager.googleapis.com` | Securely stores 2 runtime secrets (`DATABASE_URL`, `OPENAI_API_KEY`). | **6 active secret versions**, **10,000 access operations/mo** free across billing account. | Exceeding 6 versions is billed at $0.06/version-month; operations at $0.03/10,000. | [Secret Manager Pricing](https://cloud.google.com/secret-manager/pricing) |
| **Firebase Hosting** | `firebasehosting.googleapis.com` | Serves compiled React SPA static bundle globally via edge CDN. | **10 GB storage**, **360 MB/day transfer** (~10.8 GB/mo) no-cost allowance on **Blaze plan** (not Spark). | On Blaze, usage exceeding no-cost allowances is charged at $0.026/GB/mo storage and $0.15/GB transfer (no hard cap). | [Firebase Pricing Plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) |
| **Cloud Build** *(Optional)* | `cloudbuild.googleapis.com` | Builds and pushes backend container in GCP if local `docker push` is not used. | **2,500 build-minutes/mo** free across billing account on **`e2-standard-2`** (default pool). | Build-minutes exceeding 2,500/mo billed at ~$0.003–$0.006/min. | [Cloud Build Pricing](https://cloud.google.com/build/pricing) |

> [!IMPORTANT]
> **Firebase Billing Architecture Correction (Blaze Plan with No-Cost Allowances):**
> A Firebase project is identical to a Google Cloud project with Firebase services enabled. Because Cloud Run requires an active Cloud Billing account, attaching billing to the shared GCP project **automatically transitions Firebase to the Blaze (Pay as you go) plan, NOT the no-cost Spark plan**.
> On the Blaze plan, Firebase Hosting continues to provide its standard no-cost usage allowances (**10 GB storage, 360 MB/day data transfer**). However, unlike Spark (which hard-caps transfer and refuses traffic when limits are reached), **Blaze automatically bills overages** at $0.026/GB-month for storage and $0.15/GB for transfer. This introduces real billing exposure if unexpected traffic spikes occur.
> Official Reference: [Firebase Pricing Plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans).

---

## 2. Environment Variable Inventory & Secret Classification

A strict audit of `backend/app/config.py` confirms that every backend environment variable is accounted for. Following the pre-deployment security audit and cleanup, the obsolete `SUPABASE_SERVICE_ROLE_KEY` was removed (it was 100% dead code; JWT validation uses `SUPABASE_ANON_KEY` and all data queries run via PostgreSQL). Exactly **two Secret Manager secrets** are required to secure the deployment.

### 2.1 Runtime Secrets (Stored in GCP Secret Manager)
Only variables containing sensitive credentials or authentication tokens are stored in Secret Manager:

| Secret Name | Purpose | Target Service | Role / Credential Boundary |
|---|---|---|---|
| `DATABASE_URL` | PostgreSQL connection URI for Supabase Session Pooler (Port 5432 or 6543) containing database password. | Cloud Run Container | **Dedicated Non-Superuser Role:** `postgresql://dcopilot_app.<PROJECT_REF>:[PASSWORD]@[POOLER_HOST]:5432/postgres?sslmode=require`. Strictly segregated from administrative `postgres.<PROJECT_REF>` used only by migrations and operators. |
| `OPENAI_API_KEY` | API key for LLM provider (OpenRouter or OpenAI) with billing attachment. | Cloud Run Container | Provider API Key |

*Verdict:* Exactly 2 active secrets are required, utilizing only **33%** of the 6-version Always Free allowance. Zero unnecessary administrative credentials (`postgres` or `supabase_admin`) are injected into the runtime container.

### 2.2 Ordinary Runtime Configuration (Injected as Cloud Run Plain Environment Variables)
Variables containing public URLs, operational tuning parameters, model names, and safety bounds are injected directly as standard Cloud Run environment variables:

| Variable Name | Value / Source | Nature | Description |
|---|---|---|---|
| `APP_ENV` | `production` | **Mandatory Environment Flag** | Enforces fail-fast startup check requiring dedicated `dcopilot_app.<PROJECT_REF>` database identity. |
| `ENFORCE_LEAST_PRIVILEGE` | `true` | Security Policy Flag | Explicit flag enforcing non-superuser role validation (redundant safety with `APP_ENV=production`). |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | Public / Non-Secret | Supabase project API gateway |
| `SUPABASE_ANON_KEY` | Browser-safe public client anon key | Public / Non-Secret | Public Anon key used for JWT verification |
| `OPENAI_BASE_URL` | `https://openrouter.ai/api/v1` | Public API Gateway | LLM provider endpoint gateway |
| `OPENAI_CHAT_MODEL` | `openrouter/free` (or target model) | Model Identifier | Chat model identifier |
| `OPENAI_EMBEDDING_MODEL` | `openai/text-embedding-3-small` | Model Identifier | Embedding model identifier |
| `OPENAI_EMBEDDING_DIMENSIONS`| `1536` | Integer Dimension | Embedding vector dimensions |
| `ALLOWED_ORIGINS` | `https://<firebase-app>.web.app,https://<firebase-app>.firebaseapp.com` | CORS Whitelist | Browser origins allowed by CORS |
| `AGENT_MAX_TOOL_CALLS` | `5` | Operational Bound | Max tool calls per turn |
| `AGENT_MAX_ITERATIONS` | `6` | Operational Bound | Max agent reasoning iterations |
| `RETRIEVAL_MAX_CHUNKS` | `8` | Retrieval Bound | Max document chunks retrieved |
| `RETRIEVAL_MAX_NEIGHBORS` | `2` | Retrieval Bound | Neighboring context chunks |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Token Limit | Max tokens per assistant turn |
| `HTTP_TIMEOUT_SECONDS` | `60.0` | Timeout | HTTP request timeout |
| `MAX_RETRIES` | `2` | Retry Bound | Transient error retry count |
| `PORT` | `8080` | System-Injected by Cloud Run | Ingress listening port |

> [!IMPORTANT]
> **Credential Segregation Between Runtime and Administration:**
> - **Cloud Run Runtime:** Connects exclusively via `DATABASE_URL` using the dedicated non-superuser role `dcopilot_app.<PROJECT_REF>`. It has NO superuser privileges, NO `BYPASSRLS`, and belongs to `authenticated` without table ownership.
> - **Migrations & Operator Operations:** Alembic schema migrations and administrative setup (`supabase_operator_setup.sql`) are executed out-of-band by the operator or CI pipeline using the administrative role `postgres.<PROJECT_REF>`. Administrative credentials must NEVER be stored in Cloud Run Secret Manager or exposed to the runtime container.

*Coverage Check:* 100% of required fields in `backend/app/config.py` (`supabase_url`, `supabase_anon_key`, `database_url`, `openai_api_key`, `openai_base_url`) are covered without omissions.

---

## 3. Conservative Resource Limits & Operational Sizing Analysis

### 3.1 Cloud Run Memory Evaluation: 512 MiB vs. 1 GiB (Independent Billing Dimensions)
- **Empirical Baseline:** In Phase 3 local container testing, Python 3.12, Uvicorn, FastAPI, PydanticAI, and SQLAlchemy consumed ~80–120 MiB of RAM at idle.
- **Request Workload:** Each chat turn processes retrieved SEC passages (~10–20 chunks = ~30 kB text) and returns lightweight JSON. Peak memory under a single-user turn is ~140–180 MiB.
- **Concurrency & Cold-Start Considerations:**
  - With `concurrency=80`, multiple simultaneous requests could raise memory usage to ~250–350 MiB.
  - At **512 MiB**, there is an ample ~160–260 MiB buffer before any risk of OOM (Out of Memory).
  - Cloud Run allocates 1 vCPU for instances configured with 512 MiB of RAM.
- **Independent Billing Dimensions & Free Tier Limits:**
  - Google Cloud Run bills CPU and memory along **completely independent billing dimensions**:
    - CPU: 180,000 vCPU-seconds free per month; overages at $0.00002400/vCPU-second.
    - Memory: 360,000 GiB-seconds free per month; overages at $0.00000250/GiB-second.
  - At 512 MiB (0.5 GiB), running 180,000 seconds of compute consumes $180,000 \times 0.5 = 90,000\text{ GiB-seconds}$ (25% of the memory allowance).
  - At 1 GiB (1024 MiB), running 180,000 seconds of compute consumes $180,000 \times 1.0 = 180,000\text{ GiB-seconds}$ (50% of the memory allowance).
- **Reasoned Recommendation & Cost Nuance:**
  - **Deploy with 512 MiB initially.** It provides tight resource governance, easily accommodates recruiter interview traffic, and minimizes memory burn rate.
  - **No Guarantee of Zero Cost on Upgrade:** Moving from 512 MiB to 1 GiB **is not guaranteed to have zero additional cost**. While 180,000 GiB-seconds is nominally under the 360,000 GiB-second allowance, memory is billed independently of CPU. If CPU run-time exceeds 180,000 seconds, or if idle/concurrency allocations keep instances active longer, 1 GiB instances burn through the memory quota at **double the rate** of 512 MiB instances, doubling memory overage liability if the free-tier ceiling is breached.
  - **Contingency:** If Phase 6 profiling indicates memory pressure (>350 MiB), upgrading to 1 GiB is viable, but requires continuous monitoring of GiB-second burn rates.

### 3.2 Artifact Registry Cleanup Policy: Rollback Safety vs. Free Tier Limit
- **The Rollback Dilemma with `keep-count=1`:**
  If the repository cleanup policy is configured with `keep-count=1`, pushing a new image version deletes the previous revision within 24 hours. If an unforeseen runtime regression occurs in production, **no prior image exists in Artifact Registry to rollback to**, forcing a rebuild from git.
- **Storage Profile of Compressed Images (`[ESTIMATED]`):**
  - In Phase 3, the multi-stage backend container produced an uncompressed size of 619 MB, which compresses to `[ESTIMATED]` **~170–190 MiB** on Artifact Registry.
  - The free storage allowance is **0.5 GiB (512 MiB)** aggregated across the billing account.
- **Revised Policy Recommendation (`keep-count=2`) & Storage Caveat:**
  - Retain **the latest 2 tagged revisions** (`keep-count=2`).
  - Estimated storage consumption: $2 \times \text{[ESTIMATED] 180 MiB} \approx 360\text{ MiB}$ (~0.35 GiB).
  - **Storage Caveat (Not Guaranteed):** It **cannot be guaranteed that two images will definitely fit within 0.5 GiB**. Image layer compression (gzip vs. zstd) and layer deduplication across revisions determine actual physical storage in Artifact Registry. If revisions share minimal layers or uncompressed container size grows, two revisions could exceed 512 MiB and incur storage charges ($0.10/GiB-mo). Storage remains an estimate until empirically measured in GCP.
  - **Operational Benefit:** Retaining 2 images ensures the immediately preceding stable image revision (N-1) is available for zero-downtime rollback if revision N experiences issues.

---

## 4. End-to-End Deployment Sequence & Phase Alignment

The complete deployment lifecycle is organized across strictly phased boundaries to maintain zero unexpected spend and eliminate circular build dependencies:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Phase 4: GCP Foundation Planning & Safety Audit (Current Phase)             │
│ - Zero provisioning mode. Document foundation plan, cost model & IAM.       │
│ - Require explicit operator approval before Phase 5.                        │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Phase 5: Database & Persistence Strategy (Isolated Supabase Free)           │
│ - Operator provisions dedicated non-production Supabase project.            │
│ - Run Alembic migrations (001, 002) via Session Pooler on Port 5432.        │
│ - Execute migration 003_grant_authenticated_permissions.py.                 │
│ - Execute 7-step Security Validation Plan (Option B RLS & auth.uid()).      │
│ - Ingest local SEC filing corpus into Supabase pgvector.                    │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Phase 6: Backend Deployment & Health Verification                           │
│ - Operator approves GCP API enablement (run, artifactregistry, secretmgr).  │
│ - Provision Secret Manager secrets (DATABASE_URL, OPENAI_API_KEY).          │
│ - Configure Artifact Registry with keep-count=2 cleanup policy.              │
│ - Build and push backend image (document-copilot-backend:latest).           │
│ - Deploy Cloud Run service (us-central1, min=0, max=2, 512 MiB, Gen2).      │
│ - Verify container startup, non-root user, and /health probe (200 OK).      │
│ - Capture official Cloud Run URL (e.g. https://dcopilot-xyz-uc.a.run.app).  │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Phase 7: Frontend Deployment & Ingress/Routing                              │
│ - Inject Cloud Run URL into VITE_API_BASE_URL.                              │
│ - Inject Supabase public URL/Anon key into VITE_SUPABASE_*.                 │
│ - Execute production bundle build (pnpm build).                             │
│ - Deploy static bundle (frontend/dist) to Firebase Hosting (Blaze plan).    │
│ - Update Cloud Run ALLOWED_ORIGINS with production Firebase domain.         │
│ - Verify client SPA routing and deep links on live Firebase CDN.            │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Phase 8: E2E Verification, Observability & Handover                         │
│ - Execute live multi-tenant isolation tests (User A vs User B).             │
│ - Verify live SSE chat streaming with SEC filing citations and grounding.   │
│ - Verify scale-to-zero behavior and pre-warming protocol for interviews.    │
│ - Hand over operational runbook and project documentation.                  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Security & IAM Architecture

### 5.1 Service Accounts & Least Privilege
- **Runtime Identity:** Dedicated service account `dcopilot-runner@<project-id>.iam.gserviceaccount.com`.
- **Secret Access:** Granted `roles/secretmanager.secretAccessor` **strictly at the resource level** on the 2 specific secrets (`DATABASE_URL`, `OPENAI_API_KEY`), NOT at the project level.
- **Zero Excessive Permissions:** No `roles/editor`, no `roles/owner`, no Cloud SQL admin, no Cloud Storage admin.
- **Deployer Identity:** Operator's human Google Account managing deployments via `roles/run.admin`, `roles/artifactregistry.admin`, and `roles/secretmanager.admin`.

---

## 6. Pre-Provisioning Checklist & Approval Gates

Before any provisioning can proceed, the operator must complete and confirm:

- [ ] **Dedicated GCP Project ID:** A dedicated, isolated GCP project (e.g. `dcopilot-demo-2026`).
- [ ] **Billing Account Verification:** Active billing account attached with confirmation that shared quotas (>2 Secret Manager versions, >0.25 GiB Artifact Registry storage) are not consumed by other projects.
- [ ] **Budget Alert:** Budget alert configured at ₹1.00 ($0.01) with notification email.
- [ ] **Region Selection:** Reaffirmed `us-central1` (Tier 1 Always Free).
- [ ] **Operator Tooling:** Confirmation whether `gcloud` CLI or Google Cloud Console will be used for execution.
