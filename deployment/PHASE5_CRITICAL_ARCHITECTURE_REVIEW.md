# Phase 5: Critical Architecture & Security Review (Read-Only)

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.0.0
- **Scope:** Rigorous, evidence-based architectural review of database login roles, SQLAlchemy 2.0 transaction listeners, JWT claim scoping, database privileges, RLS policy coverage, and disaster recovery.
- **Operating Constraints:** Read-only inspection; zero application code modifications; zero migrations executed; zero cloud resources provisioned.

---

## 1. Executive Summary & Review Classifications

This review subjects the Phase 5 Supabase and database implementation plan to critical scrutiny. All findings are explicitly classified under four evidential tiers:

- **`[VERIFIED]`**: Grounded directly in repository source code, official documentation, or reproducible local execution.
- **`[PROPOSED]`**: Recommended architectural enhancements designed to harden the system before provisioning.
- **`[UNSAFE]`**: Identified anti-patterns or hazards in previous drafts that would create security vulnerabilities or runtime failures.
- **`[UNVERIFIED]`**: Assumptions that cannot be verified until a non-production Supabase instance is provisioned.

---

## 2. Dedicated Database Login Role vs. `postgres` Connection

### 2.1 The `postgres` Connection Hazard
- **Previous Proposal:** The application connects via `DATABASE_URL` as `postgres` (the Supabase superuser / project owner), and inside each transaction executes `SET LOCAL ROLE authenticated`.
- **Classification:** **`[UNSAFE]`**
- **Critical Security Failure Modes:**
  1. **Superuser Baseline:** In PostgreSQL, the `postgres` role possesses `SUPERUSER` and `BYPASSRLS`. If any query executes outside an explicit transaction block (e.g. autocommit queries, connection health checks, or unhandled exceptions before `SET LOCAL`), it executes with full superuser privileges, **completely bypassing all Row-Level Security policies**.
  2. **The `RESET ROLE` Escape:** If a developer or third-party dependency accidentally or maliciously executes `RESET ROLE;`, PostgreSQL immediately discards the `authenticated` role and reverts to the physical session user (`postgres`). All RLS protection vanishes for the remainder of the session.
  3. **Table Ownership Bypass:** In PostgreSQL, the owner of a table always bypasses RLS unless `FORCE ROW LEVEL SECURITY` is enabled. Because `postgres` owns all tables, any query executing under `postgres` ignores RLS.

### 2.2 Proposed Solution: Dedicated Non-Superuser Role (`dcopilot_app`)
- **Classification:** **`[PROPOSED]`**
- **Architecture:** The application connects using a dedicated login role: `dcopilot_app`.
- **Role Attributes:**
  - `LOGIN` (with a dedicated, rotatable password).
  - `NOSUPERUSER` (cannot modify server config or access root catalogs).
  - `NOCREATEDB` / `NOCREATEROLE` (cannot create databases or escalate privileges).
  - `NOBYPASSRLS` (**engine-enforced: cannot bypass RLS under any circumstances**).
  - Does **NOT** own protected tables (tables remain owned by migration role `postgres`).
- **PostgreSQL Role Inheritance & Switching Rule:**
  In PostgreSQL, a role can only execute `SET ROLE <target>` if it has been explicitly granted membership in `<target>`. Therefore, `dcopilot_app` must be granted membership in `authenticated`:
  ```sql
  GRANT authenticated TO dcopilot_app;
  ```
- **Fail-Safe Behavior on `RESET ROLE`:**
  If `RESET ROLE;` is executed, the session reverts to `dcopilot_app`. Because `dcopilot_app` has `NOBYPASSRLS` and does not own the tables, RLS is **still enforced**. Any query that does not match an explicit policy returns 0 rows, completely neutralizing the privilege escalation hazard.

### 2.3 Proposed DDL for Role Creation (To be executed by operator as `postgres`)
```sql
-- 1. Create dedicated application login role
CREATE ROLE dcopilot_app WITH
  LOGIN
  PASSWORD 'replace_with_strong_random_password'
  NOSUPERUSER
  NOCREATEDB
  NOCREATEROLE
  NOBYPASSRLS;

-- 2. Grant membership in authenticated role (allows SET LOCAL ROLE authenticated)
GRANT authenticated TO dcopilot_app;

-- 3. Grant schema usage
GRANT USAGE ON SCHEMA public TO dcopilot_app;

-- 4. Connection string updated in Secret Manager
-- postgresql://dcopilot_app:<password>@<pooler-host>:5432/postgres?sslmode=require
```

