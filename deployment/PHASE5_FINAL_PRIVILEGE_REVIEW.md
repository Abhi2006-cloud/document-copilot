# Phase 5: Final Database Privilege and RLS Review

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.2.0 (Authoritative Privilege, Role Semantics, Claim Injection & Empirical Classification Review)
- **Status:** Architecture Review Complete (Read-Only / Zero Cloud Resources Provisioned)
- **Target Database:** Supabase Free PostgreSQL 15+ via Supavisor Session Pooler (Port 5432, IPv4)

---

## 1. Executive Summary & Verification Classifications

This review establishes the definitive database privilege model, role inheritance posture, RLS policy coverage, claim population mechanics, and extended test matrix for Document Copilot's Phase 5 deployment.

To maintain strict scientific and operational integrity, all assertions throughout this document are classified under the following evidential tiers:

- **`[STATICALLY VERIFIED]`**: Grounded in repository source code, AST inspection, Alembic migration DDL, or local unit test execution.
- **`[PROPOSED]`**: Recommended architectural design and SQL specifications prior to provisioning.
- **`[UNSAFE]`**: Identified anti-patterns in earlier planning drafts that violate least-privilege, introduce data-leakage vectors, or create administrative table exposure.
- **`[UNVERIFIED PENDING LIVE PG TEST]`**: Multi-tenant runtime isolation, `RESET ROLE` fail-closed mechanics, `NOINHERIT` role switching under Supavisor, connection pooler state hygiene, and corpus write revocation that cannot be verified without live PostgreSQL execution on Supabase.

---

## 2. Elimination of Blanket Default Privileges & Narrowed Sequence Grants

### 2.1 The Blanket `ALTER DEFAULT PRIVILEGES` Hazard
- **Previous Proposal:**
  ```sql
  ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;
  -- or
  ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT ON TABLES TO authenticated;
  ```
- **Classification:** **`[UNSAFE]`**
- **Critical Flaws Identified:**
  1. **Exposure of Future Internal, Staging, and Administrative Tables:** If blanket `SELECT` (or CRUD) default privileges are granted on schema `public`, any table created in the future by `postgres` automatically inherits read access for `authenticated` users. If future migrations or maintenance jobs create internal audit logs, temporary staging tables (e.g. `source_filings_raw`, `bulk_upload_staging`), API token caches, or administrative telemetry tables in `public`, all web clients running as `authenticated` would immediately gain read visibility into those objects.
  2. **Direct Conflict with Read-Only Corpus Requirement:** A blanket default privilege granting write permissions would compromise future reference tables, violating corpus immutability.
  3. **Role-Scoping Ambiguity in PostgreSQL:** In PostgreSQL, `ALTER DEFAULT PRIVILEGES` applies only to objects created by the specific target role declared in `FOR ROLE <role>` (or the current role if omitted). Tables created by other roles (e.g. `supabase_admin`) would not receive the grants, creating inconsistent and fragile security boundaries.
  4. **Production Best Practice:** Database security engineering dictates that privileges must be explicitly granted per table in version-controlled migration scripts, rather than relying on silent default privileges.

### 2.2 Mandated Strategy: Explicit Table Grants Only
- **Classification:** **`[PROPOSED]`**
- **Decision:** Blanket `ALTER DEFAULT PRIVILEGES ... GRANT SELECT/ALL ON TABLES` is **completely eliminated**.
- **Implementation:** Every migration script must explicitly declare table grants for the exact objects it creates:
  ```sql
  -- Explicit CRUD on user application tables
  GRANT SELECT, INSERT, UPDATE ON profiles TO authenticated;
  GRANT SELECT, INSERT, UPDATE, DELETE ON chat_threads TO authenticated;
  GRANT SELECT, INSERT, UPDATE, DELETE ON chat_messages TO authenticated;
  GRANT SELECT, INSERT, DELETE ON message_citations TO authenticated;

  -- Explicit Read-Only on SEC corpus tables
  GRANT SELECT ON source_documents TO authenticated;
  GRANT SELECT ON document_chunks TO authenticated;

  -- Explicit Write Revocation on SEC corpus tables
  REVOKE INSERT, UPDATE, DELETE ON source_documents FROM authenticated, dcopilot_app, PUBLIC;
  REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM authenticated, dcopilot_app, PUBLIC;
  ```

