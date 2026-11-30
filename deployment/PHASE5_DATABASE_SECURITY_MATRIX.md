# Phase 5: Database Security Matrix & Policy Specification

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.2.0 (Elimination of Blanket Default Privileges, Zero-Sequence Schema Audit & Empirical Verification Partitioning)
- **Status:** Proposed Specification (Read-Only / Zero Cloud Resources Provisioned)
- **Target Database:** Supabase Free PostgreSQL 15+ via Supavisor Session Pooler (Port 5432, IPv4)

---

## 1. Database Roles & Capability Matrix

PostgreSQL roles within the Supabase architecture possess distinct capability boundaries:

| Role Name | Login Allowed | Superuser | Can Bypass RLS | Inherit | Role Membership | Purpose in Document Copilot Architecture |
|---|---|---|---|---|---|---|
| **`postgres`** | **Yes** (via password) | **Yes** | **Yes** (`BYPASSRLS`) | Yes | Database Owner | Connecting user for Alembic migrations, administrative tasks, and CLI corpus ingestion. Never used by Cloud Run web service. |
| **`dcopilot_app`** | **Yes** (via password) | **No** | **No** (`NOBYPASSRLS`) | **NO (`NOINHERIT`)** | Member of `authenticated` | Dedicated application connection identity for Cloud Run runtime (`DATABASE_URL`). Possesses 0 table privileges when idle. |
| **`authenticated`** | **No** (`NOLOGIN`) | **No** | **No** (`NOBYPASSRLS`) | Yes | None | Target role switched to via `SET LOCAL ROLE authenticated` within transactions. Enforces all RLS policies. |
| **`anon`** | **No** (`NOLOGIN`) | **No** | **No** (`NOBYPASSRLS`) | Yes | None | Public unauthenticated web visitor. Zero CRUD permissions on application tables. |
| **`authenticator`** | **Yes** (internal) | **No** | **No** | Yes | PostgREST Role | Supabase internal PostgREST gateway role. Unused by our backend (connects directly via Session Pooler). |

---

## 2. Table-by-Table Security, Privilege & Policy Matrix

Document Copilot operates exactly six application tables. The table below provides the authoritative security matrix across all six tables:

| Table Name | Owner Column / Scoping Key | RLS Enabled | Table Privileges for `authenticated` | Existing Policies (`002_rls_policies.py`) | Required Remediations / Additions (`003`) |
|---|---|---|---|---|---|
| **`profiles`** | `id` (mirrors `auth.users.id`) | **YES** | `SELECT`, `INSERT`, `UPDATE` | - `profiles_select_own` (SELECT)<br>- `profiles_insert_own` (INSERT)<br>- `profiles_update_own` (UPDATE) | - Explicit grant to `authenticated`<br>- Scope policies explicitly `TO authenticated` |
| **`chat_threads`** | `user_id` (FK &rarr; `profiles.id`) | **YES** | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | - `threads_select_own` (SELECT)<br>- `threads_insert_own` (INSERT)<br>- `threads_update_own` (UPDATE)<br>- `threads_delete_own` (DELETE) | - Explicit grant to `authenticated`<br>- Scope policies explicitly `TO authenticated` |
| **`chat_messages`** | `thread_id` (FK &rarr; `chat_threads.id`) | **YES** | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | - `messages_select_own_thread` (SELECT)<br>- `messages_insert_own_thread` (INSERT)<br>- `messages_delete_own_thread` (DELETE) | - Explicit grant to `authenticated`<br>- **ADD missing UPDATE policy** (`messages_update_own_thread`)<br>- Scope policies explicitly `TO authenticated` |
| **`message_citations`**| `message_id` (FK &rarr; `chat_messages.id`) | **YES** | `SELECT`, `INSERT`, `DELETE` | - `citations_select_own_message` (SELECT)<br>- `citations_insert_own_message` (INSERT) | - Explicit grant to `authenticated`<br>- **ADD missing DELETE policy** (`citations_delete_own_message`)<br>- Scope policies explicitly `TO authenticated` |
| **`source_documents`** | *Global Public Corpus* | **YES** | `SELECT` only (Read-Only) | - `documents_select_authenticated` (SELECT `TO authenticated USING (true)`) | - Explicit `SELECT` grant to `authenticated`<br>- Explicitly `REVOKE INSERT, UPDATE, DELETE FROM authenticated, dcopilot_app, PUBLIC` |
| **`document_chunks`** | *Global Public Corpus* | **YES** | `SELECT` only (Read-Only) | - `chunks_select_authenticated` (SELECT `TO authenticated USING (true)`) | - Explicit `SELECT` grant to `authenticated`<br>- Explicitly `REVOKE INSERT, UPDATE, DELETE FROM authenticated, dcopilot_app, PUBLIC` |

---

## 3. Detailed Policy SQL Specifications

