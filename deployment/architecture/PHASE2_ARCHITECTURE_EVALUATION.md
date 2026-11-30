# Phase 2 Final Decision Review: Security, Connectivity, Regional Trade-Offs & Reliability

- **Project:** Document Copilot GCP Deployment Demo
- **Document Version:** 1.2.0 (Final Phase 2 Decision Review)
- **Status:** Complete (Awaiting User Formal Approval)
- **Date Checked:** 2026-11-18
- **Author:** Antigravity Agent
- **Target Branch:** `feature/gcp-deployment`

---

## 1. Executive Summary & Verdict

### Final Budget & Operational Verdict
**EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK**

> [!WARNING]
> **Why "EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK"?**
> 1. **No Hard Spending Caps on GCP:** Google Cloud Platform requires an active billing account. Google Cloud Billing Budgets provide email alerts but **DO NOT stop running services or cap billing**. If an uncontrolled spike, crawling loop, or unmanaged Artifact Registry revision accumulation occurs, GCP will charge standard on-demand rates.
> 2. **Shared Quota Aggregation:** All Always Free allowances (Cloud Run, Artifact Registry, Secret Manager, Cloud Build, Egress) are **pooled across the entire Google Cloud Billing Account**, not isolated to this project. Existing workloads on your account will compete for these free quotas.
> 3. **Egress Region Dependency:** GCP's 1 GB/month Always Free internet egress applies **only to North American source regions** (`us-central1`, `us-east1`, `us-west1`). Deploying in `asia-south1` (Mumbai) bills internet egress from byte 1 ($0.12–$0.19/GB).
> 4. **Supabase Inactivity Pausing:** Supabase Free databases **automatically pause after 7 consecutive days of zero API requests** and take 2–5 minutes to restore from the dashboard.
> 5. **No Automatic Backups on Free Tier:** Supabase Free provides **zero automated backups** or Point-in-Time Recovery (PITR). Database loss requires manual re-ingestion or restoration from a manual SQL dump.

---

## 2. Exhaustive Database Security Audit

### 2.1 Backend Database Access Path Audit
Every database access path across the entire backend repository was systematically audited:

| Component / File | Operation | Target Tables | User Ownership Enforcement | Audit Classification |
|---|---|---|---|---|
| `backend/app/auth/dependencies.py` | `get_current_user` | `profiles` | Reads/creates profile using verified `user_id` from Supabase JWT (`supabase.auth.get_user`). | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `list_threads` | `chat_threads` | Calls `get_user_threads(db, user_id=user.id)`. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `new_thread` | `chat_threads` | Calls `create_thread(db, user_id=user.id, title=payload.title)`. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `get_thread` | `chat_threads` | Calls `get_thread_by_id(db, thread_id=thread_id, user_id=user.id)`. Returns 404 if not found or unauthorized. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `update_thread` | `chat_threads` | Calls `update_thread_title(db, thread_id=thread_id, user_id=user.id, title=payload.title)`. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `remove_thread` | `chat_threads` | Calls `delete_thread(db, thread_id=thread_id, user_id=user.id)`. Cascades to messages and citations. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `list_messages` | `chat_messages`, `message_citations` | Calls `get_thread_messages(db, thread_id=thread_id, user_id=user.id)`. Verifies thread ownership before querying messages. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `send_message` | `chat_threads`, `chat_messages`, `message_citations` | Calls `execute_chat_turn(...)`. Verifies thread ownership before persisting messages or citations. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/api/threads.py` | `stream_message` | `chat_threads`, `chat_messages`, `message_citations` | Calls `execute_chat_turn_stream(...)`. Verifies thread ownership before initiating SSE stream. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/chat/orchestrator.py` | `execute_chat_turn` / `stream` | `chat_threads`, `chat_messages`, `message_citations` | Explicitly checks `get_thread_by_id(db, thread_id, user.id)`. Passes `user_id` to dependencies. | `[VERIFIED]` Strict App-Level Check |
| `backend/app/assistant/agent.py` | Tool `search_sec_filings` | `source_documents`, `document_chunks` | Calls `retriever.retrieve(...)`. Reads public SEC filing corpus only (no user data). | `[VERIFIED]` Public Corpus (Read-Only) |
| `backend/app/retrieval/queries.py` | Hybrid Vector + FTS | `source_documents`, `document_chunks` | Cosine similarity & full-text search against public SEC filings. No user-owned rows touched. | `[VERIFIED]` Public Corpus (Read-Only) |
| `backend/app/database/documents.py` | Upsert / Chunks | `source_documents`, `document_chunks` | Ingestion helpers used exclusively by offline ingestion CLI. | `[VERIFIED]` Admin CLI Only |
| `backend/ingest/ingest_corpus.py` | Offline CLI Ingestion | `source_documents`, `document_chunks` | Standalone script executed manually by developer; not exposed via HTTP. | `[VERIFIED]` Admin CLI Only |
| `backend/app/main.py` | `health` probe | None | Returns static `{"status": "ok"}`. Zero DB interaction. | `[VERIFIED]` No DB Access |