### 2.3 Narrow Sequence Permissions: Schema Audit Findings
- **Audit Target:** `backend/alembic/versions/001_initial_schema.py` and `backend/app/database/models.py`.
- **Classification:** **`[STATICALLY VERIFIED]`**
- **Schema Analysis:**
  - `profiles`: Primary key `id UUID` (mirrors Supabase `auth.users.id`).
  - `chat_threads`: Primary key `id UUID` (`default=uuid.uuid4`).
  - `chat_messages`: Primary key `id UUID` (`default=uuid.uuid4`).
  - `message_citations`: Primary key `id UUID` (`default=uuid.uuid4`).
  - `source_documents`: Primary key `id UUID` (`default=uuid.uuid4`).
  - `document_chunks`: Primary key `id UUID` (`default=uuid.uuid4`).
  - All integer columns (`position`, `chunk_index`, `citation_index`) are computed and populated directly by Python application logic, **not** by PostgreSQL `SERIAL`, `BIGSERIAL`, or database sequences.
- **Finding:** **Zero sequences currently exist in Document Copilot's database schema.**
- **Decision:** Blanket sequence grants (`GRANT ... ON ALL SEQUENCES`) and sequence default privileges are **completely removed**. No sequence grants are required for Phase 5. If a future migration introduces a sequence, an explicit `GRANT USAGE, SELECT ON SEQUENCE <seq_name> TO authenticated;` must be added directly within that specific migration script.

---

## 3. PostgreSQL Role Membership Semantics & `NOINHERIT` Mechanics

### 3.1 Target PostgreSQL Version Semantics (PG 15+ / PG 16)
- Supabase Free Tier currently provisions PostgreSQL 15.x or 16.x.
- In PostgreSQL 15 and 16, role inheritance and role membership operate under standard SQL specification rules:
  1. **`NOINHERIT` Attribute:** Prevents a role from automatically assuming the privileges of roles granted to it during normal session operations.
  2. **`SET ROLE` Capability:** Official PostgreSQL documentation (PostgreSQL 15/16 Chapter 21: *Role Membership*) states:
     > *"A role with the NOINHERIT attribute does not have the privileges of roles of which it is a member until it does a SET ROLE to that role."*
  3. In PostgreSQL 16, role membership grants include `WITH SET TRUE` by default, explicitly authorizing the grantee to execute `SET ROLE`.
- **Classification:** **`[STATICALLY VERIFIED - OFFICIAL POSTGRESQL SPECIFICATION]`**

### 3.2 Role Switching & Fail-Closed Posture for `dcopilot_app`
- **Application Login Role:**
  ```sql
  CREATE ROLE dcopilot_app WITH
    LOGIN
    PASSWORD 'strong_random_password'
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOBYPASSRLS
    NOINHERIT;

  GRANT authenticated TO dcopilot_app;
  GRANT USAGE ON SCHEMA public TO dcopilot_app;
  ```
- **Engine Behavior:**
  - When `dcopilot_app` connects, its active identity is `dcopilot_app`. Because it has `NOINHERIT` and no table grants, it **cannot read or write any table** in schema `public`.
  - Because `dcopilot_app` is a member of `authenticated`, it possesses the authority to execute:
    ```sql
    SET LOCAL ROLE authenticated;
    ```
    This switches the transaction's current authorization identity to `authenticated`.
  - If application code or SQL injection accidentally triggers `RESET ROLE;`, the active identity reverts to `dcopilot_app`. Because `dcopilot_app` has `NOINHERIT` and zero table permissions, subsequent queries fail closed with `ERROR: permission denied for table ...`.
  - **Zero Data Leakage:** Even if `RESET ROLE` occurs, the connection cannot read or modify any rows.

