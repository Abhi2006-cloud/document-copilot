# Phase 5: Supabase Security and Database Implementation Plan

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.1.0 (Critical Architecture Corrections: Dedicated Login Role & Connection-Level Listener)
- **Status:** Proposed Implementation Plan (Read-Only / Zero Cloud Resources Provisioned)
- **Target Environment:** Dedicated Non-Production Supabase Free PostgreSQL 15+ (`us-east-1`)
- **Connection Mode:** Supavisor Session Pooler (Port 5432, Session Mode over IPv4)

---

## 1. Executive Summary & Verification Findings

This document establishes the end-to-end implementation plan for Phase 5 of Document Copilot. It defines the database topology, security matrix, connection lifecycle, migration sequence, test suite, and rollback procedures.

### 1.1 Grounded Codebase Verification vs. Planning Assumptions

A strict audit of the actual codebase yielded the following ground-truth determinations:

| Component | Code Inspection Finding | Grounded Reality vs. Assumption |
|---|---|---|
| **SQLAlchemy Engine** | [backend/app/database/session.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/session.py) uses `create_engine` with `SessionLocal = sessionmaker(bind=engine)`. | **[VERIFIED CURRENT CODE] Synchronous SQLAlchemy 2.0 `Session`** connecting via `psycopg` (v3 sync driver). All database operations in repository modules (`chats.py`, `documents.py`) are synchronous. *(Note: Migrating to async `AsyncSession` would require modifying driver protocols and rewriting 100% of database queries; preserving synchronous `Session` maintains strict behavioral parity per Rule 1).* |
| **Existing Migrations** | `backend/alembic/versions/` contains `001_initial_schema.py` and `002_rls_policies.py`. | **[VERIFIED GAP]** Tables have RLS enabled, but **zero table or schema privileges have been granted to the `authenticated` role**. Running under `SET LOCAL ROLE authenticated` without an explicit grant migration results in immediate `permission denied for relation ...` errors. |
| **Repository `db.commit()` Usage** | [backend/app/database/chats.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/chats.py) calls `db.commit()` inside `create_thread`, `update_thread_title`, `delete_thread`, `create_message`, and `create_citations`. | **[CRITICAL HAZARD]** A request-wide transaction block (`with db.begin():`) will cause SQLAlchemy to crash with `InvalidRequestError`. Furthermore, `db.commit()` terminates the active transaction, reverting `SET LOCAL` settings. An `after_begin` session event listener is **mandatory** to re-apply RLS context across commits. |
| **Protected Query in Auth Dependency** | [backend/app/auth/dependencies.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/auth/dependencies.py) queries `db.get(Profile, user_id)` and commits. | **[CRITICAL HAZARD]** If `db.get(Profile, user_id)` runs before RLS context is established, `auth.uid()` evaluates to `NULL`, returning `None` and triggering a failed insert policy violation. Authentication must be decoupled into a 3-stage chain. |

---

## 2. Stage 1: Database Architecture & Connection Topology

### 2.1 Non-Production Supabase Project Configuration
The operator must create a dedicated non-production Supabase project adhering to:
- **Region:** `us-east-1` (AWS Virginia). Sited adjacent to the Cloud Run `us-central1` backend to minimize inter-service latency (~25–40 ms).
- **PostgreSQL Version:** 15+ (Standard Supabase engine).
- **Extensions:** `pgvector` pre-installed (version 0.5.1+).
- **Auth:** Email Auth enabled. "Confirm email" can be disabled in development for rapid testing.
- **Budget / Cost:** Supabase Free Tier ($0/month). Subject to 7-day inactivity pause.

### 2.2 Supavisor Connection Pooler Configuration
- **Port:** **5432 (Session Mode)**. Transaction Mode (Port 6543) is **strictly prohibited** because it breaks prepared statements, Alembic schema migrations, and transaction-local session state.
- **Protocol:** IPv4 over Public Internet with TLS (`sslmode=require`).
- **Connection URI Format:**
  ```text
  postgresql://postgres.<project-ref>:<db-password>@<pooler-host>:5432/postgres?sslmode=require
  ```
