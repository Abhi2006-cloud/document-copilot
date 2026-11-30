# Technical Design: Transaction-Scoped Row-Level Security (Option B)

- **Document Version:** 2.2.0 (Dependency Graph Audit & SQLAlchemy Event Listener Proof of Concept)
- **Status:** Proposed & Architecturally Reviewed (Implementation Deferred to Phase 5)
- **Target Environment:** Supabase Free PostgreSQL 15+ via Supavisor Session Pooler (Port 5432, Session Mode over IPv4)

---

## 1. Executive Summary & Principles

This document provides the definitive technical architecture for **Option B: Engine-Enforced PostgreSQL Row-Level Security (RLS)** as a defense-in-depth safety net beneath Document Copilot's verified application-level ownership checks.

### Core Architectural Principles:
1. **Verified User Identity First:** The Supabase JWT must be validated, and the verified user UUID established, **before** any database transaction is opened or query is issued.
2. **Context Before First Protected Query:** The authenticated database context (`SET LOCAL ROLE authenticated`, `SET LOCAL request.jwt.claim.sub`) must be established **before** the very first query against any protected table (including the `profiles` table lookup and creation).
3. **Dependency Caching & Transaction Hygiene:** FastAPI dependencies must share a single SQLAlchemy `Session` instance per request without triggering nested transaction errors (`InvalidRequestError`) or losing transaction-scoped `SET LOCAL` parameters across repository `db.commit()` calls.
4. **No Heavy Pool Hooks:** Because `SET LOCAL` is transaction-scoped by PostgreSQL engine design, parameters automatically revert on transaction termination (`COMMIT` or `ROLLBACK`). Invasive `RESET ALL` or `DISCARD TEMP` connection-pool event hooks are avoided.
5. **Defense-in-Depth:** Application-level ownership checks (`where(ChatThread.user_id == user_id)`) remain the primary defense layer. PostgreSQL RLS acts as the secondary engine barrier.

---

## 2. Critical Flow Review: Existing Authentication & Database Dependency Chain

### 2.1 Code Audit of Existing Codebase
A comprehensive audit of `backend/app/auth/dependencies.py`, `backend/app/database/session.py`, `backend/app/api/threads.py`, `backend/app/chat/orchestrator.py`, and `backend/app/database/chats.py` revealed key structural behaviors:

1. **The Order-of-Execution Hazard in `get_current_user`:**
   In `backend/app/auth/dependencies.py`:
   ```python
   async def get_current_user(
       credentials: HTTPAuthorizationCredentials | None = Depends(security),
       db: Session = Depends(get_db),
   ) -> AuthenticatedUser:
       ...
       response = await supabase.auth.get_user(token)
       user_id = uuid.UUID(response.user.id)
       email = response.user.email or ""

       # CRITICAL FINDING: Protected table query happens INSIDE auth dependency
       profile = db.get(Profile, user_id)
       if profile is None:
           profile = Profile(id=user_id, email=email)
           db.add(profile)
           db.commit()

       return AuthenticatedUser(id=user_id, email=email)
   ```
   **Hazard Identified:** The `profiles` table has RLS policies:
   - `ON profiles FOR SELECT USING (auth.uid() = id)`
   - `ON profiles FOR INSERT WITH CHECK (auth.uid() = id)`
   If `db.get(Profile, user_id)` runs on a raw session without `SET LOCAL request.jwt.claim.sub = :user_id`, `auth.uid()` evaluates to `NULL`. Consequently, `db.get(Profile, user_id)` returns `None` even if the profile exists, and the subsequent `db.add(profile); db.commit()` fails with an RLS policy violation error!

2. **The Repository `db.commit()` vs. `SET LOCAL` Interaction:**
   In `backend/app/database/chats.py`:
   - `create_thread`: calls `db.commit()`
   - `update_thread_title`: calls `db.commit()`
   - `delete_thread`: calls `db.commit()`
   - `create_message`: calls `db.commit()`
   - `create_citations`: calls `db.commit()`
   **Hazard Identified:** In PostgreSQL, all `SET LOCAL` settings are transaction-scoped and **automatically revert upon `COMMIT`**! If `SET LOCAL ROLE authenticated` is applied only once at the beginning of a request, the first `db.commit()` (e.g. creating a thread or user message) terminates that transaction, reverting PostgreSQL back to session default (`postgres`) with `auth.uid() = NULL`.
   Furthermore, wrapping the entire route in `with db.begin():` causes SQLAlchemy 2.0 to throw:
   `InvalidRequestError: Can't call commit() on Session in the middle of an explicit transaction block`.