### 2.2 Security Findings & RLS Status
1. **Application-Level Coverage:** Application-level ownership checks (`where(ChatThread.user_id == user_id)`) **completely cover 100% of existing user-facing query paths**. No user can access, modify, or delete another user's threads or messages through the current API endpoints.
2. **Current RLS Reality:** Because SQLAlchemy connects using the privileged `postgres` superuser/table-owner credentials, PostgreSQL **bypasses Row-Level Security** policies by default.
3. **Defense-in-Depth Rationale:** While application-level checks currently isolate data, relying solely on Python application code leaves the system vulnerable to future regressions (e.g. a developer adding an endpoint that forgets `where(ChatThread.user_id == user_id)`). Enabling true database-level RLS provides strict defense-in-depth.

> [!WARNING] RLS Implementation Status: [PROPOSED]
> Option B is a proposed architecture and has NOT been verified in this codebase. The dedicated non-superuser database role, PostgreSQL table grants, role switching mechanism (`SET LOCAL role`), JWT claim injection (`SET LOCAL request.jwt.claims`), and transaction isolation with SQLAlchemy connection pooling still require empirical validation and testing before implementation.

### 2.3 Proposed Transaction-Level RLS Implementation Plan [PROPOSED]
To establish true engine-enforced RLS in PostgreSQL via SQLAlchemy without breaking connection pooling:

1. **Dedicated Non-Superuser Database Role [PROPOSED - REQUIRES VALIDATION]:**
   Create a dedicated application database role (e.g. `app_user` / `authenticated`) with explicit table grants (SELECT, INSERT, UPDATE, DELETE on application tables), prohibiting superuser or table-owner bypass.
2. **Transaction-Scoped Configuration [PROPOSED - REQUIRES VALIDATION]:**
   Inside each request, within an explicit transaction block, execute:
   ```sql
   SET LOCAL role = 'authenticated';
   SET LOCAL request.jwt.claim.sub = '<user_uuid>';
   SET LOCAL request.jwt.claims = '{"sub": "<user_uuid>", "role": "authenticated"}';
   ```
   Because `SET LOCAL` is used, PostgreSQL automatically clears these settings when the transaction commits or rolls back.
3. **Connection-Pool Hygiene & Reuse Risk [PROPOSED - REQUIRES VALIDATION]:**
   - **Risk:** If a connection is returned to SQLAlchemy's pool with residual session state, a subsequent request for User B could inherit User A's identity.
   - **Protection:**
     - Engine event listener on connection checkout / checkin: execute `DISCARD TEMP; RESET ALL;`.
     - In FastAPI's `get_db` dependency: wrap execution in `try ... finally: db.execute(text("RESET ALL")); db.close()`.
4. **Preserving Application-Level Checks:**
   Application-level `where(ChatThread.user_id == user_id)` filters will remain active as the primary layer of defense, with PostgreSQL RLS acting as the secondary safety net.
5. **Automated Verification Test Suite:**
   Before deployment, implement 5 automated tests:
   - *Test 1 (Read Isolation):* User A creates Thread A. User B issues `GET /api/threads/{thread_a_id}` -> Expect `404 Not Found`.
   - *Test 2 (Update Isolation):* User B issues `PATCH /api/threads/{thread_a_id}` -> Expect `404 Not Found`, title unchanged.
   - *Test 3 (Delete Isolation):* User B issues `DELETE /api/threads/{thread_a_id}` -> Expect `404 Not Found`, thread remains intact.
   - *Test 4 (Message Isolation):* User B issues `GET /api/threads/{thread_a_id}/messages` -> Expect `404 Not Found`.
   - *Test 5 (Direct SQL RLS Enforcement):* A raw query executed under role `authenticated` with User B's UUID executing `SELECT * FROM chat_threads WHERE id = :thread_a_id` returns 0 rows.

---

## 3. Supabase Connection & Pooler Configuration