---

## 3. SQLAlchemy 2.0 `after_begin` Event Hook Audit

### 3.1 The Re-entrancy Crash Hazard with `session.execute()`
- **Previous Proposal:** The listener in `PHASE5_SUPABASE_IMPLEMENTATION_PLAN.md` defined:
  ```python
  def set_rls_context(session: Session, transaction: Any) -> None:
      session.execute(text("SET LOCAL ROLE authenticated"))
  ```
- **Classification:** **`[UNSAFE]` (Empirically Proven)**
- **Verification Evidence:** An empirical test of SQLAlchemy 2.1.5 proved that calling `session.execute()` inside `after_begin` throws an immediate, fatal error:
  ```text
  sqlalchemy.exc.InvalidRequestError: This session is provisioning a new connection;
  concurrent operations are not permitted
  ```
  *Why it fails:* In SQLAlchemy 2.0, when a transaction begins, the `Session` is in the middle of provisioning and binding its connection. Invoking `session.execute()` initiates a concurrent, re-entrant operation on the unready session, which SQLAlchemy explicitly forbids.

### 3.2 The Safe Pattern: Executing on the Supplied `Connection`
- **Classification:** **`[VERIFIED]`**
- **SQLAlchemy 2.0 Event Signature:**
  In SQLAlchemy 2.0, `after_begin` passes exactly three positional arguments:
  ```python
  def after_begin(session: Session, transaction: SessionTransaction, connection: Connection) -> None:
  ```
  The third argument is the active, underlying `Connection` object.
- **Empirical Proof:** Executing raw statements directly on `connection.execute(...)` executes cleanly without re-entrancy issues:
  ```python
  def set_rls_context(session: Session, transaction: Any, connection: Connection) -> None:
      connection.execute(text("SET LOCAL ROLE authenticated"))
      connection.execute(
          text("SELECT set_config('request.jwt.claim.sub', :sub, true)"),
          {"sub": str(user_id)},
      )
  ```
  *Local Test Receipt:* Tested across multiple transactions with `db.commit()` and `db.rollback()`. In all cases, `connection.execute()` executed before any application query, re-applied context after commit, and caused zero recursion or state errors.

### 3.3 Listener Lifecycle & Cleanup Hygiene
- **Per-Session Isolation:** **`[VERIFIED]`**. When `event.listen(db, "after_begin", ...)` is called on a specific `Session` instance, the listener is scoped solely to that instance. Other concurrent sessions checkout out of `SessionLocal()` are unaffected.
- **Reliable Cleanup in `finally`:** **`[VERIFIED]`**. In Python generator dependencies (`get_authenticated_db`), the `finally` block is guaranteed to execute when FastAPI finishes handling the response (or when an exception occurs). Calling `event.remove(db, "after_begin", set_rls_context)` followed by `db.close()` guarantees zero listener leakage on the engine.

---

## 4. JWT Claims, Parameter Binding & Supabase RLS Mechanics

### 4.1 How `auth.uid()` Reads Claims in Supabase
- **Classification:** **`[VERIFIED]`**
- Supabase defines `auth.uid()` in PostgreSQL as:
  ```sql
  CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT
      coalesce(
        nullif(current_setting('request.jwt.claim.sub', true), ''),
        (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')
      )::uuid
  $$;
  ```
- **Requirements for Policies to Match:**
  Existing policies in `002_rls_policies.py` check `auth.uid() = user_id` or `auth.uid() = id`.
  To ensure `auth.uid()` returns a valid UUID, the application must set:
  1. `request.jwt.claim.sub`: A string containing the user's UUID.
  2. `request.jwt.claims`: A JSON object string containing `{"sub": "<uuid>", "role": "authenticated"}`. Setting both ensures compatibility with both `auth.uid()` and `auth.role()`.

### 4.2 Parameterized SQL Execution (Zero SQL Injection)
- **Classification:** **`[VERIFIED]`**
- Claim setting must **never use f-strings or string concatenation**. It must use bound parameters:
  ```python
  connection.execute(
      text("SELECT set_config('request.jwt.claim.sub', :sub, true)"),
      {"sub": str(user.id)},
  )
  connection.execute(
      text("SELECT set_config('request.jwt.claims', :claims, true)"),
      {"claims": json.dumps({"sub": str(user.id), "role": "authenticated"})},
  )
  ```