- **Sourcing Policy:** The connection URI must be copied directly from the Supabase Dashboard (`Project Settings -> Database -> Connection string -> Pooler -> Session Mode, Port 5432`). Hardcoding hostnames is prohibited.

### 2.3 Dedicated Application Database Roles & Privilege Model
In Supabase, PostgreSQL roles have pre-defined capabilities:
- **`postgres`:** Superuser / Project Owner. Owns the database, has `BYPASSRLS`. Used strictly for schema migrations and CLI corpus ingestion.
- **`dcopilot_app` (Proposed Dedicated Application Login Role):** Non-superuser login role (`NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOBYPASSRLS, NOINHERIT`). Connecting identity for Cloud Run runtime `DATABASE_URL`. Granted membership in `authenticated` to allow `SET LOCAL ROLE authenticated`. Does NOT own tables. Possesses zero table privileges when idle due to `NOINHERIT`. If `RESET ROLE` is ever executed, active role reverts to `dcopilot_app` where all queries fail closed with `permission denied`.
- **`authenticated`:** Pre-existing Supabase role representing a logged-in user. Has `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`. Target role for transaction-scoped RLS execution.
- **`anon`:** Public unauthenticated web visitor. Has `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`. Zero table permissions.

#### Required Role Setup & Explicit Table Grants
To enable Option B RLS with the dedicated application role while eliminating blanket default privileges, the migration role (`postgres`) executes:
```sql
-- 1. Create dedicated non-superuser application login role
CREATE ROLE dcopilot_app WITH
  LOGIN
  PASSWORD 'replace_with_strong_random_password'
  NOSUPERUSER
  NOCREATEDB
  NOCREATEROLE
  NOBYPASSRLS
  NOINHERIT;

-- 2. Grant membership in authenticated role (permits SET LOCAL ROLE authenticated)
GRANT authenticated TO dcopilot_app;

-- 3. Schema access
GRANT USAGE ON SCHEMA public TO dcopilot_app;
GRANT USAGE ON SCHEMA public TO authenticated;

-- 4. Explicit Table CRUD permissions for authenticated
GRANT SELECT, INSERT, UPDATE ON profiles TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_threads TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_messages TO authenticated;
GRANT SELECT, INSERT, DELETE ON message_citations TO authenticated;

-- 5. Explicit Read-Only permissions on SEC corpus tables
GRANT SELECT ON source_documents TO authenticated;
GRANT SELECT ON document_chunks TO authenticated;

-- 6. Explicitly protect source_documents and document_chunks from client modification
REVOKE INSERT, UPDATE, DELETE ON source_documents FROM authenticated, dcopilot_app, PUBLIC;
REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM authenticated, dcopilot_app, PUBLIC;

-- NOTE: Blanket ALTER DEFAULT PRIVILEGES and sequence grants are omitted.
-- Schema audit confirms zero sequences exist (all tables use UUID PKs).
```

### 2.4 Connection Pool Configuration
To prevent pooler connection exhaustion on Supabase Free Tier:
- **SQLAlchemy Sizing:**
  ```python
  engine = create_engine(
      settings.database_url,
      pool_pre_ping=True,
      pool_size=2,
      max_overflow=3,
      pool_recycle=1800,  # 30-minute recycling
  )
  ```
- **Connection Upper Bound:** With Cloud Run configured to `max-instances=2`, maximum total connections to Supabase = $2 \times (2 + 3) = 10\text{ connections}$. This safely fits within Supabase Free connection quotas (15–20 direct, 200 pooler).

### 2.5 Migration Execution Strategy
1. **Decoupled Execution:** Schema migrations are completely decoupled from Cloud Run container startup.
2. **Execution Timing:** Migrations are executed once via CLI before backend deployment:
   ```bash
   cd backend && uv run alembic upgrade head
   ```