### 3.1 Hostname Resolution & Dashboard Requirement
- **Rule:** The connection pooler hostname **MUST NOT be hardcoded or programmatically constructed**.
- **Rationale:** Supabase pooler hostnames vary across project creation dates, multi-tenant cluster assignments, and AWS regions (e.g. `aws-0-us-east-1.pooler.supabase.com` vs. cluster-specific URLs).
- **Procedure:** The operator must copy the exact pooler connection URI from the **Supabase Dashboard**:
  `Project Settings -> Database -> Connection string -> Pooler -> Mode: Session (Port 5432)`.

### 3.2 SQLAlchemy & Alembic Compatibility with Session Mode
- **Port 5432 (Session Mode):**
  - Fully compatible with SQLAlchemy standard connection pooling (`QueuePool`).
  - Fully supports PostgreSQL prepared statements and statement caching.
  - Fully supports transaction locks, advisory locks, and DDL schema migrations required by Alembic (`alembic upgrade head`).
  - Supports `SET LOCAL` transaction parameters.
- **Port 6543 (Transaction Mode):**
  - **Incompatible** with standard Alembic migrations (DDL locking fails).
  - Breaks prepared statements unless statement caching is disabled and `poolclass=NullPool` is configured.
  - **Verdict:** Session Mode (Port 5432) is mandatory.

### 3.3 Conservative Connection Pool Sizing
Supabase Free micro compute instances allocate limited connection slots to the shared Supavisor pooler (~15–20 max connections).

To prevent connection starvation or `FATAL: remaining connection slots are reserved` errors under Cloud Run autoscaling:
- `pool_size = 2` (base connections kept per container)
- `max_overflow = 3` (burst connections per container)
- `max-instances = 2` (maximum Cloud Run instances)
- **Total Maximum Connections from Backend:** `2 instances * (2 + 3) = 10 connections`.
- Leaves 5–10 connection slots reserved for Alembic migrations, manual CLI tasks, and Supabase dashboard operations.
- `pool_recycle = 300` (recycles connections every 5 minutes to release idle sockets).

---

## 4. Region & Performance Trade-Off Analysis

### 4.1 Comparative Evaluation: Recruiter in India Accessing Demo

| Evaluation Dimension | Option 1: US Co-Location (`us-central1` + `us-east-1`) | Option 2: India Co-Location (`asia-south1` + `ap-south-1`) |
|---|---|---|
| **Cloud Run Region** | `us-central1` (Iowa, USA) | `asia-south1` (Mumbai, India) |
| **Supabase Region** | `us-east-1` (Virginia, USA) | `ap-south-1` (Mumbai, India) |
| **Frontend CDN Edge** | Firebase Hosting (Instant POP in Mumbai/Delhi) | Firebase Hosting (Instant POP in Mumbai/Delhi) |
| **Frontend Initial Load** | `[ESTIMATED]` <100 ms (Local Edge CDN) | `[ESTIMATED]` <100 ms (Local Edge CDN) |
| **Client-to-Backend Latency** | `[ESTIMATED]` ~160–200 ms (India to US) | `[ESTIMATED]` ~15–35 ms (India to Mumbai) |
| **Backend-to-DB Latency** | `[ESTIMATED]` ~25–40 ms (Iowa to Virginia) | `[ESTIMATED]` ~5–15 ms (Intra-Mumbai) |
| **Backend-to-OpenAI Latency** | `[ESTIMATED]` ~10–25 ms (US intra-continental) | `[ESTIMATED]` ~160–200 ms (Mumbai to US OpenAI servers) |
| **First SSE Streaming Token** | `[ESTIMATED]` ~1.5–2.5 seconds | `[ESTIMATED]` ~1.2–2.0 seconds |
| **GCP Always Free Internet Egress** | `[VERIFIED]` **1 GB/mo Free** (North America) | `[VERIFIED]` **0 GB Free** (Billed at $0.12/GB from byte 1) |
| **Expected Monthly Egress Cost** | **₹0.00** | **~₹5 – ₹15 / month** ($0.06 – $0.18 for 0.5–1.5 GB) |
| **Zero-Cost Constraint Compliance** | **Expected ₹0 within Quota (Subject to Billing & Availability Risk)** | **Violates Strict ₹0 (Small Monthly Charge)** |

### 4.2 Trade-Off Explanation
- **User Experience Reality:** Because frontend static assets are served from global CDN edge POPs in India, page load times are identical in both options. For chat streaming, the primary bottleneck is OpenAI LLM inference time (~1–2s). Deploying in Mumbai saves ~150ms on the initial HTTP handshake, but the backend still must cross the Pacific to query US-hosted OpenAI/OpenRouter models.
- **Decision Trade-Off:**
  - If **strict ₹0 out-of-pocket spend** is the paramount objective: **Option 1 (`us-central1` + `us-east-1`)** is mandatory due to GCP's North American free egress policy.
  - If **optimal responsiveness for Indian recruiters** is prioritized and the user explicitly approves paying **~₹10/month** for GCP egress: **Option 2 (`asia-south1` + `ap-south-1`)** is superior.