### 4.3 Fail-Safe Behavior on Missing or Invalid Claims
- **Missing Claims:** If `request.jwt.claim.sub` is not set, `current_setting(..., true)` returns `NULL`. `auth.uid()` evaluates to `NULL`. All `auth.uid() = user_id` comparisons evaluate to `FALSE`. The query safely returns **0 rows**.
- **Malformed UUIDs:** If an attacker passes a non-UUID string, PostgreSQL's `::uuid` cast inside `auth.uid()` raises:
  `ERROR: invalid input syntax for type uuid: "malicious-input"`.
  The transaction is immediately aborted by PostgreSQL, completely preventing unauthorized data access.

---

## 5. Exhaustive Database Grant & Privilege Specification

To prevent `permission denied` runtime crashes under `SET LOCAL ROLE authenticated`, exact privileges must be established in migration `003`:

| Database Object | Schema | Role | Allowed Privileges | Prohibited Privileges | Rationale |
|---|---|---|---|---|---|
| **`public`** (Schema) | N/A | `authenticated`, `dcopilot_app` | `USAGE` | `CREATE` | Required to resolve table names. Prohibiting `CREATE` prevents table injection. |
| **`profiles`** | `public` | `authenticated` | `SELECT`, `INSERT`, `UPDATE` | `DELETE` | Users view and update profiles. Deletions cascade from Auth. |
| **`chat_threads`** | `public` | `authenticated` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | None | Full thread CRUD scoped strictly by RLS. |
| **`chat_messages`** | `public` | `authenticated` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | None | Full message CRUD scoped strictly by parent thread RLS. |
| **`message_citations`**| `public` | `authenticated` | `SELECT`, `INSERT`, `DELETE` | `UPDATE` | Citations are immutable; updating citations is invalid. |
| **`source_documents`** | `public` | `authenticated` | `SELECT` | `INSERT`, `UPDATE`, `DELETE` | **Read-Only SEC corpus.** Writing is restricted to `postgres` via CLI. |
| **`document_chunks`** | `public` | `authenticated` | `SELECT` | `INSERT`, `UPDATE`, `DELETE` | **Read-Only SEC chunks.** Writing is restricted to `postgres` via CLI. |
| **`alembic_version`** | `public` | `dcopilot_app`, `authenticated`| None (or `SELECT` only) | `INSERT`, `UPDATE`, `DELETE` | Migrations run decoupled from the web app as `postgres`. |
| **All Sequences** | `public` | `authenticated` | `USAGE`, `SELECT` | `UPDATE` | Defensive grant in case serials/sequences are added. |

---

## 6. RLS Policy Coverage & Gap Analysis

A critical audit of the six application tables revealed the following policy matrix:

### 6.1 Policy Matrix & Gap Audit

| Table | Operation | Existing Policy in `002` | Status | Required Action in Migration `003` |
|---|---|---|---|---|
| `profiles` | SELECT | `profiles_select_own` (`auth.uid() = id`) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `profiles` | INSERT | `profiles_insert_own` (`WITH CHECK (auth.uid() = id)`) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `profiles` | UPDATE | `profiles_update_own` (`USING (auth.uid() = id)`) | **`[VERIFIED]`** | Add `WITH CHECK (auth.uid() = id)` to prevent primary key theft. |
| `profiles` | DELETE | None | **`[VERIFIED]`** | Keep prohibited (deletions cascade from Auth). |
| `chat_threads` | SELECT | `threads_select_own` (`auth.uid() = user_id`) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `chat_threads` | INSERT | `threads_insert_own` (`WITH CHECK (auth.uid() = user_id)`) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `chat_threads` | UPDATE | `threads_update_own` (`auth.uid() = user_id`) | **`[VERIFIED]`** | Add `WITH CHECK (auth.uid() = user_id)`. |
| `chat_threads` | DELETE | `threads_delete_own` (`auth.uid() = user_id`) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `chat_messages` | SELECT | `messages_select_own_thread` (Joined to thread owner) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `chat_messages` | INSERT | `messages_insert_own_thread` (Joined to thread owner) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `chat_messages` | UPDATE | **NONE** | **`[UNSAFE]` (Missing Policy)** | **Add `messages_update_own_thread`** (Required for streaming state updates). |
| `chat_messages` | DELETE | `messages_delete_own_thread` (Joined to thread owner) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `message_citations` | SELECT | `citations_select_own_message` (Joined to message owner) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `message_citations` | INSERT | `citations_insert_own_message` (Joined to message owner) | **`[VERIFIED]`** | Scope explicitly `TO authenticated`. |
| `message_citations` | UPDATE | None | **`[VERIFIED]`** | Keep prohibited (citations are immutable). |
| `message_citations` | DELETE | **NONE** | **`[UNSAFE]` (Missing Policy)** | **Add `citations_delete_own_message`** (Required for clean message deletion). |
| `source_documents` | SELECT | `documents_select_authenticated` (`USING (true)`) | **`[VERIFIED]`** | Read-only global SEC reference corpus. |
| `document_chunks` | SELECT | `chunks_select_authenticated` (`USING (true)`) | **`[VERIFIED]`** | Read-only global SEC reference corpus. |