---

## 3. Revised Dependency Architecture & Transaction Management

To solve both hazards cleanly without breaking existing repository patterns, the dependency flow is structured into three discrete, ordered stages using FastAPI's dependency injection caching.

### 3.1 Three-Stage Dependency Architecture

```
[ Incoming HTTP Request ]
          │
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 1: Token Verification (Pure HTTP / Supabase Auth)      │
│ dependency: get_jwt_user                                    │
│ - Validates Bearer token via supabase.auth.get_user(token)  │
│ - Extracts verified user UUID and email                     │
│ - Performs ZERO database calls                              │
└─────────────────────────────────────────────────────────────┘
          │
          │ Verified AuthenticatedUser (UUID) established
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 2: Authenticated Database Session                     │
│ dependency: get_authenticated_db                            │
│ - Checks out db: Session from SessionLocal()                │
│ - Attaches session-level 'after_begin' listener             │
│ - Automatically executes SET LOCAL on EVERY transaction:    │
│     * SET LOCAL ROLE authenticated;                         │
│     * SET LOCAL request.jwt.claim.sub = :user_id;           │
│     * SET LOCAL request.jwt.claims = :claims_json;          │
└─────────────────────────────────────────────────────────────┘
          │
          │ Authenticated Session (Shared across request)
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Stage 3: Profile Verification & Route Handler Execution     │
│ dependency: get_current_user / route handler                │
│ - Executes profile = db.get(Profile, user_id)               │
│ - RLS context is ALREADY ACTIVE (auth.uid() == user_id)     │
│ - Executes route logic (threads, messages, retriever)       │
│ - Repository db.commit() calls commit safely;               │
│   subsequent queries automatically re-apply SET LOCAL via   │
│   after_begin listener                                      │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 Concrete Proposed Implementation (Phase 5)

#### 1. Stage 1 — `backend/app/auth/dependencies.py`
```python
async def get_jwt_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthenticatedUser:
    """
    Validates the Supabase JWT without touching the database.
    Establishes verified Supabase user UUID prior to any DB transaction.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    supabase = await get_supabase_client()

    try:
        response = await supabase.auth.get_user(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if response is None or response.user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found for provided token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_obj = response.user
    return AuthenticatedUser(id=uuid.UUID(user_obj.id), email=user_obj.email or "")
```

#### 2. Stage 2 — `backend/app/database/session.py`
```python
from sqlalchemy import event, text

def get_authenticated_db(
    user: AuthenticatedUser = Depends(get_jwt_user),
) -> Generator[Session, None, None]:
    """
    FastAPI dependency yielding a scoped SQLAlchemy database session with
    engine-enforced RLS context.
    
    Guarantees:
      1. Uses SQLAlchemy's 'after_begin' event on this session instance.
      2. Every transaction (initial or post-commit) automatically applies:
           SET LOCAL ROLE authenticated;
           SET LOCAL request.jwt.claim.sub = :user_id;
           SET LOCAL request.jwt.claims = :claims_json;
      3. Avoids nested transaction errors when repository functions call db.commit().
      4. Avoids session leakage: on session close / rollback, PostgreSQL reverts to
         clean session state.
    """
    db = SessionLocal()
    claims_json = json.dumps({
        "sub": str(user.id),
        "role": "authenticated",
        "email": user.email,
    })
    user_sub = str(user.id)

    def receive_after_begin(session, transaction, connection):
        connection.execute(text("SET LOCAL ROLE authenticated"))
        connection.execute(
            text("SET LOCAL request.jwt.claim.sub = :sub"),
            {"sub": user_sub},
        )
        connection.execute(
            text("SET LOCAL request.jwt.claims = :claims"),
            {"claims": claims_json},
        )

    event.listen(db, "after_begin", receive_after_begin)

    try:
        yield db
    finally:
        event.remove(db, "after_begin", receive_after_begin)
        if db.in_transaction():
            db.rollback()
        db.close()
```

#### 3. Stage 3 — `backend/app/auth/dependencies.py` (`get_current_user`)
```python
async def get_current_user(
    user: AuthenticatedUser = Depends(get_jwt_user),
    db: Session = Depends(get_authenticated_db),
) -> AuthenticatedUser:
    """
    Ensures profile row exists in local database.
    Because db is provided by get_authenticated_db, the query executes
    UNDER ROLE authenticated with auth.uid() == user.id.
    """
    profile = db.get(Profile, user.id)
    if profile is None:
        profile = Profile(id=user.id, email=user.email)
        db.add(profile)
        db.commit()

    return user
```

---

### 3.3 FastAPI Dependency Sharing & Callable Identity Verification

#### Why FastAPI Does NOT Share Sessions Across Different Dependency Callables
FastAPI's dependency injection resolver stores resolved dependency instances in an internal dictionary indexed by the **dependency callable object itself** (`call` identity).

- **The Mismatched Dependency Failure Mode:**
  If an endpoint declares:
  ```python
  @router.get("/threads")
  def list_threads(
      user: AuthenticatedUser = Depends(get_current_user),
      db: Session = Depends(get_db), # <-- RAW CALLABLE MISMATCH!
  ):
  ```
  FastAPI executes `get_authenticated_db` to satisfy `get_current_user`, creating **Session Instance #1**.
  Then FastAPI encounters `Depends(get_db)` in the route signature. Because `get_db != get_authenticated_db`, FastAPI executes `get_db`, creating **Session Instance #2** (unauthenticated raw connection from pool).
  The endpoint then executes queries on Session Instance #2, where RLS context was never set!
- **The Matching Dependency Guarantee:**
  If the endpoint declares:
  ```python
  @router.get("/threads")
  def list_threads(
      user: AuthenticatedUser = Depends(get_current_user),
      db: Session = Depends(get_authenticated_db), # <-- MATCHING CALLABLE!
  ):
  ```
  FastAPI inspects its cache, sees that `get_authenticated_db` was already evaluated during `get_current_user`, and injects the **exact same Session Instance #1** into `list_threads`.
  Both profile verification and endpoint queries execute within the single shared session, checking out exactly one connection from the pool.

---

### 3.4 Complete Route Migration Inventory

Every authenticated route currently using `Depends(get_db)` must be migrated to `Depends(get_authenticated_db)` in Phase 5:

| File | Route / Dependency | Current Signature | Required Phase 5 Migration Signature |
|---|---|---|---|
| `backend/app/auth/dependencies.py` | `get_current_user` | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `GET /api/threads` (`list_threads`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `POST /api/threads` (`new_thread`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `GET /api/threads/{thread_id}` (`get_thread`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `PATCH /api/threads/{thread_id}` (`update_thread`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `DELETE /api/threads/{thread_id}` (`remove_thread`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `GET /api/threads/{thread_id}/messages` (`list_messages`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `POST /api/threads/{thread_id}/messages` (`send_message`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |
| `backend/app/api/threads.py` | `POST /api/threads/{thread_id}/messages/stream` (`stream_message`) | `db: Session = Depends(get_db)` | `db: Session = Depends(get_authenticated_db)` |

*(Note: Unauthenticated routes, such as `GET /health` in `backend/app/main.py`, require no database session and remain untouched).*

---

## 4. Privilege & Grant Architecture (Phase 5 Migration)

### 4.1 Schema Privilege Deficit
Tables created by Alembic in `001_initial_schema.py` are owned by `postgres`. In PostgreSQL, non-superusers/non-owners have zero table access by default. Because migrations `001` and `002` omitted grant statements for role `authenticated`, any query executed under `ROLE authenticated` will fail with:
```text
permission denied for table chat_threads
```

### 4.2 Proposed Migration: `003_grant_authenticated_permissions.py`
Before role switching is enabled in Phase 5, an explicit Alembic migration will execute:
```sql
-- 1. Schema resolution
GRANT USAGE ON SCHEMA public TO authenticated;

-- 2. DML operations on application tables
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated;

-- 3. Sequence resolution
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO authenticated;

-- 4. Default privileges for future tables
ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT USAGE, SELECT ON SEQUENCES TO authenticated;
```

---

## 5. Security Validation Plan (Phase 5 Execution)

The following 7-step security validation plan will be executed against an isolated non-production Supabase project during Phase 5.

> [!WARNING] Validation Requirement
> **None of these 7 checks can be claimed as passed until they are empirically executed against an isolated non-production Supabase instance.** Local SQLite mocks cannot execute PostgreSQL RLS or Supabase `auth.uid()` logic.

### Check 1: `authenticated` Role Attributes & Membership
Execute query via direct database connection:
```sql
SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls
FROM pg_roles
WHERE rolname = 'authenticated';
```
- **Success Criteria:**
  - `rolsuper` = `false`
  - `rolbypassrls` = `false`
  - `rolcanlogin` = `false`
- Verify membership: Confirm that role `postgres` can execute `SET ROLE authenticated` without permission errors (`SELECT pg_has_role('postgres', 'authenticated', 'MEMBER');`).

### Check 2: Schema, Table, Sequence and Default Privileges
Execute inspection query:
```sql
SELECT table_name, privilege_type
FROM information_schema.table_privileges
WHERE grantee = 'authenticated' AND table_schema = 'public';
```
- **Success Criteria:**
  - `SELECT`, `INSERT`, `UPDATE`, `DELETE` present for `profiles`, `chat_threads`, `chat_messages`, `message_citations`, `source_documents`, `document_chunks`.
  - Confirm sequence usage: `SELECT has_sequence_privilege('authenticated', c.oid, 'usage') FROM pg_class c WHERE relkind = 'S';`.

### Check 3: RLS Policies on Every Protected Table
Execute inspection query:
```sql
SELECT tablename, rowsecurity
FROM pg_tables
WHERE schemaname = 'public';
```
- **Success Criteria:**
  - `rowsecurity` is `true` for all 6 application tables.
  - Verify policies in `pg_policies`:
    - `profiles`: `profiles_select_own`, `profiles_insert_own`, `profiles_update_own`
    - `chat_threads`: `threads_select_own`, `threads_insert_own`, `threads_update_own`, `threads_delete_own`
    - `chat_messages`: `messages_select_own_thread`, `messages_insert_own_thread`, `messages_delete_own_thread`
    - `message_citations`: `citations_select_own_message`, `citations_insert_own_message`
    - `source_documents`: `documents_select_authenticated`
    - `document_chunks`: `chunks_select_authenticated`

### Check 4: `auth.uid()` Behavior Through Session Pooler (Port 5432)
Execute direct SQL test via the Supabase Session Pooler endpoint:
```sql
-- Test 4a: Verified User UUID
BEGIN;
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claim.sub = '11111111-1111-1111-1111-111111111111';
SELECT auth.uid();
-- EXPECTED RESULT: '11111111-1111-1111-1111-111111111111'::uuid
COMMIT;

-- Test 4b: Unset Claim (Missing Claim Safety)
BEGIN;
SET LOCAL ROLE authenticated;
SELECT auth.uid();
-- EXPECTED RESULT: NULL (No exception raised)
COMMIT;
```

### Check 5: Multi-Tenant Data Isolation (Direct SQL Cross-User Tests)
Execute sequential test simulating User A and User B:
```sql
\set user_a 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
\set user_b 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
\set thread_id 'tttttttt-tttt-tttt-tttt-tttttttttttt'

-- 5a: User A creates Thread A
BEGIN;
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claim.sub = :'user_a';
INSERT INTO chat_threads (id, user_id, title) VALUES (:'thread_id', :'user_a', 'Confidential A');
COMMIT;

-- 5b: User B attempts SELECT
BEGIN;
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claim.sub = :'user_b';
SELECT count(*) FROM chat_threads WHERE id = :'thread_id';
-- EXPECTED RESULT: 0 rows
COMMIT;

-- 5c: User B attempts UPDATE
BEGIN;
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claim.sub = :'user_b';
UPDATE chat_threads SET title = 'Compromised' WHERE id = :'thread_id';
-- EXPECTED RESULT: UPDATE 0
COMMIT;

-- 5d: User B attempts DELETE
BEGIN;
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claim.sub = :'user_b';
DELETE FROM chat_threads WHERE id = :'thread_id';
-- EXPECTED RESULT: DELETE 0
COMMIT;
```

### Check 6: Connection Reuse State Leaking Verification
On a single persistent physical connection (simulating SQLAlchemy pool reuse):
1. Execute Transaction 1 under User A identity:
   `BEGIN; SET LOCAL ROLE authenticated; SET LOCAL request.jwt.claim.sub = 'user-A'; SELECT auth.uid(); COMMIT;`
2. Immediately execute Transaction 2 without setting claims:
   `BEGIN; SELECT current_setting('request.jwt.claim.sub', true); SELECT current_user; COMMIT;`
- **Success Criteria:**
  - `current_setting('request.jwt.claim.sub', true)` returns `NULL` or empty string.
  - `current_user` returns `postgres` (session default).
  - Proves zero state persists across transaction boundaries on the same pooled connection.

### Check 7: Rollback Isolation Verification
1. Open transaction under User A:
   `BEGIN; SET LOCAL ROLE authenticated; SET LOCAL request.jwt.claim.sub = 'user-A';`
2. Issue `ROLLBACK;`.
3. Check session state:
   `SELECT current_setting('request.jwt.claim.sub', true); SELECT current_user;`
- **Success Criteria:**
  - Role immediately reverts to `postgres`.
  - Claims immediately clear.
  - Proves that aborted requests or uncaught FastAPI exceptions do not leave contaminated session state in the connection pool.

---

## 6. Retained Application-Level Ownership Checks

Even with engine-enforced RLS active, all repository queries in `backend/app/database/chats.py` will explicitly retain ownership clauses:
- `where(ChatThread.user_id == user_id)`
- `where(ChatThread.id == thread_id, ChatThread.user_id == user_id)`

This maintains strict defense-in-depth:
1. **Application Layer:** Guarantees query efficiency by filtering the result set using indexes on `user_id`.
2. **Database Engine Layer (RLS):** Guarantees cryptographic data isolation, independently preventing cross-tenant leakage even if future code refactors introduce bugs or omit application-level filters.

---

## 7. SQLAlchemy Event Listener Proof of Concept

The mechanics of SQLAlchemy's session-level `after_begin` event listener and its transaction lifecycle were empirically verified via an isolated proof-of-concept harness without modifying application code.

### 7.1 Minimal Proof-of-Concept Code
```python
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

engine = create_engine("sqlite:///:memory:")
SessionLocal = sessionmaker(bind=engine)

session = SessionLocal()
audit_log = []

def receive_after_begin(sess, trans, conn):
    audit_log.append("after_begin_executed")
    # In PostgreSQL, this executes:
    # conn.execute(text("SET LOCAL ROLE authenticated"))
    # conn.execute(text("SET LOCAL request.jwt.claim.sub = :sub"), {"sub": user_id})

# 1. Register listener on specific session instance
event.listen(session, "after_begin", receive_after_begin)

# 2. Before first query -> listener has NOT fired
assert audit_log == []

# 3. First query -> transaction begins, listener executes BEFORE query
session.execute(text("SELECT 1")).fetchall()
assert audit_log == ["after_begin_executed"]

# 4. Commit ends transaction -> SET LOCAL parameters automatically clear
session.commit()
assert audit_log == ["after_begin_executed"]

# 5. Second query -> NEW transaction begins, listener fires AGAIN
session.execute(text("SELECT 2")).fetchall()
assert audit_log == ["after_begin_executed", "after_begin_executed"]

# 6. Rollback ends transaction -> parameters revert safely
session.rollback()

# 7. Third query post-rollback -> NEW transaction begins, listener fires AGAIN
session.execute(text("SELECT 3")).fetchall()
assert len(audit_log) == 3

# 8. Explicit listener cleanup & session close
event.remove(session, "after_begin", receive_after_begin)
session.close()
```

### 7.2 Separation: Locally Verifiable vs. Cloud Supabase Requirements

| Architectural Behavior | Verification Status | Verification Environment |
|---|---|---|
| Listener fires before first query on session | **Locally Verified** | Local Python + SQLAlchemy |
| Listener re-fires after `db.commit()` | **Locally Verified** | Local Python + SQLAlchemy |
| Listener re-fires after `db.rollback()` | **Locally Verified** | Local Python + SQLAlchemy |
| Explicit listener cleanup via `event.remove` | **Locally Verified** | Local Python + SQLAlchemy |
| Session instance isolation (no cross-session leak) | **Locally Verified** | Local Python + SQLAlchemy |
| FastAPI dependency instance sharing (`use_cache=True`) | **Locally Verified** | Local FastAPI TestClient |
| PostgreSQL `SET LOCAL ROLE authenticated` execution | **Deferred to Phase 5** | Isolated Supabase PostgreSQL |
| PostgreSQL `auth.uid()` claim resolution | **Deferred to Phase 5** | Isolated Supabase PostgreSQL |
| PostgreSQL Engine RLS filtering & policy check | **Deferred to Phase 5** | Isolated Supabase PostgreSQL |
| Session Pooler state reset across IPv4 transactions | **Deferred to Phase 5** | Supavisor Session Pooler (Port 5432) |
