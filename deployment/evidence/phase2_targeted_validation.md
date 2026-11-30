# Phase 2 Targeted Validation & Technical Evidence Audit

- **Project:** Document Copilot GCP Deployment
- **Audit Version:** 1.2.0 (Final Security, Connectivity & Performance Validation)
- **Audit Date:** 2026-11-18
- **Auditor:** Antigravity Agent
- **Target Branch:** `feature/gcp-deployment`
- **Scope:** Technical validation of all backend database access paths, RLS enforcement, Supabase pooler connectivity, regional performance trade-offs, pricing aggregations, demo reliability, and frontend hosting architecture.
- **Rules Followed:** No cloud provisioning, no billing enabled, zero code changes, no production access.

---

## 1. Exhaustive Backend Database Access Path Audit

Every backend database access path across the entire codebase was systematically audited:

| Component / Function | File Path | Target Entity | User Ownership Check | Audit Evidence & Classification |
|---|---|---|---|---|
| `get_current_user` | `backend/app/auth/dependencies.py` | `Profile` | Reads profile by authenticated user's UUID; creates one if missing. | `[VERIFIED]` Strict App-Level Check: `user_id` extracted from verified Supabase JWT. |
| `list_threads` | `backend/app/api/threads.py` | `ChatThread` | Queries threads owned by `user.id`. | `[VERIFIED]` Strict App-Level Check: `get_user_threads(db, user_id=user.id)`. |
| `new_thread` | `backend/app/api/threads.py` | `ChatThread` | Creates thread assigned to `user.id`. | `[VERIFIED]` Strict App-Level Check: `create_thread(db, user_id=user.id, ...)`. |
| `get_thread` | `backend/app/api/threads.py` | `ChatThread` | Queries thread by ID and `user.id`. Returns 404 if not owned. | `[VERIFIED]` Strict App-Level Check: `get_thread_by_id(db, thread_id, user_id=user.id)`. |
| `update_thread` | `backend/app/api/threads.py` | `ChatThread` | Updates thread title if owned by `user.id`. Returns 404 if not owned. | `[VERIFIED]` Strict App-Level Check: `update_thread_title(db, thread_id, user_id=user.id, ...)`. |
| `remove_thread` | `backend/app/api/threads.py` | `ChatThread` | Deletes thread if owned by `user.id`. Cascades to messages/citations. | `[VERIFIED]` Strict App-Level Check: `delete_thread(db, thread_id, user_id=user.id)`. |
| `list_messages` | `backend/app/api/threads.py` | `ChatMessage`, `MessageCitation` | Lists messages for thread after verifying thread ownership. | `[VERIFIED]` Strict App-Level Check: Returns 404 if thread not owned by `user.id`. |
| `send_message` | `backend/app/api/threads.py` | `ChatMessage`, `MessageCitation` | Persists user message and assistant turn after verifying thread ownership. | `[VERIFIED]` Strict App-Level Check: `execute_chat_turn(...)` validates ownership first. |
| `stream_message` | `backend/app/api/threads.py` | `ChatMessage`, `MessageCitation` | Streams SSE tokens and persists turn after verifying thread ownership. | `[VERIFIED]` Strict App-Level Check: `execute_chat_turn_stream(...)` validates ownership first. |
| `execute_chat_turn` | `backend/app/chat/orchestrator.py` | `ChatThread`, `ChatMessage`, `MessageCitation` | Orchestrates RAG turn; verifies `get_thread_by_id(db, thread_id, user.id)`. | `[VERIFIED]` Strict App-Level Check: Returns 404 immediately if ownership check fails. |
| `search_sec_filings` (Agent Tool) | `backend/app/assistant/agent.py` | `SourceDocument`, `DocumentChunk` | Tool executed by PydanticAI agent to query SEC filings. | `[VERIFIED]` Public Corpus (Read-Only): SEC filings are shared public documents. |
| `search_vector_chunks` | `backend/app/retrieval/queries.py` | `DocumentChunk`, `SourceDocument` | Cosine similarity search using pgvector. | `[VERIFIED]` Public Corpus (Read-Only): No user-specific data accessed. |
| `search_full_text_chunks` | `backend/app/retrieval/queries.py` | `DocumentChunk`, `SourceDocument` | BM25/FTS search using Postgres `search_vector`. | `[VERIFIED]` Public Corpus (Read-Only): No user-specific data accessed. |
| Ingestion Operations | `backend/app/database/documents.py` | `SourceDocument`, `DocumentChunk` | Functions to upsert filings and chunk vectors. | `[VERIFIED]` Admin CLI Only: Called only by offline ingestion CLI. |
| Corpus Ingestion CLI | `backend/ingest/ingest_corpus.py` | `SourceDocument`, `DocumentChunk` | Developer CLI to populate local corpus. | `[VERIFIED]` Admin CLI Only: Not accessible via HTTP API. |
| Health Check | `backend/app/main.py` | None | Liveness probe returning static `{"status": "ok"}`. | `[VERIFIED]` No DB Interaction. |

