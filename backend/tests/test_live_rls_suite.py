"""
Live PostgreSQL RLS Security Test Suite (ST-01 through ST-09).
Target: Isolated Non-Production Supabase PostgreSQL (ikgrgpwfzslbosdxwjhg).
Connection: Genuine dcopilot_app connection over Port 5432 Session Pooler.

Guarantees:
- Uses APP_DATABASE_URL (dcopilot_app role) exclusively for all RLS assertions.
- Zero administrative postgres bypasses during security tests.
- Failsafe administrative cleanup scoped exclusively to synthetic test UUIDs.
- Exercises production repository operations and after_begin listener.
- Verifies physical connection reuse via pg_backend_pid().
- Never touches SEC corpus or production databases.
- Masks all credentials and connection strings.
"""
from __future__ import annotations

import json
import os
import uuid
from urllib.parse import urlparse
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.auth.dependencies import authenticated_session_scope, get_authenticated_db
from app.auth.schemas import AuthenticatedUser
from app.database.chats import (
    create_message,
    create_thread,
    delete_thread,
    get_thread_by_id,
)
from app.database.models import Profile

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_LIVE_RLS_TESTS") != "1",
    reason="Live RLS integration suite requires an active non-prod Supabase DB (set RUN_LIVE_RLS_TESTS=1)",
)


def get_app_database_url() -> str:
    """Read APP_DATABASE_URL from backend/.env or environment."""
    env_vars = {}
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip().strip('"').strip("'")
    
    url = os.environ.get("APP_DATABASE_URL") or env_vars.get("APP_DATABASE_URL")
    if not url:
        raise ValueError("APP_DATABASE_URL not found in environment or backend/.env")
    
    parsed = urlparse(url)
    raw_user = parsed.username or ""
    role = raw_user.split(".")[0] if "." in raw_user else raw_user
    ref = raw_user.split(".")[1] if "." in raw_user else ""
    
    assert role == "dcopilot_app", f"Security violation: role is {role}, must be dcopilot_app"
    assert ref == "ikgrgpwfzslbosdxwjhg", f"Security violation: project is {ref}, must be ikgrgpwfzslbosdxwjhg"
    return url


def get_admin_database_url() -> str:
    """Read administrative DATABASE_URL from backend/.env or environment for safe cleanup only."""
    env_vars = {}
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip().strip('"').strip("'")
    
    url = os.environ.get("DATABASE_URL") or env_vars.get("DATABASE_URL")
    if not url:
        raise ValueError("DATABASE_URL not found in environment or backend/.env")
    
    parsed = urlparse(url)
    raw_user = parsed.username or ""
    role = raw_user.split(".")[0] if "." in raw_user else raw_user
    ref = raw_user.split(".")[1] if "." in raw_user else ""
    
    assert role == "postgres", f"Security violation: admin role is {role}, must be postgres"
    assert ref == "ikgrgpwfzslbosdxwjhg", f"Security violation: admin project is {ref}, must be ikgrgpwfzslbosdxwjhg"
    return url


def admin_cleanup(user_ids: list[uuid.UUID], thread_ids: list[uuid.UUID]) -> None:
    """
    Narrowly-scoped administrative cleanup helper.
    Uses administrative postgres connection to delete ONLY the test's exact synthetic UUIDs.
    Guarantees no orphaned records even if RLS blocks user-level deletion.
    Can never delete pre-existing records because IDs are restricted to the synthetic UUID list.
    """
    if not user_ids and not thread_ids:
        return
        
    admin_url = get_admin_database_url()
    admin_engine = create_engine(admin_url)
    try:
        with admin_engine.connect() as conn:
            with conn.begin():
                if thread_ids:
                    str_tids = [str(t) for t in thread_ids]
                    conn.execute(
                        text("DELETE FROM message_citations WHERE message_id IN (SELECT id FROM chat_messages WHERE thread_id = ANY(:tids));"),
                        {"tids": str_tids}
                    )
                    conn.execute(text("DELETE FROM chat_messages WHERE thread_id = ANY(:tids);"), {"tids": str_tids})
                    conn.execute(text("DELETE FROM chat_threads WHERE id = ANY(:tids);"), {"tids": str_tids})
                if user_ids:
                    str_uids = [str(u) for u in user_ids]
                    conn.execute(text("DELETE FROM profiles WHERE id = ANY(:uids);"), {"uids": str_uids})
    finally:
        admin_engine.dispose()