---

## 5. Cost Breakdown & Reliability Strategy

### 5.1 Itemized Service Cost & Billing Risk Register

| Service | Component | Free Allowance | Incurred Charge Trigger | Prevention & Defense Mechanism |
|---|---|---|---|---|
| **Google Cloud Run** | vCPU / RAM / Requests | 180k vCPU-s, 360k GiB-s, 2M req /mo | Traffic spike exceeding 2M req or setting `min-instances > 0`. | Enforce `min-instances=0`, `max-instances=2`, `concurrency=80`. |
| **Google Artifact Registry** | Docker Storage | 0.5 GiB-month | Pushing multiple revisions (>500 MiB). | Implement automated cleanup policy retaining only latest 1 tagged image. Frontend moved to Firebase (saves ~40MB). |
| **Google Cloud Build** | Build Compute | 120 build-minutes / day | Running frequent builds (>120 min/day) or using large custom machines. | Use default machine type; perform local container packaging when feasible. |
| **Google Secret Manager** | Secret Storage | 6 active versions, 10k calls /mo | Retaining >6 active versions on redeploy ($0.06/version-mo). | Store only 3 secrets (`DATABASE_URL`, `SUPABASE_KEY`, `OPENAI_KEY`); destroy old versions on update. |
| **Google Network Egress** | Internet Egress | 1 GB/mo from North America | Deploying outside North America, or outbound egress >1 GB/mo ($0.12/GB). | Co-locate in `us-central1`; compress SSE event streams; set ₹1 budget alert. |
| **Firebase Hosting** | Static CDN | 10 GB storage, 360 MB/day transfer | Exceeding 360 MB/day (Spark Plan stops serving; no auto-billing). | Static build is ~1.5 MB; 360 MB/day accommodates >200 visits/day. |
| **Supabase Free** | DB & Auth | 500 MB DB, 50k MAUs, 5 GB egress | Exceeding limits halts writes / pauses project (no auto-billing). | Ingest only vetted ~30 document demo corpus (~10 MB, 2% of quota). |

> [!CAUTION]
> **Budget Alerts Do Not Stop Billing:**
> Google Cloud Billing Budgets are notification tools only. They dispatch email alerts at 50%, 90%, and 100% of the defined threshold (e.g. ₹1.00), but **they do not shut down services**. Preventing unexpected spend relies strictly on infrastructure limits (`max-instances=2`, `min-instances=0`, cleanup policies).

### 5.2 Supabase Reliability & Disaster Recovery Strategy
1. **Inactivity Pausing:**
   - Supabase pauses free databases after **7 consecutive days of zero API requests**.
   - **Procedure:** Before scheduled recruiter interviews, the operator checks project status in the Supabase Dashboard and unpauses if dormant (takes 2–5 minutes).
2. **Database Backup & Restoration Plan:**
   - Because Supabase Free lacks automated backups, the demo environment relies on two reliable recovery paths:
     - **Path A (Deterministic Re-Ingestion):** The canonical source filings are stored locally in the repo at `data/corpus/`. Running `python backend/ingest/ingest_corpus.py` re-parses, chunks, embeds, and indexes the entire corpus in under 2 minutes.
     - **Path B (Manual SQL Dump Export):** Before major milestones, the operator executes:
       ```bash
       pg_dump --clean --if-exists --no-owner --no-privileges -d "$DATABASE_URL" -f backup.sql
       ```
       Restoring to a fresh database requires only:
       ```bash
       psql -d "$DATABASE_URL" -f backup.sql
       ```

---

## 6. Final Architecture Recommendation