### 3.3 Separation of Documented Behavior vs. Live Supabase Testing
- **Documented Engine Behavior `[STATICALLY VERIFIED]`:**
  - Standard PostgreSQL guarantees `NOINHERIT`, `SET ROLE`, and transaction-scoped revert via `SET LOCAL`.
- **Behaviors Requiring Live Supabase Testing `[UNVERIFIED PENDING LIVE PG TEST]`:**
  - Supavisor Connection Pooler (Port 5432, Session Mode) passing through `SET LOCAL ROLE authenticated` without pooling side effects.
  - Interaction with Supabase platform-managed schemas (`auth`, `storage`, `graphql_public`).
  - Re-authentication and transaction isolation under high concurrency through Supavisor.

---

## 4. Supabase JWT Claim Population & `auth.uid()` Mechanics

### 4.1 Supabase `auth.uid()` Engine Implementation
- **Classification:** **`[STATICALLY VERIFIED - SUPABASE AUTH EXTENSION]`**
- In Supabase PostgreSQL, `auth.uid()` is implemented as:
  ```sql
  CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT coalesce(
      nullif(current_setting('request.jwt.claim.sub', true), ''),
      (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')
    )::uuid
  $$;
  ```
- **Claim Resolution Logic:**
  1. Engine checks `current_setting('request.jwt.claim.sub', true)`.
  2. If null or empty, engine falls back to `(current_setting('request.jwt.claims', true)::jsonb ->> 'sub')::uuid`.
  3. Other Supabase auth helper functions (e.g. `auth.jwt()`, `auth.role()`) directly inspect `request.jwt.claims`.
- **Requirement:** The application **must set both** `request.jwt.claim.sub` and `request.jwt.claims` to ensure full compatibility with `auth.uid()` and any secondary Supabase auth utilities.

### 4.2 Cryptographically Verified Claim Population Flow
- Claims injected into PostgreSQL are **never sourced from unverified HTTP headers**.
- **Population Flow:**
  ```
  Incoming Request [Authorization: Bearer <token>]
              │
              ▼
  Stage 1: FastAPI Dependency `get_jwt_user`
  ├── Extracts Bearer token from HTTP Header
  ├── Calls `await supabase.auth.get_user(token)` via anon client
  ├── GoTrue API validates JWT signature, expiry, and issuer
  └── Returns cryptographically verified `User(id=UUID, email=str)`
              │
              ▼
  Stage 2: FastAPI Dependency `get_authenticated_db`
  ├── Checks out `Session` from `SessionLocal()`
  ├── Attaches `after_begin` listener binding verified `user.id` & `user.email`
  └── On transaction begin, listener executes via supplied `Connection`:
        SET LOCAL ROLE authenticated;
        SELECT set_config('request.jwt.claim.sub', :user_id, true);
        SELECT set_config('request.jwt.claims', :claims_json, true);
  ```
- **Security Guarantee:** Only tokens validated by Supabase Auth (GoTrue) can establish `request.jwt.claim.sub`. Forged or missing tokens are rejected at the HTTP boundary with `401 Unauthorized` before any database connection is acquired.

---

## 5. Authoritative Database Permission Matrix

Explicit permissions required across operational contexts (Zero Sequence Grants):