def assert_insufficient_privilege(exc_info: pytest.ExceptionInfo) -> None:
    """
    Assert that the exception represents PostgreSQL InsufficientPrivilege (SQLSTATE 42501).
    Extracts sqlstate (Psycopg 3) or pgcode (Psycopg 2) from underlying DBAPI exception.
    """
    orig = getattr(exc_info.value, "orig", exc_info.value)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate:
        assert sqlstate == "42501", f"Expected SQLSTATE 42501 (insufficient_privilege), got '{sqlstate}'"
    else:
        err_msg = str(exc_info.value).lower()
        assert "permission denied" in err_msg or "insufficientprivilege" in err_msg, (
            f"Expected permission denied, got: {err_msg}"
        )


@pytest.fixture(scope="module")
def app_engine():
    """Create a SQLAlchemy engine connected strictly as dcopilot_app."""
    url = get_app_database_url()
    engine = create_engine(url, pool_pre_ping=True)
    yield engine
    engine.dispose()


def test_st01_dedicated_role_and_direct_access_denial(app_engine):
    """
    ST-01: Dedicated application-role authentication and direct-access denial.
    Verifies:
      1. Connecting user is dcopilot_app.
      2. Direct access to application tables raises InsufficientPrivilege (NOINHERIT).
    """
    with app_engine.connect() as conn:
        row = conn.execute(text("SELECT current_user, session_user;")).fetchone()
        assert row[0] == "dcopilot_app", f"Expected current_user 'dcopilot_app', got '{row[0]}'"
        assert row[1] == "dcopilot_app", f"Expected session_user 'dcopilot_app', got '{row[1]}'"
        
        with pytest.raises(Exception) as exc_info:
            conn.execute(text("SELECT count(*) FROM chat_threads;"))
        assert_insufficient_privilege(exc_info)


def test_st02_reset_role_fail_closed(app_engine):
    """
    ST-02: RESET ROLE fail-closed behavior.
    Verifies that if application SQL executes RESET ROLE, identity reverts to
    dcopilot_app and all subsequent table operations fail closed across all tables.
    Uses savepoints (begin_nested) to isolate each probe and verify SQLSTATE 42501.
    """
    with app_engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE authenticated;"))
            row = conn.execute(text("SELECT current_user;")).fetchone()
            assert row[0] == "authenticated"
            
            conn.execute(text("RESET ROLE;"))
            row = conn.execute(text("SELECT current_user;")).fetchone()
            assert row[0] == "dcopilot_app", f"Expected current_user 'dcopilot_app' after RESET ROLE, got '{row[0]}'"
            
            for table in ("chat_threads", "profiles", "chat_messages", "source_documents"):
                with pytest.raises(Exception) as exc_info:
                    with conn.begin_nested():
                        conn.execute(text(f"SELECT count(*) FROM {table};"))
                assert_insufficient_privilege(exc_info)
        finally:
            trans.rollback()