### 1.2 Database Security Verdict & Defense-in-Depth RLS Design [PROPOSED]
- **Application Coverage:** Application-level ownership checks currently **cover 100% of user data paths**. No user can read, mutate, or delete another user's threads or messages via the API.
- **Current RLS Reality:** Because SQLAlchemy connects using the `postgres` superuser/table-owner credentials, PostgreSQL **bypasses Row-Level Security** policies by default.
- **Proposed Transaction-Level RLS Design (Option B) [PROPOSED - REQUIRES VALIDATION]:**
  - *Status:* Option B is proposed, not verified. The dedicated database role, grants, role switching (`SET LOCAL role`), JWT claims injection (`SET LOCAL request.jwt.claims`), and transaction isolation with connection pooling still require validation and empirical testing.
  - **Dedicated Non-Superuser Role:** Create an application database role with explicit table grants, prohibiting superuser/table-owner bypass.
  - **Transaction Scope:** Execute `SET LOCAL role = 'authenticated'` and `SET LOCAL request.jwt.claim.sub = '<user_uuid>'` within each request's transaction block. PostgreSQL automatically resets these parameters on commit/rollback.
  - **Connection-Pool Reset:** To eliminate the risk of connection-pool identity contamination, attach an event listener on connection checkout/return (`RESET ALL; DISCARD TEMP;`).
  - **Defense-in-Depth:** Application-level `where(ChatThread.user_id == user_id)` filters will be retained alongside database-level RLS.
  - **Verification Tests:** Automated tests must verify:
    1. User A creating Thread A; User B receiving 404 on `GET /api/threads/{thread_a_id}`.
    2. User B receiving 404 on `PATCH /api/threads/{thread_a_id}`.
    3. User B receiving 404 on `DELETE /api/threads/{thread_a_id}`.
    4. User B receiving 404 on `GET /api/threads/{thread_a_id}/messages`.
    5. Direct SQL query under `authenticated` role with User B's UUID returning 0 rows for Thread A.

---

## 2. Supabase Connection & Pooler Behavior

### 2.1 Direct Connection vs. Pooler (Supavisor)

| Attribute | Supabase Direct Connection | Supabase Pooler (Session Mode) | Supabase Pooler (Transaction Mode) |
|---|---|---|---|
| **Hostname** | `db.[project-ref].supabase.co` | **Copied from Supabase Dashboard** (Do NOT construct) | **Copied from Supabase Dashboard** (Do NOT construct) |
| **Port** | `5432` | `5432` | `6543` |
| **IP Resolution** | **IPv6-only** on Free Tier | **IPv4 & IPv6** | **IPv4 & IPv6** |
| **Cloud Run Default Egress** | **INCOMPATIBLE** (Times out / unreachable) | **COMPATIBLE** | **COMPATIBLE** |
| **Username Syntax** | `postgres` | `postgres.[project-ref]` | `postgres.[project-ref]` |
| **SQLAlchemy QueuePool** | Compatible | **Compatible** | Incompatible (requires `NullPool`) |
| **Alembic Migrations** | Compatible | **Compatible** | Incompatible (locks fail) |
| **Max Connections (Free)** | ~60 direct | ~15–20 pooler connections | High |
| **SSL Requirement** | Mandatory (`sslmode=require`) | Mandatory (`sslmode=require`) | Mandatory (`sslmode=require`) |

