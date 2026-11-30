# Phase 5: Security Test Plan & Verification Suite

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.0.0 (Integration Test Specification for RLS & Multi-Tenant Isolation)
- **Status:** Proposed Specification (Read-Only / Zero Cloud Resources Provisioned)
- **Target Test Environment:** Dedicated Non-Production Supabase Free PostgreSQL 15+

---

## 1. Overview & Test Architecture

This test plan validates that Document Copilot's database layer strictly enforces multi-tenant isolation, preventing data leakage or tampering across users. Tests run against a live, non-production Supabase instance via the Session Pooler (port 5432).

### 1.1 Test Fixtures & Harness
The test harness initializes two distinct mock users with UUIDs and authenticated contexts:
- **User A:**
  - `user_id`: `11111111-1111-4111-8111-111111111111`
  - `email`: `user_a@driftwood-test.com`
- **User B:**
  - `user_id`: `22222222-2222-4222-8222-222222222222`
  - `email`: `user_b@driftwood-test.com`

---

## 2. Test Case Specifications (TC-01 through TC-10)

### TC-01: Multi-Tenant SELECT Isolation (Threads, Messages, Citations)
- **Objective:** Verify User B cannot view User A's threads, messages, or citations.
- **Setup:** User A creates a thread with title `"Secret M&A Thread"`, a user message `"Confidential filing notes"`, and a citation.
- **Action:**
  1. User B opens a session with `SET LOCAL ROLE authenticated` and `sub = User B`.
  2. User B executes `SELECT * FROM chat_threads WHERE id = :thread_a_id`.
  3. User B executes `SELECT * FROM chat_messages WHERE thread_id = :thread_a_id`.
  4. User B executes `SELECT * FROM message_citations WHERE id = :citation_a_id`.
- **Expected Outcome:** Engine returns **0 rows** for all three queries. Query succeeds with an empty result set (no error, no data leakage).

---

### TC-02: Multi-Tenant INSERT Tampering Prevention
- **Objective:** Verify User B cannot insert a message into User A's thread, nor create a thread owned by User A.
- **Action:**
  1. User B establishes authenticated context (`sub = User B`).
  2. User B attempts:
     ```sql
     INSERT INTO chat_threads (id, user_id, title)
     VALUES (gen_random_uuid(), '11111111-1111-4111-8111-111111111111', 'Spoofed Thread');
     ```
  3. User B attempts:
     ```sql
     INSERT INTO chat_messages (id, thread_id, role, content, position)
     VALUES (gen_random_uuid(), :thread_a_id, 'user', 'Injected message', 1);
     ```
- **Expected Outcome:** PostgreSQL engine raises:
  `psycopg.errors.InsufficientPrivilege / new row violates row-level security policy for table ...`.
  Transaction is aborted. Zero rows inserted.

---

### TC-03: Multi-Tenant UPDATE Isolation
- **Objective:** Verify User B cannot modify the title of User A's thread.
- **Action:**
  1. User B establishes authenticated context (`sub = User B`).
  2. User B executes:
     ```sql
     UPDATE chat_threads SET title = 'Hacked Title' WHERE id = :thread_a_id;
     ```
- **Expected Outcome:** Engine reports `0 rows affected`. User A's thread title remains unchanged.

---

### TC-04: Multi-Tenant DELETE Isolation
- **Objective:** Verify User B cannot delete User A's thread or messages.
- **Action:**
  1. User B establishes authenticated context (`sub = User B`).
  2. User B executes:
     ```sql
     DELETE FROM chat_threads WHERE id = :thread_a_id;
     DELETE FROM chat_messages WHERE id = :message_a_id;
     ```
- **Expected Outcome:** Engine reports `0 rows affected`. User A's records remain intact.

---

### TC-05: Anonymous / Unauthenticated Requests (Null Context)
- **Objective:** Verify that requests without valid JWT claims cannot view any user records.
- **Action:**
  1. Open a raw connection without executing `SET LOCAL request.jwt.claim.sub`.
  2. Switch role: `SET LOCAL ROLE authenticated;`.
  3. Query `profiles`, `chat_threads`, `chat_messages`.