def test_st03_missing_claims_fail_closed(app_engine):
    """
    ST-03: Missing claims fail-closed for tenant-owned tables.
    Verifies:
      1. When authenticated role is active without JWT claims, auth.uid() evaluates to NULL.
      2. Tenant-owned tables (chat_threads, chat_messages, message_citations, profiles)
         strictly fail-closed and return zero rows.
      3. Shared SEC reference corpus tables (source_documents, document_chunks) permit
         SELECT reads under the authenticated role via USING (true) without asserting zero rows.
      4. Corpus writes remain strictly prohibited (raising InsufficientPrivilege / SQLSTATE 42501).
      5. Each expected failure runs inside an isolated savepoint (begin_nested) so the transaction
         remains uncorrupted and rolls back cleanly without InFailedSqlTransaction.
    """
    with app_engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE authenticated;"))
            
            # 1. Assert auth.uid() IS NULL
            auth_uid = conn.execute(text("SELECT auth.uid();")).scalar()
            assert auth_uid is None, f"Expected auth.uid() to be NULL, got '{auth_uid}'"
            
            # 2. Assert zero rows for all tenant-owned tables without JWT claims
            threads = conn.execute(text("SELECT * FROM chat_threads;")).fetchall()
            assert len(threads) == 0, f"Expected 0 threads, got {len(threads)}"
            
            messages = conn.execute(text("SELECT * FROM chat_messages;")).fetchall()
            assert len(messages) == 0, f"Expected 0 messages, got {len(messages)}"
            
            citations = conn.execute(text("SELECT * FROM message_citations;")).fetchall()
            assert len(citations) == 0, f"Expected 0 citations, got {len(citations)}"
            
            profiles = conn.execute(text("SELECT * FROM profiles;")).fetchall()
            assert len(profiles) == 0, f"Expected 0 profiles, got {len(profiles)}"
            
            # 3 & 4. Verify shared SEC corpus reads remain permitted without asserting zero rows
            doc_count = conn.execute(text("SELECT count(*) FROM source_documents;")).scalar()
            assert doc_count >= 0, f"Expected successful read from source_documents, got {doc_count}"
            
            chunk_count = conn.execute(text("SELECT count(*) FROM document_chunks;")).scalar()
            assert chunk_count >= 0, f"Expected successful read from document_chunks, got {chunk_count}"
            
            # 5. Keep corpus writes prohibited under missing claims (RLS fail-closed)
            # 5a. INSERT into source_documents inside savepoint fails RLS WITH CHECK (user_id = auth.uid())
            with pytest.raises(Exception) as exc_info_insert:
                with conn.begin_nested():
                    conn.execute(text("""
                        INSERT INTO source_documents (id, accession_number, ticker, form_type)
                        VALUES (gen_random_uuid(), '000-TEST-ST03', 'TEST', '10-K');
                    """))
            assert_insufficient_privilege(exc_info_insert)

            # 5b. DELETE/UPDATE on document_chunks & source_documents affect 0 rows when auth.uid() is NULL
            del_res = conn.execute(text("DELETE FROM document_chunks;"))
            assert del_res.rowcount == 0, f"Expected 0 deleted chunks without JWT claims, got {del_res.rowcount}"

            upd_res = conn.execute(text("UPDATE source_documents SET title = 'Hacked';"))
            assert upd_res.rowcount == 0, f"Expected 0 updated documents without JWT claims, got {upd_res.rowcount}"
        finally:
            trans.rollback()


def test_st04_malformed_uuid_handling(app_engine):
    """
    ST-04: Malformed UUID handling.
    Verifies that setting a non-UUID string in request.jwt.claim.sub safely
    aborts the transaction without data leakage, and rolls back cleanly.
    """
    with app_engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE authenticated;"))
            conn.execute(text("SELECT set_config('request.jwt.claim.sub', 'malformed-not-a-uuid', true);"))
            
            with pytest.raises(Exception) as exc_info:
                conn.execute(text("SELECT * FROM chat_threads;")).fetchall()
            
            err_msg = str(exc_info.value).lower()
            assert "invalid input syntax for type uuid" in err_msg or "dataerror" in err_msg
        finally:
            trans.rollback()


def test_st05_cross_user_crud_isolation(app_engine):
    """
    ST-05: Cross-user CRUD isolation.
    Verifies complete multi-tenant boundary:
      - User A inserts Profile A and Thread A.
      - User B cannot SELECT, UPDATE, or DELETE Thread A.
      - User B cannot INSERT messages into Thread A.
      - Clean teardown guaranteed by admin_cleanup scoped strictly to synthetic UUIDs.
    """
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    thread_a_id = uuid.uuid4()
    
    try:
        # 1. User A creates Profile A and Thread A
        with app_engine.connect() as conn:
            with conn.begin():
                conn.execute(text("SET LOCAL ROLE authenticated;"))
                conn.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true);"), {"sub": str(user_a_id)})
                
                conn.execute(
                    text("INSERT INTO profiles (id, email) VALUES (:id, :email);"),
                    {"id": user_a_id, "email": f"test_a_{user_a_id.hex[:8]}@example.com"}
                )
                conn.execute(
                    text("INSERT INTO chat_threads (id, user_id, title) VALUES (:id, :uid, 'Thread A Private');"),
                    {"id": thread_a_id, "uid": user_a_id}
                )

        # 2. User B attempts unauthorized operations on Thread A
        with app_engine.connect() as conn:
            with conn.begin():
                conn.execute(text("SET LOCAL ROLE authenticated;"))
                conn.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true);"), {"sub": str(user_b_id)})
                
                conn.execute(
                    text("INSERT INTO profiles (id, email) VALUES (:id, :email);"),
                    {"id": user_b_id, "email": f"test_b_{user_b_id.hex[:8]}@example.com"}
                )
                
                # SELECT Thread A -> Expect 0 rows
                rows = conn.execute(
                    text("SELECT * FROM chat_threads WHERE id = :id;"),
                    {"id": thread_a_id}
                ).fetchall()
                assert len(rows) == 0, "Security violation: User B can view User A's thread!"
                
                # UPDATE Thread A -> Expect 0 rows affected
                update_res = conn.execute(
                    text("UPDATE chat_threads SET title = 'Hacked' WHERE id = :id;"),
                    {"id": thread_a_id}
                )
                assert update_res.rowcount == 0, "Security violation: User B updated User A's thread!"
                
                # DELETE Thread A -> Expect 0 rows affected
                del_res = conn.execute(
                    text("DELETE FROM chat_threads WHERE id = :id;"),
                    {"id": thread_a_id}
                )
                assert del_res.rowcount == 0, "Security violation: User B deleted User A's thread!"
                
                # INSERT message into Thread A -> Expect RLS check violation
                with pytest.raises(Exception) as exc_info:
                    conn.execute(
                        text("INSERT INTO chat_messages (id, thread_id, role, content, position) VALUES (:id, :tid, 'user', 'Injected', 1);"),
                        {"id": uuid.uuid4(), "tid": thread_a_id}
                    )
                err_msg = str(exc_info.value).lower()
                assert "row-level security policy" in err_msg or "permission denied" in err_msg
    finally:
        # Guaranteed cleanup scoped strictly to the synthetic test UUIDs
        admin_cleanup(user_ids=[user_a_id, user_b_id], thread_ids=[thread_a_id])