### 2.2 Dashboard Hostname Requirement
- **Rule:** The pooler hostname must **never be hardcoded or programmatically constructed**. The actual URI must be copied from **Supabase Dashboard -> Project Settings -> Database -> Connection string -> Pooler (Session Mode, Port 5432)**.

### 2.3 Conservative Pool Sizing
- `pool_size = 2`
- `max_overflow = 3`
- `max-instances = 2`
- Maximum connections = `2 * (2 + 3) = 10 connections`. Leaves 5–10 slots for Alembic and dashboard operations.
- `pool_recycle = 300` seconds.

---

## 3. Regional Comparison: US vs. India for Indian Recruiter

| Evaluation Dimension | Option 1: US Co-Location (`us-central1` + `us-east-1`) | Option 2: India Co-Location (`asia-south1` + `ap-south-1`) |
|---|---|---|
| **Frontend Load Time (India)** | `[ESTIMATED]` <100 ms (Local Firebase CDN POP) | `[ESTIMATED]` <100 ms (Local Firebase CDN POP) |
| **Client to Cloud Run Round-Trip** | `[ESTIMATED]` ~160–200 ms | `[ESTIMATED]` ~15–35 ms |
| **Cloud Run to Supabase Round-Trip** | `[ESTIMATED]` ~25–40 ms | `[ESTIMATED]` ~5–15 ms |
| **Cloud Run to OpenAI API** | `[ESTIMATED]` ~10–25 ms (US intra-continental) | `[ESTIMATED]` ~160–200 ms (Mumbai to US) |
| **First SSE Streaming Token** | `[ESTIMATED]` ~1.5–2.5 seconds | `[ESTIMATED]` ~1.2–2.0 seconds |
| **GCP Always Free Internet Egress** | `[VERIFIED]` **1 GB/mo Free** (North America) | `[VERIFIED]` **0 GB Free** (Billed at $0.12/GB from byte 1) |
| **Expected Monthly Out-of-Pocket** | **₹0.00** | **~₹5 – ₹15 / month** ($0.06 – $0.18) |
| **Zero-Cost Constraint Compliance** | **Expected ₹0 (Subject to Billing & Availability Risk)** | **Violates Strict ₹0 Budget** |

**Summary Trade-Off:**
Option 1 yields expected ₹0 out-of-pocket spend within free tier allowances (subject to cloud billing and availability risks). Option 2 provides an estimated marginally snappier handshake (~150ms faster) for Indian recruiters but introduces immediate minor billing charges from Google Cloud for egress.

---

## 4. Cost, Reliability & Disaster Recovery

### 4.1 Incurred Charges Risk Register
1. **Cloud Run:** Triggered if requests >2M/mo or `min-instances > 0`. (Mitigation: `min-instances=0`, `max-instances=2`).
2. **Artifact Registry:** Triggered if storage >0.5 GiB. (Mitigation: Retain 1 latest image, frontend moved to Firebase).
3. **Cloud Build:** Triggered if build-minutes >120/day. (Mitigation: Use default machine pool).
4. **Secret Manager:** Triggered if active secret versions >6. (Mitigation: Maintain exactly 3 active secrets).
5. **Network Egress:** Triggered in `asia-south1` from byte 1, or in `us-central1` if >1 GB/mo. (Mitigation: `us-central1` selection).
6. **Supabase Inactivity Pausing:** Free databases pause after 7 days without queries. Pre-demo verification required.
7. **Supabase Lack of Automated Backups:** No automated snapshots on Free tier.

### 4.2 Disaster Recovery Procedures
- **Deterministic Re-Ingestion:** All source filings are committed in `data/corpus/`. Running `python backend/ingest/ingest_corpus.py` re-embeds and re-populates the database in under 2 minutes.
- **Manual Export Command:**
  ```bash
  pg_dump --clean --if-exists --no-owner --no-privileges -d "$DATABASE_URL" -f backup.sql
  ```
- **Manual Restore Command:**
  ```bash
  psql -d "$DATABASE_URL" -f backup.sql
  ```
