# Phase 8 — End-to-End Verification Guide

This document defines the procedure for executing automated end-to-end (E2E) verification of Document Copilot deployed on Google Cloud Platform and Supabase.

---

## 1. Architecture & Target Endpoints

| Component | Target URL / Reference | Security Context |
|---|---|---|
| **Frontend** | `https://dcopilot-nonprod-2026.web.app` | Global Edge CDN (Firebase Hosting) |
| **Backend API** | `https://dcopilot-backend-lmcmz5dgoa-el.a.run.app` | Cloud Run (`asia-south1`), Least-Privilege Role |
| **Auth & Database** | `https://ikgrgpwfzslbosdxwjhg.supabase.co` | Isolated Non-Production Supabase (`us-east-1`) |
| **Database Identity** | `dcopilot_app.ikgrgpwfzslbosdxwjhg` | Port 5432 Session Pooler, RLS Enforced |

---

## 2. Prerequisites & Manual Operator Setup

Before the automated runner can execute Stages 3–6, a non-production test user must be established in the isolated Supabase project.

### Step A: Create Confirmed Test User in Supabase Dashboard
1. Open the [Supabase Dashboard](https://supabase.com/dashboard/project/ikgrgpwfzslbosdxwjhg).
2. Navigate to **Authentication &rarr; Users &rarr; Add user &rarr; Create user**.
3. Set user credentials:
   - **Email:** `test-operator@driftwood.internal` (or your preferred test email).
   - **Password:** Enter a strong password and record it securely.
4. **Important:** Check the **"Auto-confirm user?"** checkbox before clicking **Create user**.
   *(Because `mailer_autoconfirm` is disabled by default, unconfirmed users cannot acquire session tokens).*

### Step B: Configure Redirect URLs in Supabase Dashboard
1. In the Supabase Dashboard, navigate to **Authentication &rarr; URL Configuration**.
2. Set **Site URL** to:
   ```text
   https://dcopilot-nonprod-2026.web.app
   ```
3. In **Redirect URLs**, add the following wildcard entry:
   ```text
   https://dcopilot-nonprod-2026.web.app/**
   https://dcopilot-nonprod-2026.firebaseapp.com/**
   ```
4. Click **Save**.

---

## 3. Important Architectural Notice: Document Uploads

> [!IMPORTANT]
> **User-Facing Document Uploads Are NOT IMPLEMENTED**
> Document Copilot is intentionally architected as a **Curated SEC Research Terminal**. 
> - There are **no public upload endpoints** in FastAPI.
> - There are **no cloud object storage buckets** configured for user uploads.
> - There are **no file upload buttons** in the frontend user interface.
> 
> The document corpus is populated exclusively through an administrative offline ingestion pipeline (`backend/ingest/ingest_corpus.py`). Do not attempt to test user file uploads.

---

## 4. Corpus Testing Scenarios

### Scenario A — Empty Corpus (Current Non-Production State)
In the fresh non-production database, `source_documents` and `document_chunks` contain 0 records:
- The retriever returns 0 vector and keyword hits safely.
- The agent outputs a clear notice: *"The retrieved SEC filings do not contain sufficient information to answer this question."*
- `GroundingValidator` confirms 0 citations reference 0 passages (`is_valid: True`).
- Assistant message is persisted with `citations: []`. Zero citations are fabricated.

### Scenario B — Seeded Corpus (Future Phase 8C)
To test citations against real financial filings:
1. Run local corpus download for a test ticker (e.g. `AAPL`):
   ```bash
   python data/download.py --tickers AAPL --form 10-K
   ```
2. Run the ingestion pipeline against the non-production database using administrative credentials:
   ```bash
   DATABASE_URL="<ADMIN_CONN_STRING>" uv run python -m ingest.ingest_corpus
   ```
3. Re-run the verification runner. The agent will retrieve matched passages and emit structured bracketed citations `[1]`, `[2]` linked to real chunk UUIDs.

---

## 5. Verification Runner Execution

The verification runner is located at `backend/tests/verify_gcp_e2e.py`. It is a standalone CLI tool that does **not** run automatically during unit testing or deployment.

### How to Run:
```bash
# Set required test user email and run runner
E2E_TEST_USER_EMAIL="test-operator@driftwood.internal" python3 backend/tests/verify_gcp_e2e.py
```
> [!IMPORTANT]
> The runner prompts for the test user's password securely via `getpass.getpass()`.
> It does **not** accept `E2E_TEST_USER_PASSWORD` from environment variables, command-line arguments, or config files.
> Credentials and access tokens are held strictly in memory and are never echoed, logged, or written to disk.

### Safety & Execution Lifecycle:

```mermaid
flowchart TD
    S1["Stage 1: Strict Hostname & Protocol Guard<br/>(Exact allowlist: Cloud Run & nonprod Supabase only; rejects production)"] --> S2["Stage 2: Public Health & 401 Probes<br/>(GET /health == 200, GET /api/threads == 401)"]
    S2 --> S3["Stage 3: Interactive Supabase Authentication<br/>(Prompts via getpass; in-memory JWT only)"]
    S3 --> S4["Stage 4: Authenticated Thread Lifecycle (CRUD)<br/>(Creates [E2E-TEST-UUID] thread, lists, updates)"]
    S4 --> S5["Stage 5: Chat Turn Execution & Robust SSE Streaming<br/>(Buffer loop: status → retrieved → validating → done)"]
    S5 --> S6["Stage 6: Error-Preserving Cleanup (finally:)<br/>(Deletes synthetic thread; never masks test exceptions)"]
```

### Data Created and Deleted:
- **Created:** Exactly one synthetic chat thread with title `[E2E-TEST-<UUID>]` and one test user message.
- **Deleted:** That exact synthetic thread (and its cascaded message/citations) is deleted in Stage 6 via `DELETE /api/threads/{thread_id}`.
- **Zero Pollution:** No other threads or user records are ever modified or removed.

---

## 6. Expected Outcomes & Troubleshooting

| Outcome | Meaning | Action |
|---|---|---|
| **ALL 6 STAGES PASSED** | Cloud Run, Firebase Hosting, and Supabase are fully integrated and functional. | Ready for recruiter demo and production deployment. |
| **STAGE 1 FAIL** | Target URL contains `pmlsaeajgwdmheciuvgz` or is not HTTPS. | Runner automatically aborts to protect production. |
| **STAGE 2 FAIL** | Cloud Run `/health` not 200, or protected routes do not return 401. | Check Cloud Run revision status and IAM. |
| **STAGE 3 FAIL (Email not confirmed)** | Test user exists but was not auto-confirmed. | Check "Auto-confirm user?" in Supabase Dashboard. |
| **STAGE 4 FAIL** | Thread creation returned error or mismatched `user_id`. | Verify database pooler and RLS role `dcopilot_app`. |
| **STAGE 5 FAIL (Corpus Violation)** | Agent generated citations without retrieved passages. | Grounding validator prevented persistence of fabricated data. |
| **STAGE 6 FAIL** | Thread deletion failed. | Runner logs the orphan thread ID for manual deletion. |