```mermaid
flowchart TD
    subgraph Client ["Client Browser (Recruiter Demo in India)"]
        Browser["React 18 SPA (Vite + Tailwind v4)"]
    end

    subgraph Firebase ["Firebase Hosting (GCP Native CDN)"]
        FB_CDN["Global Edge CDN (Mumbai/Delhi POPs)\n0ms Cold Start, 10 GB Storage\n$0.00 / month (Spark Plan)"]
    end

    subgraph GCP ["Google Cloud Platform (Project: doc-copilot-demo, Region: us-central1)"]
        subgraph Backend_Service ["Cloud Run: Backend"]
            BE_Container["FastAPI App (Python 3.12, Uvicorn)\nSSE Streaming, listen $PORT\nmin=0, max=2\n1 vCPU, 512 MiB"]
        end

        subgraph Security ["GCP Security & Build Services"]
            SM["Secret Manager\n(3 Active Versions:\nDATABASE_URL, SUPABASE_KEY, OPENAI_KEY)\nLimit: 6 max"]
            AR["Artifact Registry\n(Docker Repo: Backend only, Retain 1 Version max)\nLimit: 0.5 GiB"]
        end
    end

    subgraph Supabase ["Supabase Free Project (Region: us-east-1)"]
        Pooler["Supavisor Pooler (Port 5432, Session Mode, IPv4)\n(Actual host copied from Supabase Dashboard)\nUser: postgres.PROJECT_REF"]
        DB[("PostgreSQL 15+\n- pgvector (1536-dim HNSW)\n- tsvector Full-Text Search\n- 500 MB Storage")]
        Auth["Supabase Auth Engine\n(Email Auth, JWT Issuer)"]
    end

    subgraph External ["External LLM Gateway"]
        OpenRouter["OpenRouter / OpenAI API\n(Embeddings + Chat Completions)"]
    end

    %% Client Interactions
    Browser -->|"1. HTTPS GET (Static SPA Assets - Local Edge POP)"| FB_CDN
    Browser -->|"2. Auth Flow (Sign-up/Login, JWT)"| Auth
    Browser -->|"3. HTTPS REST / SSE Stream (/api/chat, Bearer JWT)"| BE_Container

    %% Backend Dependencies
    BE_Container -->|"4. Validate JWT (supabase.auth.get_user)"| Auth
    BE_Container -->|"5. SQL Queries / pgvector Search (Pooler Port 5432)"| Pooler
    Pooler --> DB
    BE_Container -->|"6. Generate Embeddings & Stream LLM Tokens"| OpenRouter
    BE_Container -.->|"Read Secrets at Cold Start"| SM
    AR -.->|"Deploy Container Image"| BE_Container
```

---

## 7. Remaining Blockers & Approval Checklist

### 7.1 Remaining Blockers

| Blocker ID | Description | Resolution Phase |
|---|---|---|
| **BLOCKER-01** | Need user confirmation on Region selection (`us-central1` vs `asia-south1`). | Resolved upon user approval of this document. |
| **BLOCKER-02** | Need user confirmation on Data Isolation implementation (Keep App-Level only vs. Add Database RLS). | Resolved upon user approval of this document. |
| **BLOCKER-03** | Frontend build requires backend Cloud Run URL (`VITE_API_BASE_URL`). | Scheduled for Phase 6/7 deployment ordering. |
| **BLOCKER-04** | User must provide isolated GCP Project ID and isolated Supabase Demo Project credentials. | Scheduled for Phase 4 & Phase 5. |

### 7.2 Exact Approval Checklist for Implementation

Please review and provide formal sign-off on the following items before Phase 3 can proceed:

- [ ] **Architecture Approval:** Approve Corrected Architecture B (Cloud Run Backend + Firebase Hosting Frontend + Isolated Supabase Free Pooler).
- [ ] **Region Decision:** Choose one:
  - **Option 1 (Recommended for ₹0):** Cloud Run in `us-central1` + Supabase in `us-east-1`. (Expected ₹0 budget compliance within 1 GB free egress allowance; `[ESTIMATED]` 25–40ms DB latency).
  - **Option 2 (Lowest Latency for India):** Cloud Run in `asia-south1` + Supabase in `ap-south-1`. (`[ESTIMATED]` 5–15ms DB latency; user explicitly accepts potential ~₹10/mo egress billing).
- [ ] **Data Isolation Decision:** Choose one:
  - **Option A (Zero Code Changes):** Rely on existing verified application-level user filtering (`where(ChatThread.user_id == user_id)`), matching current Railway behavior.
  - **Option B (Engine-Enforced RLS Defense-in-Depth):** Implement transaction-scoped `SET LOCAL role` and `SET LOCAL request.jwt.claims` in SQLAlchemy with pool reset listeners and automated isolation tests (requires modifying backend code during Phase 5/6).
- [ ] **Billing Account Quota Attestation:** Confirm that your Google Cloud Billing Account has no existing projects consuming >3 Secret Manager versions or >0.25 GiB Artifact Registry storage.
- [ ] **Budget Alert Threshold:** Confirm budget alert limit of ₹1.00 ($0.01) with notification email.