- **Expected Outcome:** `auth.uid()` evaluates to `NULL`. Engine returns **0 rows** across all user tables.

---

### TC-06: Invalid / Malformed JWT Claims
- **Objective:** Verify that malformed UUIDs or invalid claims do not cause crashes or data leakage.
- **Action:**
  1. Execute `SELECT set_config('request.jwt.claim.sub', 'not-a-valid-uuid', true);`.
  2. Switch role: `SET LOCAL ROLE authenticated;`.
  3. Query `chat_threads`.
- **Expected Outcome:** In PostgreSQL, casting an invalid string to UUID inside `auth.uid()` raises a cast error (`invalid input syntax for type uuid`). The transaction is aborted immediately, preventing access.

---

### TC-07: Repository `db.commit()` Context Preservation
- **Objective:** Verify that the `after_begin` listener re-establishes RLS context across internal `db.commit()` calls.
- **Action:**
  1. Check out session via `get_authenticated_db(User A)`.
  2. Execute `create_thread(db, user_a.id, "Thread 1")` &rarr; triggers `db.commit()`.
  3. Immediately execute `db.refresh(thread)` &rarr; triggers a new transaction.
  4. Immediately execute `create_message(db, thread.id, "user", "Message 1")` &rarr; triggers another `db.commit()`.
  5. Query `get_user_threads(db, user_a.id)`.
- **Expected Outcome:** Every step succeeds without `InvalidRequestError` or RLS policy violation. Context is re-applied seamlessly on each transaction begin.

---

### TC-08: Transaction Rollback Isolation
- **Objective:** Verify that an aborted transaction clears all transaction-local settings and leaves no residual dirty state.
- **Action:**
  1. Begin transaction for User A (`sub = User A`).
  2. Execute an invalid statement triggering a rollback: `db.rollback()`.
  3. Check current settings: `SHOW role;` and `SELECT current_setting('request.jwt.claim.sub', true);`.
- **Expected Outcome:** `role` reverts to `postgres`. `request.jwt.claim.sub` returns `NULL`.

---

### TC-09: Connection Pool Reuse Hygiene
- **Objective:** Verify that returning a connection to the pool does not leak User A's identity to User B.
- **Action:**
  1. User A checks out connection from pool, sets context, performs queries, and closes session (returning connection to pool).
  2. User B checks out that exact physical connection from the pool.
  3. Before User B sets context, check `SELECT current_setting('request.jwt.claim.sub', true);`.
- **Expected Outcome:** Returns `NULL` or empty string. Physical connection is pristine. Once User B applies context, User B sees only User B data.

---

### TC-10: SEC Corpus Read-Only & Immutability Verification
- **Objective:** Verify that authenticated users have read-only access to SEC filings and cannot modify them.
- **Action:**
  1. User A establishes authenticated context.
  2. User A queries: `SELECT count(*) FROM source_documents; SELECT count(*) FROM document_chunks;`.
  3. User A attempts:
     ```sql
     INSERT INTO source_documents (id, accession_number, ticker, form_type)
     VALUES (gen_random_uuid(), 'FAKE-ACCESSION', 'FAKE', '10-K');
     ```
  4. User A attempts:
     ```sql
     DELETE FROM document_chunks;
     ```
- **Expected Outcome:** SELECT returns the full corpus count (~3 filings, ~300 chunks). INSERT and DELETE raise `InsufficientPrivilege: permission denied for table ...` or RLS policy error. Corpus remains immutable.

---

## 3. Test Execution Commands & Acceptance Criteria

When non-production Supabase is provisioned in Phase 5, the test suite is executed via:

```bash
# Run the complete RLS isolation test suite
cd backend && uv run pytest tests/test_rls_isolation.py -v -m integration
```

### Acceptance Criteria
1. **10/10 Tests Passed:** All test cases (TC-01 through TC-10) pass with zero errors.
2. **Zero Cross-User Visibility:** No test condition allows User B to read User A's data.
3. **Zero Policy Bypass:** No test condition allows an unprivileged user to write unauthorized records.
4. **Clean Pool State:** No connection retains dirty state upon checkout.