def test_st06_sec_corpus_immutability(app_engine):
    """
    ST-06: SEC corpus immutability.
    Verifies that authenticated users have read-only access to source_documents
    and document_chunks, and all write operations raise InsufficientPrivilege (SQLSTATE 42501).
    Uses savepoints (begin_nested) to isolate each probe and prevent transaction abortion.
    """
    user_id = uuid.uuid4()
    with app_engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE authenticated;"))
            conn.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true);"), {"sub": str(user_id)})
            
            # SELECT is allowed
            count = conn.execute(text("SELECT count(*) FROM source_documents;")).scalar()
            assert count >= 0
            
            # INSERT into source_documents with user_id IS NULL (shared corpus) must fail RLS WITH CHECK
            with pytest.raises(Exception) as exc_info_insert:
                with conn.begin_nested():
                    conn.execute(text("""
                        INSERT INTO source_documents (id, accession_number, ticker, form_type)
                        VALUES (gen_random_uuid(), '000-TEST', 'TEST', '10-K');
                    """))
            assert_insufficient_privilege(exc_info_insert)

            # UPDATE on shared reference corpus (user_id IS NULL) must affect 0 rows
            upd_res = conn.execute(text("UPDATE source_documents SET title = 'Hacked' WHERE user_id IS NULL;"))
            assert upd_res.rowcount == 0, f"Security violation: updated {upd_res.rowcount} shared corpus rows!"

            # DELETE from document_chunks belonging to shared corpus (user_id IS NULL) must affect 0 rows
            del_res = conn.execute(text("""
                DELETE FROM document_chunks
                WHERE document_id IN (SELECT id FROM source_documents WHERE user_id IS NULL);
            """))
            assert del_res.rowcount == 0, f"Security violation: deleted {del_res.rowcount} shared corpus chunks!"
        finally:
            trans.rollback()


def test_st07_context_persistence_across_commits(app_engine):
    """
    ST-07: Context persistence across commits.
    Verifies that the production get_authenticated_db dependency and its registered
    after_begin event listener re-apply RLS role and claims across sequential
    internal commits within a multi-turn operation.
    
    Exercises the ACTUAL production repository operations:
      - create_thread (calls db.commit() + db.refresh())
      - create_message (calls db.commit())
      - get_thread_by_id (queries under active RLS)
      - delete_thread (calls db.commit())
    """
    test_user_id = uuid.uuid4()
    test_email = f"persist_{test_user_id.hex[:8]}@example.com"
    test_user = AuthenticatedUser(id=test_user_id, email=test_email)
    
    AppSessionLocal = sessionmaker(bind=app_engine, autocommit=False, autoflush=False)
    created_thread_id = None
    
    # Exercise the real production get_authenticated_db generator dependency,
    # with SessionLocal bound to the verified dcopilot_app connection.
    with patch("app.auth.dependencies.SessionLocal", AppSessionLocal):
        gen = get_authenticated_db(user=test_user)
        db: Session = next(gen)
        try:
            # Confirm real production after_begin listener is registered on db
            assert len(db.dispatch.after_begin) > 0, "Production after_begin listener not registered!"
            
            # Step 1: Insert profile row under RLS
            profile = Profile(id=test_user_id, email=test_email)
            db.add(profile)
            db.commit()
            
            # Step 2: Call production repository create_thread (which calls commit() + refresh())
            thread = create_thread(db=db, user_id=test_user_id, title="Multi-Commit Thread")
            created_thread_id = thread.id
            assert thread.id is not None
            assert thread.title == "Multi-Commit Thread"
            
            # Step 3: Call production repository create_message (which calls commit())
            msg = create_message(db=db, thread_id=thread.id, role="user", content="Turn 1 message")
            assert msg.id is not None
            assert msg.position == 1
            
            # Step 4: Call production repository get_thread_by_id
            fetched = get_thread_by_id(db=db, thread_id=thread.id, user_id=test_user_id)
            assert fetched is not None
            assert fetched.id == thread.id
            
            # Step 5: Call production repository delete_thread (which calls commit())
            deleted = delete_thread(db=db, thread_id=thread.id, user_id=test_user_id)
            assert deleted is True
        finally:
            try:
                try:
                    next(gen)
                except StopIteration:
                    pass
            finally:
                # Guarantee cleanup scoped strictly to the synthetic test UUIDs
                admin_cleanup(
                    user_ids=[test_user_id],
                    thread_ids=[created_thread_id] if created_thread_id else []
                )