### 3.1 `profiles` Table
- **Primary Key:** `id UUID`
- **Ownership Check:** `auth.uid() = id`
- **Exact Policy SQL:**
  ```sql
  -- SELECT
  CREATE POLICY "profiles_select_own" ON profiles
    FOR SELECT TO authenticated
    USING (auth.uid() = id);

  -- INSERT
  CREATE POLICY "profiles_insert_own" ON profiles
    FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = id);

  -- UPDATE
  CREATE POLICY "profiles_update_own" ON profiles
    FOR UPDATE TO authenticated
    USING (auth.uid() = id)
    WITH CHECK (auth.uid() = id);
  ```

### 3.2 `chat_threads` Table
- **Primary Key:** `id UUID`
- **Ownership Check:** `auth.uid() = user_id`
- **Exact Policy SQL:**
  ```sql
  -- SELECT
  CREATE POLICY "threads_select_own" ON chat_threads
    FOR SELECT TO authenticated
    USING (auth.uid() = user_id);

  -- INSERT
  CREATE POLICY "threads_insert_own" ON chat_threads
    FOR INSERT TO authenticated
    WITH CHECK (auth.uid() = user_id);

  -- UPDATE
  CREATE POLICY "threads_update_own" ON chat_threads
    FOR UPDATE TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

  -- DELETE
  CREATE POLICY "threads_delete_own" ON chat_threads
    FOR DELETE TO authenticated
    USING (auth.uid() = user_id);
  ```

### 3.3 `chat_messages` Table
- **Primary Key:** `id UUID`
- **Ownership Check:** Joined via `thread_id` to `chat_threads.user_id = auth.uid()`
- **Exact Policy SQL:**
  ```sql
  -- SELECT
  CREATE POLICY "messages_select_own_thread" ON chat_messages
    FOR SELECT TO authenticated
    USING (
      EXISTS (
        SELECT 1 FROM chat_threads
        WHERE chat_threads.id = chat_messages.thread_id
          AND chat_threads.user_id = auth.uid()
      )
    );

  -- INSERT
  CREATE POLICY "messages_insert_own_thread" ON chat_messages
    FOR INSERT TO authenticated
    WITH CHECK (
      EXISTS (
        SELECT 1 FROM chat_threads
        WHERE chat_threads.id = chat_messages.thread_id
          AND chat_threads.user_id = auth.uid()
      )
    );

  -- UPDATE (Remediated in Migration 003)
  CREATE POLICY "messages_update_own_thread" ON chat_messages
    FOR UPDATE TO authenticated
    USING (
      EXISTS (
        SELECT 1 FROM chat_threads
        WHERE chat_threads.id = chat_messages.thread_id
          AND chat_threads.user_id = auth.uid()
      )
    )
    WITH CHECK (
      EXISTS (
        SELECT 1 FROM chat_threads
        WHERE chat_threads.id = chat_messages.thread_id
          AND chat_threads.user_id = auth.uid()
      )
    );

  -- DELETE
  CREATE POLICY "messages_delete_own_thread" ON chat_messages
    FOR DELETE TO authenticated
    USING (
      EXISTS (
        SELECT 1 FROM chat_threads
        WHERE chat_threads.id = chat_messages.thread_id
          AND chat_threads.user_id = auth.uid()
      )
    );
  ```

### 3.4 `message_citations` Table
- **Primary Key:** `id UUID`
- **Ownership Check:** Joined via `message_id &rarr; chat_messages &rarr; chat_threads.user_id = auth.uid()`
- **Exact Policy SQL:**
  ```sql
  -- SELECT
  CREATE POLICY "citations_select_own_message" ON message_citations
    FOR SELECT TO authenticated
    USING (
      EXISTS (
        SELECT 1 FROM chat_messages
        JOIN chat_threads ON chat_threads.id = chat_messages.thread_id
        WHERE chat_messages.id = message_citations.message_id
          AND chat_threads.user_id = auth.uid()
      )
    );

  -- INSERT
  CREATE POLICY "citations_insert_own_message" ON message_citations
    FOR INSERT TO authenticated
    WITH CHECK (
      EXISTS (
        SELECT 1 FROM chat_messages
        JOIN chat_threads ON chat_threads.id = chat_messages.thread_id
        WHERE chat_messages.id = message_citations.message_id
          AND chat_threads.user_id = auth.uid()
      )
    );

  -- DELETE (Remediated in Migration 003)
  CREATE POLICY "citations_delete_own_message" ON message_citations
    FOR DELETE TO authenticated
    USING (
      EXISTS (
        SELECT 1 FROM chat_messages
        JOIN chat_threads ON chat_threads.id = chat_messages.thread_id
        WHERE chat_messages.id = message_citations.message_id
          AND chat_threads.user_id = auth.uid()
      )
    );
  ```

### 3.5 `source_documents` and `document_chunks` Tables
- **Ownership Check:** None (Public SEC 10-K reference corpus).
- **Security Requirement:** Read-only for all authenticated users; client writes strictly prohibited.
- **Exact Policy SQL:**
  ```sql
  -- source_documents SELECT
  CREATE POLICY "documents_select_authenticated" ON source_documents
    FOR SELECT TO authenticated
    USING (true);

  -- document_chunks SELECT
  CREATE POLICY "chunks_select_authenticated" ON document_chunks
    FOR SELECT TO authenticated
    USING (true);
  ```