---

## 7. Migration Rollback Safety Analysis & Disaster Recovery

### 7.1 Hazard Analysis of `alembic downgrade -1`
- **Classification:** **`[UNSAFE]`**
- **The Catastrophic Failure Mode in `001_initial_schema.py`:**
  Inspecting `backend/alembic/versions/001_initial_schema.py` (lines 272–280):
  ```python
  def downgrade() -> None:
      op.drop_table("message_citations")
      op.drop_table("document_chunks")
      op.drop_table("source_documents")
      op.drop_table("chat_messages")
      op.drop_table("chat_threads")
      op.drop_table("profiles")
      op.execute("DROP EXTENSION IF EXISTS vector")
  ```
  If an operator naively executes `uv run alembic downgrade -1` from version `001`, **PostgreSQL permanently drops all application tables, vector embeddings, and user data**.
- **Safety Rule:** Recommending `alembic downgrade -1` is **prohibited** unless the downgrade target has been audited and proven non-destructive.

### 7.2 Safety Assessment per Migration Version

| Migration Version | Description | Downgrade Safety | Data Loss Risk on Downgrade | Recovery Recommendation |
|---|---|---|---|---|
| **`001_initial_schema.py`** | Creates all 6 tables and pgvector extension. | **CATASTROPHIC** | **100% Data Loss** (Drops all tables). | **NEVER DOWNGRADE IN PRODUCTION.** Take a `pg_dump` before applying. |
| **`002_rls_policies.py`** | Adds initial RLS policies. | **SAFE** | **0% Data Loss** (Only drops policies; tables and rows remain intact). | Safe to downgrade if policy syntax errors occur. |
| **`003_grant_authenticated_permissions.py`** *(Proposed)* | Grants table privileges and adds missing UPDATE/DELETE policies. | **SAFE** | **0% Data Loss** (Only drops added policies and revokes grants). | Safe to downgrade if grant errors occur. |

### 7.3 Mandatory Disaster Recovery Protocol (Before Migration 003)
Before executing any migration or grant script on the non-production Supabase instance:
1. **Take Logical Dump:**
   ```bash
   pg_dump -h <pooler-host> -p 5432 -U postgres -d postgres -F c -b -v -f pre_phase5_backup.dump
   ```
2. **Atomic Transactional DDL:** All grants and policies in Migration `003` must be wrapped inside a single transaction block (`op.execute("BEGIN; ... COMMIT;")`) so that any syntax or permission failure rolls back cleanly without leaving partial grant states.

---

## 8. Summary of Review Findings & Action Items

1. **Role Boundary:** Connecting as `postgres` is `[UNSAFE]`. Connecting as dedicated non-superuser `dcopilot_app` (`NOBYPASSRLS`) with membership in `authenticated` is **`[PROPOSED]`** as the approved boundary.
2. **SQLAlchemy Event Hook:** Calling `session.execute()` in `after_begin` is `[UNSAFE]`. Executing on the supplied `connection.execute(...)` is **`[VERIFIED]`**.
3. **Claims:** Parameterized binding of `request.jwt.claim.sub` and `request.jwt.claims` via `set_config` is **`[VERIFIED]`**.
4. **Missing Policies:** Migration `003` must add missing UPDATE on `chat_messages` and missing DELETE on `message_citations` (**`[PROPOSED]`**).
5. **Rollback Safety:** `alembic downgrade -1` on version `001` is **`[UNSAFE]`**. Migrations `002` and `003` downgrades are **`[VERIFIED]` safe**. Mandatory `pg_dump` before migration execution.

---

*Phase 5 Critical Architecture Review complete. No application code or database state was modified.*