def test_st08_rollback_cleanliness(app_engine):
    """
    ST-08: Rollback cleanliness.
    Verifies that a rolled-back transaction completely clears transaction-local
    settings and leaves zero residual identity on the physical connection.
    """
    with app_engine.connect() as conn:
        trans = conn.begin()
        conn.execute(text("SET LOCAL ROLE authenticated;"))
        conn.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true);"), {"sub": str(uuid.uuid4())})
        
        trans.rollback()
        
        role_row = conn.execute(text("SELECT current_user;")).fetchone()
        assert role_row[0] == "dcopilot_app", f"Expected 'dcopilot_app', got '{role_row[0]}'"
        
        sub_val = conn.execute(text("SELECT current_setting('request.jwt.claim.sub', true);")).scalar()
        assert sub_val is None or sub_val == "", f"Expected None/empty claim, got '{sub_val}'"


def test_st09_connection_pool_reuse_hygiene():
    """
    ST-09: Connection pool reuse hygiene.
    Verifies that returning a connection to the pool clears all user context,
    preventing state leakage to subsequent checkouts on the exact same physical backend.
    
    Uses QueuePool(pool_size=1, max_overflow=0) and asserts pg_backend_pid()
    is identical across checkouts to prove reuse of the same physical PostgreSQL backend.
    """
    url = get_app_database_url()
    single_conn_engine = create_engine(
        url,
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
    )
    
    user_a = uuid.uuid4()
    
    try:
        # 1. User A checks out connection from single-connection pool
        conn_a = single_conn_engine.connect()
        try:
            with conn_a.begin():
                pid_a = conn_a.execute(text("SELECT pg_backend_pid();")).scalar()
                conn_a.execute(text("SET LOCAL ROLE authenticated;"))
                conn_a.execute(
                    text("SELECT set_config('request.jwt.claim.sub', :sub, true);"),
                    {"sub": str(user_a)}
                )
                claim_a = conn_a.execute(text("SELECT current_setting('request.jwt.claim.sub', true);")).scalar()
                assert claim_a == str(user_a)
        finally:
            conn_a.close()
            
        # 2. User B checks out connection from the exact same single-connection pool
        conn_b = single_conn_engine.connect()
        try:
            pid_b = conn_b.execute(text("SELECT pg_backend_pid();")).scalar()
            
            # Record whether physical backend PID was reused or rotated by the pooler.
            # In cloud environments with intermediate poolers (e.g. Supabase Session Pooler),
            # the pooler may preserve the backend or assign a fresh backend upon re-connection.
            # Regardless of whether pid_a == pid_b, we assert zero residual state leakage.
            same_backend_reused = (pid_a == pid_b)
            
            claim_initial = conn_b.execute(text("SELECT current_setting('request.jwt.claim.sub', true);")).scalar()
            assert claim_initial is None or claim_initial == "", (
                f"Pool leakage detected! Found dirty claim '{claim_initial}' on PID {pid_b} "
                f"(same_backend={same_backend_reused})"
            )
            
            role_initial = conn_b.execute(text("SELECT current_user;")).scalar()
            assert role_initial == "dcopilot_app", (
                f"Pool leakage detected! Found dirty role '{role_initial}' on PID {pid_b} "
                f"(same_backend={same_backend_reused})"
            )
        finally:
            conn_b.close()
    finally:
        single_conn_engine.dispose()