| Database Object | Schema | Runtime Role (`authenticated`) | Runtime Login (`dcopilot_app`) | Migration Role (`postgres`) | Ingestion Context (`postgres` CLI) |
|---|---|---|---|---|---|
| **`public`** (Schema) | N/A | `USAGE` | `USAGE` | `ALL` (Owner) | `USAGE` |
| **`profiles`** | `public` | `SELECT`, `INSERT`, `UPDATE` | None | `ALL` (Owner) | None |
| **`chat_threads`** | `public` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | None | `ALL` (Owner) | None |
| **`chat_messages`** | `public` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | None | `ALL` (Owner) | None |
| **`message_citations`**| `public` | `SELECT`, `INSERT`, `DELETE` | None | `ALL` (Owner) | None |
| **`source_documents`** | `public` | `SELECT` (Read-Only) | None | `ALL` (Owner) | `SELECT`, `INSERT`, `UPDATE` |
| **`document_chunks`** | `public` | `SELECT` (Read-Only) | None | `ALL` (Owner) | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| **`alembic_version`** | `public` | None | None | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | None |
| **Sequences** | `public` | None (0 exist) | None | None | None |

---

## 6. RLS Policy Audit & Multi-Tenant Security Verification

### 6.1 Policy Specification Summary
- All six application tables enforce RLS (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY`).
- `profiles`: Scoped to `auth.uid() = id`.
- `chat_threads`: Scoped to `auth.uid() = user_id`.
- `chat_messages`: Scoped to `EXISTS (SELECT 1 FROM chat_threads WHERE id = thread_id AND user_id = auth.uid())`.
- `message_citations`: Scoped via `chat_messages` join to `chat_threads.user_id = auth.uid()`.
- `source_documents` & `document_chunks`: `SELECT` allowed `TO authenticated USING (true)`; client writes revoked.

### 6.2 Verification Status Separation
To maintain rigorous standards, static policy design is distinguished from live runtime verification:

1. **Static Policy Inspection `[STATICALLY VERIFIED]`:**
   - Source code review of `backend/alembic/versions/002_rls_policies.py` and proposed `003` confirms that every user-owned table has explicit ownership filters linked to `auth.uid()`.
   - Local unit tests verify that token extraction and claim preparation pass validated user UUIDs.
2. **Multi-Tenant Runtime Isolation `[UNVERIFIED PENDING LIVE PG TEST]`:**
   - Must be empirically tested on live Supabase PostgreSQL:
     - User B querying User A's thread returns 0 rows.
     - User B inserting a message into User A's thread raises `violates row-level security policy`.
     - User B attempting to delete User A's citations affects 0 rows.
3. **`RESET ROLE` Fail-Closed Behavior `[UNVERIFIED PENDING LIVE PG TEST]`:**
   - Must be empirically verified on live Supabase PostgreSQL that issuing `RESET ROLE` inside an active transaction causes immediate `permission denied` on application tables.
4. **`NOINHERIT` and `SET ROLE` Semantics `[UNVERIFIED PENDING LIVE PG TEST]`:**
   - Must be empirically verified on live Supabase PostgreSQL that `dcopilot_app` connects without passive table access and cleanly switches identity to `authenticated`.
5. **Connection Pool Reuse Hygiene `[UNVERIFIED PENDING LIVE PG TEST]`:**
   - Must be empirically verified that sequential requests from User A and User B sharing a single pooled connection through Supavisor exhibit zero context leakage.
6. **SEC Corpus Write Protection `[UNVERIFIED PENDING LIVE PG TEST]`:**
   - Must be empirically verified that executing `INSERT`, `UPDATE`, or `DELETE` on `source_documents` or `document_chunks` as `authenticated` raises `psycopg.errors.InsufficientPrivilege`.

---

## 7. Extended Test Matrix (Local vs. Supabase PostgreSQL)

| Test Case | Scope & Target | Target Environment | Verification Method | Status |
|---|---|---|---|---|
| **LT-01: Pure JWT Validation** | `get_jwt_user` extracts UUID/email via anon client with zero DB access. | Local Environment | Pytest unit test with mocked GoTrue client. | `[STATICALLY VERIFIED]` |
| **LT-02: Listener Registration** | `event.listen` / `event.remove` on `Session` attaches and detaches cleanly. | Local Environment | Pytest unit test on SQLite in-memory engine. | `[STATICALLY VERIFIED]` |
| **LT-03: Dependency Caching** | FastAPI caches `get_authenticated_db` injecting identical Session into route. | Local Environment | FastAPI TestClient dependency resolution test. | `[STATICALLY VERIFIED]` |
| **ST-01: Effective Role Verification** | Connect as `dcopilot_app`; verify role is `dcopilot_app` and `NOINHERIT` blocks table access before `SET ROLE`. | Supabase PostgreSQL | Direct SQL inspection (`SELECT current_user, session_user`). | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-02: `RESET ROLE` Fail-Closed** | Execute `RESET ROLE;` inside transaction; verify queries fail closed with `permission denied`. | Supabase PostgreSQL | Integration test asserting `InsufficientPrivilege`. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-03: Missing Claims Fail-Closed** | Connect without setting `request.jwt.claim.sub`; verify 0 rows on all protected tables. | Supabase PostgreSQL | Integration query asserting `len(result) == 0`. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-04: Malformed UUID Safety** | Pass invalid string as sub claim; verify PostgreSQL transaction aborts without leakage. | Supabase PostgreSQL | Integration test asserting `DataError: invalid input syntax for type uuid`. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-05: Multi-Tenant CRUD Isolation** | User A vs User B on threads, messages, citations (SELECT, INSERT, UPDATE, DELETE). | Supabase PostgreSQL | End-to-end integration test asserting zero cross-user visibility/modification. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-06: SEC Corpus Immutability** | Attempt INSERT/UPDATE/DELETE on `source_documents` and `document_chunks` as `authenticated`. | Supabase PostgreSQL | Integration test asserting `InsufficientPrivilege`. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-07: Context Persistence across Commit**| Execute repository function calling `db.commit()`; verify context persists for subsequent queries. | Supabase PostgreSQL | Multi-step integration test inserting thread & messages sequentially. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-08: Rollback Cleanliness** | Rollback transaction mid-turn; verify session is pristine and subsequent transaction succeeds. | Supabase PostgreSQL | Integration test verifying rollback leaves zero dirty GUCs. | `[UNVERIFIED PENDING LIVE PG TEST]` |
| **ST-09: Connection Pool Reuse Hygiene** | User A checks out connection, returns to pool; User B checks out same connection. | Supabase PostgreSQL | Test asserting User B sees zero User A claims or records. | `[UNVERIFIED PENDING LIVE PG TEST]` |

---

## 8. Remaining Preconditions Before Implementation

Before beginning live implementation or applying migrations, the following preconditions must be fulfilled:

1. **User / Operator Approval:**
   - Formal sign-off on the Phase 5 architecture, the dedicated `dcopilot_app` login role, and the decoupled 3-stage authentication flow.
2. **Supabase Project Provisioning:**
   - Provision a dedicated non-production Supabase Free project in `us-east-1` (AWS Virginia).
   - Retrieve the Supavisor Session Pooler URI on Port 5432 (IPv4).
3. **Database Login Role Secret Generation:**
   - Generate a cryptographically strong, random password for `dcopilot_app`.
   - Store credentials securely (to be added to GCP Secret Manager in Phase 6; local `.env` during Phase 5 testing).
4. **Migration Script Review:**
   - Review the proposed Alembic migration script `backend/alembic/versions/003_grant_authenticated_permissions.py` implementing the explicit table grants, missing policies, and role grants.
5. **CLI Migration Execution:**
   - Execute migrations via Alembic connecting as `postgres` over Port 5432:
     ```bash
     cd backend && uv run alembic upgrade head
     ```
6. **Execution of Live PostgreSQL Test Suite:**
   - Execute integration tests `ST-01` through `ST-09` against the live Supabase instance to convert all `[UNVERIFIED PENDING LIVE PG TEST]` claims into verified operational results.

---

*Phase 5 Final Database Privilege and RLS Review complete. Zero cloud resources provisioned. Ready for operator review.*