---

## 4. Privilege Management & Elimination of Default Privileges (Migration `003` DDL)

To adhere strictly to least-privilege principles, **blanket default privileges are eliminated**. All table permissions must be explicitly declared for known tables. Sequence grants are omitted because the codebase audit confirmed zero sequences exist.

```sql
-- 1. Create Dedicated Application Login Role
CREATE ROLE dcopilot_app WITH
  LOGIN
  PASSWORD 'replace_with_strong_random_password'
  NOSUPERUSER
  NOCREATEDB
  NOCREATEROLE
  NOBYPASSRLS
  NOINHERIT;

-- 2. Grant Membership in authenticated role (authorizes SET LOCAL ROLE authenticated)
GRANT authenticated TO dcopilot_app;

-- 3. Schema Usage
GRANT USAGE ON SCHEMA public TO dcopilot_app;
GRANT USAGE ON SCHEMA public TO authenticated;

-- 4. Explicit Table CRUD Grants for authenticated on Application Tables
GRANT SELECT, INSERT, UPDATE ON profiles TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_threads TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_messages TO authenticated;
GRANT SELECT, INSERT, DELETE ON message_citations TO authenticated;

-- 5. Explicit Read-Only Grants on Corpus Tables
GRANT SELECT ON source_documents TO authenticated;
GRANT SELECT ON document_chunks TO authenticated;

-- 6. Explicit Write Revocation on Corpus Tables
REVOKE INSERT, UPDATE, DELETE ON source_documents FROM authenticated, dcopilot_app, PUBLIC;
REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM authenticated, dcopilot_app, PUBLIC;

-- NOTE ON SEQUENCES & DEFAULT PRIVILEGES:
-- - Schema audit of 001_initial_schema.py confirms ZERO sequences exist (all tables use UUID PKs).
--   No sequence grants are executed.
-- - Blanket ALTER DEFAULT PRIVILEGES is explicitly rejected to prevent automatic read exposure
--   of future internal, staging, or administrative tables.
```

---

## 5. Security Invariants & Empirical Verification Checklist

All invariants are categorized by verification tier:

1. **`[STATICALLY VERIFIED]` No Superuser at Runtime:** The connecting role is `dcopilot_app` (`NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`). The switched role is `authenticated` (`NOSUPERUSER`, `NOBYPASSRLS`).
2. **`[STATICALLY VERIFIED]` Token Cryptographic Verification:** Stage 1 `get_jwt_user` delegates token validation to GoTrue via `supabase.auth.get_user(token)`; unverified tokens never reach the database layer.
3. **`[STATICALLY VERIFIED]` Safe Session Event Listener:** Session listener registers `after_begin` via direct `connection.execute(text(...))` avoiding re-entrant connection provisioning.
4. **`[UNVERIFIED PENDING LIVE PG TEST]` Missing Claims Fail-Closed:** A query executed without setting `request.jwt.claim.sub` evaluates `auth.uid() = NULL` and returns zero rows on protected tables on live Supabase.
5. **`[UNVERIFIED PENDING LIVE PG TEST]` Multi-Tenant CRUD Isolation:** User B cannot read, modify, or delete records belonging to User A, even if User B knows User A's thread or message UUIDs on live Supabase.
6. **`[UNVERIFIED PENDING LIVE PG TEST]` Corpus Write Rejection:** Any `INSERT`, `UPDATE`, or `DELETE` attempted on `source_documents` or `document_chunks` by `authenticated` is rejected with `InsufficientPrivilege`.
7. **`[UNVERIFIED PENDING LIVE PG TEST]` Automatic Transaction Cleanup:** Transaction termination (`COMMIT` or `ROLLBACK`) completely clears transaction-local identity and reverts to `dcopilot_app` across pooler connection checkouts.
8. **`[UNVERIFIED PENDING LIVE PG TEST]` `RESET ROLE` Fail-Closed:** Explicit execution of `RESET ROLE;` inside an active transaction causes immediate `permission denied` on all tables due to `NOINHERIT`.

---

## 6. Remaining Preconditions Before Implementation

Before proceeding to live implementation, the following operational steps must be completed:

1. **User Sign-Off:** Review and operator approval of the tightened least-privilege matrix and test plan.
2. **Supabase Free Project Provisioning:** Provision the target project in `us-east-1` and copy the Port 5432 Session Pooler URI.
3. **Application Password Generation:** Generate a cryptographically random database password for `dcopilot_app`.
4. **Migration Script Authoring:** Create `backend/alembic/versions/003_grant_authenticated_permissions.py` embodying the explicit grants above.
5. **CLI Migration Execution:** Run `alembic upgrade head` via CLI as `postgres`.
6. **Integration Test Suite Execution:** Run test suite `ST-01` through `ST-09` to empirically validate all runtime isolation behaviors.

---

*Phase 5 Database Security Matrix complete. Zero cloud resources provisioned. Ready for operator review.*