3. **Migration Sequence:**
   - `001_initial_schema.py`: Creates tables, pgvector extension, HNSW/GIN indexes, RLS enable stubs.
   - `002_rls_policies.py`: Creates initial RLS policies for user tables and corpus.
   - `003_grant_authenticated_permissions.py` *(Proposed New Migration)*: Grants schema and table privileges to `authenticated`, and refines missing policies.

---

## 3. Stage 2: Authentication and RLS Design

### 3.1 Three-Stage Decoupled Dependency Chain

To resolve the order-of-execution hazard in `get_current_user` and ensure all database operations run inside the authenticated context, the authentication flow is split into three discrete dependencies:

```
[ Incoming HTTP Request ]
          │
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 1: Token Verification (Pure HTTP / Supabase Auth)      │
│ dependency: get_jwt_user                                    │
│ - Reads Authorization: Bearer <token>                       │
│ - Calls await supabase.auth.get_user(token) via anon client │
│ - Resolves verified user UUID and email                     │
│ - Zero database queries issued                              │
└─────────────────────────────────────────────────────────────┘
          │
          │ user: AuthenticatedUser (UUID)
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 2: Authenticated Database Session                     │
│ dependency: get_authenticated_db                            │
│ - Checks out db: Session from SessionLocal()                │
│ - Attaches session-level 'after_begin' listener for user_id │
│ - Automatically executes SET LOCAL on EVERY transaction:    │
│     1. SET LOCAL ROLE authenticated;                        │
│     2. SELECT set_config('request.jwt.claim.sub', :id, true)│
│     3. SELECT set_config('request.jwt.claims', :json, true) │
│ - In finally block: removes listener and calls db.close()   │
└─────────────────────────────────────────────────────────────┘
          │
          │ Authenticated Session db (Shared across request)
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 3: Profile Lookup / Creation & Route Execution        │
│ dependency: get_current_user                                │
│ - Executes db.get(Profile, user.id)                         │
│   (Guaranteed to run in authenticated context via listener) │
│ - If profile missing: creates Profile and calls db.commit() │
│ - Route handler executes business logic on the same session │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 Transaction-Scoped Claims & `auth.uid()` Mechanics

Supabase defines `auth.uid()` in PostgreSQL as:
```sql
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT
    coalesce(
      nullif(current_setting('request.jwt.claim.sub', true), ''),
      (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')
    )::uuid
$$;
```

#### Exact SQL Applied on Transaction Begin (Via Supplied Connection)
When `after_begin` fires, the listener executes raw SQL statements directly on the supplied `Connection` object (NOT `session.execute()`, which raises `InvalidRequestError` due to re-entrant connection provisioning):
```python
def set_rls_context(session: Session, transaction: Any, connection: Connection) -> None:
    connection.execute(text("SET LOCAL ROLE authenticated"))
    connection.execute(
        text("SELECT set_config('request.jwt.claim.sub', :user_id, true)"),
        {"user_id": str(user_id)},
    )
    connection.execute(
        text("SELECT set_config('request.jwt.claims', :claims_json, true)"),
        {"claims_json": json.dumps({"sub": str(user_id), "email": user_email, "role": "authenticated"})},
    )
```
- **`is_local=true`:** The third parameter `true` in `set_config` scopes the setting strictly to the current transaction (`SET LOCAL`).
- **Engine-Enforced Reversion:** When the transaction commits or rolls back, PostgreSQL **automatically resets** `role` back to the connecting role (`dcopilot_app`) and discards `request.jwt.claim.sub`.

### 3.3 Handling Repository `db.commit()` Across the Request

Existing repository functions in `backend/app/database/chats.py` call `db.commit()` internally (e.g. `create_thread`, `create_message`). 

#### How the `after_begin` Listener Solves Context Loss
1. **Transaction 1:** Application executes `profile = db.get(Profile, user_id)`.
   - SQLAlchemy begins Transaction 1 &rarr; `after_begin` fires &rarr; `SET LOCAL ROLE authenticated` & `sub = user_id`.
   - If profile does not exist: `db.add(profile); db.commit()`.
   - **`db.commit()` ends Transaction 1.** PostgreSQL reverts settings to default (`dcopilot_app`).
2. **Transaction 2:** Application proceeds to `thread = create_thread(db, user_id, title)`.
   - `db.add(thread)` followed by `db.commit()` or a query triggers SQLAlchemy to begin **Transaction 2**.
   - **`after_begin` automatically fires AGAIN on Transaction 2**, seamlessly re-executing `SET LOCAL ROLE authenticated` and `sub = user_id`.
   - RLS remains continuously active across all queries without requiring complex transaction wrapping or throwing `InvalidRequestError`!

### 3.4 Safe Listener Cleanup & Connection Pool Hygiene
In the `get_authenticated_db` dependency generator:
```python
def get_authenticated_db(
    user: AuthenticatedUser = Depends(get_jwt_user),
) -> Generator[Session, None, None]:
    db = SessionLocal()

    def set_rls_context(session: Session, transaction: Any, connection: Connection) -> None:
        connection.execute(text("SET LOCAL ROLE authenticated"))
        connection.execute(
            text("SELECT set_config('request.jwt.claim.sub', :user_id, true)"),
            {"user_id": str(user.id)},
        )
        connection.execute(
            text("SELECT set_config('request.jwt.claims', :claims, true)"),
            {"claims": json.dumps({"sub": str(user.id), "role": "authenticated"})},
        )

    event.listen(db, "after_begin", set_rls_context)
    try:
        yield db
    finally:
        event.remove(db, "after_begin", set_rls_context)
        db.close()
```
- **Zero Listener Leakage:** `event.remove` unregisters the listener from the specific `Session` instance, preventing listener accumulation on reused session objects.
- **Zero Connection Contamination:** Because all settings were applied via `SET LOCAL`, the underlying physical PostgreSQL connection returned to the pool has zero residual claims or role switches.

---

## 4. Stage 3: Migration and Policy Review

### 4.1 Audit of Existing Policies (`002_rls_policies.py`)
The existing policies in `002_rls_policies.py` enforce:
- **`profiles`:** SELECT, INSERT, UPDATE restricted to `auth.uid() = id`.
- **`chat_threads`:** SELECT, INSERT, UPDATE, DELETE restricted to `auth.uid() = user_id`.
- **`chat_messages`:** SELECT, INSERT, DELETE restricted to `EXISTS (SELECT 1 FROM chat_threads WHERE id = thread_id AND user_id = auth.uid())`.
- **`message_citations`:** SELECT, INSERT restricted to `EXISTS (SELECT 1 FROM chat_messages JOIN chat_threads ... WHERE user_id = auth.uid())`.
- **`source_documents` & `document_chunks`:** SELECT `TO authenticated USING (true)`.

### 4.2 Identified Gaps & Required Migration `003`
The audit identifies four specific gaps that must be remediated in a new Alembic migration `003_grant_authenticated_permissions.py`:

1. **Missing Table & Schema Grants:**
   Neither `001` nor `002` grants permissions to `authenticated`. `GRANT USAGE ON SCHEMA public TO authenticated` and explicit table grants for `profiles`, `chat_threads`, `chat_messages`, `message_citations`, `source_documents`, and `document_chunks` are mandatory. Blanket default privileges and blanket sequence grants are explicitly excluded.
2. **Missing `chat_messages` UPDATE Policy:**
   If streaming turns or assistant responses update message payloads (`message_json` or content), an UPDATE policy is required:
   ```sql
   CREATE POLICY "messages_update_own_thread"
   ON chat_messages FOR UPDATE
   TO authenticated
   USING (EXISTS (SELECT 1 FROM chat_threads WHERE chat_threads.id = chat_messages.thread_id AND chat_threads.user_id = auth.uid()))
   WITH CHECK (EXISTS (SELECT 1 FROM chat_threads WHERE chat_threads.id = chat_messages.thread_id AND chat_threads.user_id = auth.uid()));
   ```
3. **Missing `message_citations` DELETE Policy:**
   Direct message cleanup requires a DELETE policy:
   ```sql
   CREATE POLICY "citations_delete_own_message"
   ON message_citations FOR DELETE
   TO authenticated
   USING (EXISTS (SELECT 1 FROM chat_messages JOIN chat_threads ON chat_threads.id = chat_messages.thread_id WHERE chat_messages.id = message_citations.message_id AND chat_threads.user_id = auth.uid()));
   ```
4. **Explicit `TO authenticated` Scoping:**
   The policies in `002` omitted `TO authenticated` on `profiles`, `chat_threads`, `chat_messages`, and `message_citations` (defaulting to `PUBLIC`). Explicitly scoping them ensures clarity and prevents unauthenticated access.

---

## 5. Stage 4: Security Test Plan & Verification Matrix

Phase 5 includes a dedicated test suite verifying isolation across all 6 tables:

| Test Case | Description | Expected Engine Behavior |
|---|---|---|
| **TC-01: Thread SELECT Isolation** | User B attempts `SELECT` on User A's thread. | Engine returns `0 rows`. Query succeeds with empty set. |
| **TC-02: Thread INSERT Isolation** | User B attempts `INSERT` into `chat_threads` with `user_id = User A`. | Engine raises `PostgresError: new row violates row-level security policy for table "chat_threads"`. |
| **TC-03: Thread UPDATE Isolation** | User B attempts `UPDATE` on User A's thread title. | Engine modifies `0 rows`. |
| **TC-04: Thread DELETE Isolation** | User B attempts `DELETE` on User A's thread. | Engine deletes `0 rows`. |
| **TC-05: Message SELECT Isolation** | User B attempts `SELECT` on messages in User A's thread. | Engine returns `0 rows`. |
| **TC-06: Message INSERT Isolation** | User B attempts `INSERT` into `chat_messages` referencing User A's `thread_id`. | Engine raises `PostgresError: new row violates row-level security policy for table "chat_messages"`. |
| **TC-07: Citations Isolation** | User B attempts `SELECT` on citations belonging to User A. | Engine returns `0 rows`. |
| **TC-08: Anonymous / NULL Context** | Raw query executed with `auth.uid() = NULL`. | Returns `0 rows` for user data; full access to `source_documents` only if authenticated. |
| **TC-09: Connection Reuse Hygiene** | User A executes turn; connection returns to pool; User B executes turn on same connection. | Zero leakage of User A claims. User B queries strictly isolated. |
| **TC-10: Rollback Hygiene** | Transaction rolls back mid-operation. | Role reverts to `postgres`; claims cleared; subsequent transaction on same session re-applies cleanly. |

---

## 6. Stage 5: Corpus Ingestion and Retrieval Verification

### 6.1 Schema & Ingestion Procedure
1. Execute Alembic migrations on target database:
   ```bash
   cd backend && uv run alembic upgrade head
   ```
2. Verify table creation and index construction:
   - Check `ix_document_chunks_embedding_hnsw` on `embedding vector(1536)`.
   - Check `ix_document_chunks_search_vector` on `search_vector tsvector`.
3. Ingest canonical SEC filings (AAPL, MSFT, NVDA):
   ```bash
   cd backend && uv run ingest/ingest_corpus.py
   ```
   - Ingestion connects as `postgres` (database owner), bypassing RLS to populate `source_documents` and `document_chunks`.
4. Validate corpus totals:
   ```bash
   python -c "from app.database.session import SessionLocal; from app.database.documents import count_corpus; print(count_corpus(SessionLocal()))"
   ```
   Expected: 3 filings, ~250–350 chunks.

### 6.2 Hybrid Retrieval Verification
Execute hybrid search test verifying vector similarity + lexical FTS:
```bash
uv run pytest tests/test_retriever.py tests/test_quality_grounding.py
```
- Verify `SET LOCAL ivfflat.probes` / HNSW cosine query operates cleanly under `authenticated` role.
- Verify Reciprocal Rank Fusion (RRF) merges results correctly.

---

## 7. Stage 6: Rollback and Failure Recovery Procedures

| Failure Scenario | Immediate Detection Indicator | Safe Recovery Action |
|---|---|---|
| **Migration Failure (e.g. 003 fails)** | Alembic raises `CommandError` or SQL syntax error. | Execute `uv run alembic downgrade -1` (Safe for 003/002). **WARNING: Never downgrade 001 in production (drops all tables).** Always take a logical `pg_dump` before applying migrations. |
| **Permission Denied for Authenticated Role** | FastAPI logs `psycopg.errors.InsufficientPrivilege: permission denied for table ...`. | Re-run `GRANT USAGE ON SCHEMA public TO authenticated;` and table grants as `postgres`. |
| **RLS Policy Blocks Legitimate Write** | User profile creation or message append fails with `new row violates row-level security policy`. | Verify that `set_config('request.jwt.claim.sub', ...)` matches `user.id`. Check policy definition against `auth.uid()`. |
| **Corpus Ingestion Incomplete** | Ingestion script crashes or runs out of memory/tokens. | Ingestion is idempotent: `upsert_source_document` updates metadata; re-running `uv run ingest/ingest_corpus.py` cleans existing chunks for the filing and re-inserts cleanly. |
| **Session Pooler Connection Exhaustion** | Backend logs `OperationalError: remaining connection slots are reserved for non-replication superuser connections`. | Verify Cloud Run `max-instances=2` and SQLAlchemy `pool_size=2, max_overflow=3`. Terminate idle pooler connections from Supabase Dashboard. |

---

## 8. Summary of Files Requiring Implementation in Phase 5

1. **`backend/alembic/versions/003_grant_authenticated_permissions.py`** *(New Migration)*:
   - Grants schema usage and explicit table permissions to `authenticated`.
   - Creates dedicated `dcopilot_app` role with `NOINHERIT` and grants it membership in `authenticated`.
   - Adds missing UPDATE on `chat_messages` and DELETE on `message_citations`.
2. **`backend/app/auth/dependencies.py`** *(Code Remediation)*:
   - Split into `get_jwt_user` (pure HTTP) and `get_current_user` (profile lookup).
3. **`backend/app/database/session.py`** *(Code Remediation)*:
   - Add `get_authenticated_db` dependency with `after_begin` event listener and cleanup.
4. **`backend/app/api/threads.py`** *(Dependency Injection Update)*:
   - Update 8 route handlers to declare `db: Session = Depends(get_authenticated_db)`.
5. **`backend/tests/test_rls_isolation.py`** *(New Integration Test Suite)*:
   - Implements TC-01 through TC-10 against test database.

---

## 9. Remaining Preconditions Before Implementation

Before proceeding to live implementation or cloud resource provisioning, the following operational gates must be satisfied:

1. **Operator Architecture Sign-Off:**
   - Formal approval of the Phase 5 implementation plan, the dedicated `dcopilot_app` login role, and the decoupled 3-stage authentication flow.
2. **Supabase Project Provisioning:**
   - Manual creation of a dedicated non-production Supabase Free project in `us-east-1` (AWS Virginia).
   - Retrieval of the Supavisor Session Pooler URI on Port 5432 (IPv4).
3. **Database Application Password Generation:**
   - Generation of a strong, cryptographically random password for the `dcopilot_app` role.
   - Storage of the connection string in local environment (`.env`) for initial testing and Phase 6 Secret Manager preparation.
4. **Migration Code Review:**
   - Authoring and static review of `backend/alembic/versions/003_grant_authenticated_permissions.py`.
5. **CLI Migration Execution:**
   - Execution of Alembic migrations from CLI as `postgres` over Port 5432:
     ```bash
     cd backend && uv run alembic upgrade head
     ```
6. **Execution of Live PostgreSQL Verification Suite:**
   - Execution of integration tests `ST-01` through `ST-09` to validate empirical isolation on live PostgreSQL.

---

*Phase 5 planning complete. Zero cloud resources provisioned. Awaiting operator approval before provisioning non-production Supabase.*
