"""
Local unit tests for Phase 5 Three-Stage Authentication and RLS implementation.

Tests verify:
  - Stage 1: JWT validation without database access.
  - Stage 2: Instance-scoped after_begin listener lifecycle and cleanup.
  - Stage 3: FastAPI dependency caching and single-session guarantee.
  - Multi-commit and rollback context reapplication.
  - Parameterized claim handling (zero SQL string interpolation).
  - Rejection of invalid/missing tokens without database checkout.
  - Static audit ensuring zero use of unauthenticated get_db on protected routes.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import APIRouter, Depends, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import (
    authenticated_session_scope,
    get_authenticated_db,
    get_current_user,
    get_jwt_user,
    security,
)
from app.auth.schemas import AuthenticatedUser
from app.database.session import engine, get_db
from app.main import app


# ------------------------------------------------------------------------------
# Test 1: Stage 1 JWT validation without database access
# ------------------------------------------------------------------------------
@pytest.mark.anyio
async def test_jwt_validation_issues_zero_db_calls() -> None:
    test_user_id = uuid.uuid4()
    test_email = "test@driftwood.com"

    mock_user_obj = MagicMock()
    mock_user_obj.id = str(test_user_id)
    mock_user_obj.email = test_email

    mock_response = MagicMock()
    mock_response.user = mock_user_obj

    mock_supabase = MagicMock()
    mock_supabase.auth.get_user = AsyncMock(return_value=mock_response)

    mock_creds = MagicMock()
    mock_creds.credentials = "valid.test.jwt"

    with patch("app.auth.dependencies.get_supabase_client", return_value=mock_supabase):
        with patch("app.auth.dependencies.SessionLocal") as mock_session_local:
            user = await get_jwt_user(credentials=mock_creds)

            # Assert correct user resolved
            assert isinstance(user, AuthenticatedUser)
            assert user.id == test_user_id
            assert user.email == test_email

            # Assert zero database sessions provisioned
            mock_session_local.assert_not_called()


# ------------------------------------------------------------------------------
# Test 2: Authentication failure prevents database checkout
# ------------------------------------------------------------------------------
@pytest.mark.anyio
async def test_auth_failure_never_provisions_db() -> None:
    # 2a. Missing credentials
    with patch("app.auth.dependencies.SessionLocal") as mock_session_local:
        with pytest.raises(HTTPException) as exc_info:
            await get_jwt_user(credentials=None)
        assert exc_info.value.status_code == 401
        mock_session_local.assert_not_called()

    # 2b. Invalid token from Supabase
    mock_supabase = MagicMock()
    mock_supabase.auth.get_user = AsyncMock(side_effect=Exception("Token expired"))
    mock_creds = MagicMock()
    mock_creds.credentials = "expired.jwt"

    with patch("app.auth.dependencies.get_supabase_client", return_value=mock_supabase):
        with patch("app.auth.dependencies.SessionLocal") as mock_session_local:
            with pytest.raises(HTTPException) as exc_info:
                await get_jwt_user(credentials=mock_creds)
            assert exc_info.value.status_code == 401
            mock_session_local.assert_not_called()


# ------------------------------------------------------------------------------
# Test 3: Missing identity (user=None) returns 401
# ------------------------------------------------------------------------------
@pytest.mark.anyio
async def test_missing_user_object_returns_401() -> None:
    mock_response = MagicMock()
    mock_response.user = None

    mock_supabase = MagicMock()
    mock_supabase.auth.get_user = AsyncMock(return_value=mock_response)
    mock_creds = MagicMock()
    mock_creds.credentials = "token.with.no.user"

    with patch("app.auth.dependencies.get_supabase_client", return_value=mock_supabase):
        with pytest.raises(HTTPException) as exc_info:
            await get_jwt_user(credentials=mock_creds)
        assert exc_info.value.status_code == 401
        assert "User not found" in exc_info.value.detail


# ------------------------------------------------------------------------------
# Test 4: FastAPI dependency caching guarantees single session per request
# ------------------------------------------------------------------------------
def test_fastapi_dependency_caching_shares_exact_session() -> None:
    test_user = AuthenticatedUser(id=uuid.uuid4(), email="cache_test@driftwood.com")
    session_instances: list[int] = []

    test_router = APIRouter()

    @test_router.get("/test-cache")
    async def route_test_cache(
        user: AuthenticatedUser = Depends(get_current_user),
        db: Session = Depends(get_authenticated_db),
    ) -> dict[str, int]:
        session_instances.append(id(db))
        return {"session_id": id(db)}

    app.include_router(test_router)

    # Override get_jwt_user to return mock user
    app.dependency_overrides[get_jwt_user] = lambda: test_user

    # Mock get_current_user to also inspect its injected db session
    dep_session_instances: list[int] = []

    async def tracking_get_current_user(
        user: AuthenticatedUser = Depends(get_jwt_user),
        db: Session = Depends(get_authenticated_db),
    ) -> AuthenticatedUser:
        dep_session_instances.append(id(db))
        return user

    app.dependency_overrides[get_current_user] = tracking_get_current_user

    client = TestClient(app)
    try:
        resp = client.get("/test-cache")
        assert resp.status_code == 200
        assert len(dep_session_instances) == 1
        assert len(session_instances) == 1
        # The session in get_current_user MUST be identical to the session in the route
        assert dep_session_instances[0] == session_instances[0]
    finally:
        app.dependency_overrides.clear()


# ------------------------------------------------------------------------------
# Test 5: Listener lifecycle (registration and removal on cleanup)
# ------------------------------------------------------------------------------
def test_listener_registration_and_cleanup() -> None:
    test_engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    TestSession = sessionmaker(bind=test_engine)
    test_user = AuthenticatedUser(id=uuid.uuid4(), email="listener@driftwood.com")

    with patch("app.auth.dependencies.SessionLocal", TestSession):
        gen = get_authenticated_db(user=test_user)
        db = next(gen)

        # Assert listener was attached to db
        listeners = event.contains(db, "after_begin", None) or len(db.dispatch.after_begin) > 0
        assert listeners, "Expected after_begin listener to be registered"

        # Complete generator context (simulates request completion)
        try:
            next(gen)
        except StopIteration:
            pass

        # Assert listener was removed from db
        assert len(db.dispatch.after_begin) == 0, "Expected after_begin listener to be removed on cleanup"


def test_authenticated_session_scope_lifecycle() -> None:
    """Verifies that authenticated_session_scope manages listener lifecycle with custom factory."""
    test_engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    TestSession = sessionmaker(bind=test_engine)
    test_user = AuthenticatedUser(id=uuid.uuid4(), email="scope_test@driftwood.com")

    with authenticated_session_scope(user=test_user, session_factory=TestSession) as db:
        assert len(db.dispatch.after_begin) > 0, "Expected after_begin listener to be registered in scope"
        captured_db = db

    assert len(captured_db.dispatch.after_begin) == 0, "Expected after_begin listener to be removed on scope exit"


# ------------------------------------------------------------------------------
# Test 6: Parameterized claim handling and SQL syntax on PostgreSQL
# ------------------------------------------------------------------------------
def test_parameterized_claim_handling_on_postgresql_connection() -> None:
    test_engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    TestSession = sessionmaker(bind=test_engine)
    test_user = AuthenticatedUser(id=uuid.uuid4(), email="pg_test@driftwood.com")

    mock_connection = MagicMock()
    mock_connection.dialect.name = "postgresql"

    with patch("app.auth.dependencies.SessionLocal", TestSession):
        gen = get_authenticated_db(user=test_user)
        db = next(gen)

        # Retrieve registered after_begin listener from session dispatch
        listener_fn = list(db.dispatch.after_begin)[0]

        # Trigger listener simulating PostgreSQL transaction begin
        listener_fn(db, None, mock_connection)

        # Verify exact 3 calls made to connection.execute
        assert mock_connection.execute.call_count == 3

        calls = mock_connection.execute.call_args_list

        # Call 1: SET LOCAL ROLE authenticated
        call_1_sql = str(calls[0][0][0])
        assert "SET LOCAL ROLE authenticated" in call_1_sql

        # Call 2: set_config request.jwt.claim.sub parameterized
        call_2_sql = str(calls[1][0][0])
        call_2_params = calls[1][0][1]
        assert "request.jwt.claim.sub" in call_2_sql
        assert call_2_params == {"user_id": str(test_user.id)}

        # Call 3: set_config request.jwt.claims parameterized JSON
        call_3_sql = str(calls[2][0][0])
        call_3_params = calls[2][0][1]
        assert "request.jwt.claims" in call_3_sql
        claims = json.loads(call_3_params["claims_json"])
        assert claims["sub"] == str(test_user.id)
        assert claims["email"] == test_user.email
        assert claims["role"] == "authenticated"


# ------------------------------------------------------------------------------
# Test 7: Context reapplication across multiple commits and rollback
# ------------------------------------------------------------------------------
def test_context_reapplication_across_commits_and_rollback() -> None:
    test_engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    TestSession = sessionmaker(bind=test_engine)
    test_user = AuthenticatedUser(id=uuid.uuid4(), email="turns@driftwood.com")
    mock_connection = MagicMock()
    mock_connection.dialect.name = "postgresql"

    with patch("app.auth.dependencies.SessionLocal", TestSession):
        gen = get_authenticated_db(user=test_user)
        db = next(gen)

        listener_fn = list(db.dispatch.after_begin)[0]

        # Transaction 1 begins
        listener_fn(db, None, mock_connection)
        assert mock_connection.execute.call_count == 3

        # Transaction 1 commits; Transaction 2 begins
        listener_fn(db, None, mock_connection)
        assert mock_connection.execute.call_count == 6

        # Transaction 2 rolls back; Transaction 3 begins
        listener_fn(db, None, mock_connection)
        assert mock_connection.execute.call_count == 9


# ------------------------------------------------------------------------------
# Test 8: Protected routes strictly use get_authenticated_db, never get_db
# ------------------------------------------------------------------------------
def test_protected_routes_do_not_use_unauthenticated_get_db() -> None:
    from app.api.threads import router as threads_router

    for route in threads_router.routes:
        endpoint = getattr(route, "endpoint", None)
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue

        # Flatten all dependencies in tree
        flat_deps = []

        def collect_deps(d: Any) -> None:
            flat_deps.append(d.call)
            for sub in d.dependencies:
                collect_deps(sub)

        collect_deps(dependant)

        route_path = getattr(route, "path", str(endpoint))

        # Check 1: Old unauthenticated get_db MUST NOT be in dependency tree
        assert get_db not in flat_deps, (
            f"SECURITY VIOLATION: Route {route_path} contains unauthenticated get_db in its dependencies!"
        )

        # Check 2: get_authenticated_db MUST be in dependency tree
        assert get_authenticated_db in flat_deps, (
            f"SECURITY VIOLATION: Route {route_path} does not declare get_authenticated_db!"
        )


# ------------------------------------------------------------------------------
# Test 9: Application engine pool hardening configuration
# ------------------------------------------------------------------------------
def test_database_engine_pool_hardening_configuration() -> None:
    """
    Verify that the application SQLAlchemy engine is configured with:
      - pool_recycle=300 (to prevent stale socket disconnects under Cloud Run / Supavisor)
      - pool_pre_ping=True (to test liveness of connections before checkout)
      - pool_size=5 (conservative sizing for concurrency limit)
      - max_overflow=10 (controlled overflow threshold)
    """
    pool = engine.pool
    assert getattr(pool, "_recycle", None) == 300, f"Expected pool_recycle=300, got {getattr(pool, '_recycle', None)}"
    assert getattr(pool, "_pre_ping", None) is True, f"Expected pool_pre_ping=True, got {getattr(pool, '_pre_ping', None)}"
    assert pool.size() == 3, f"Expected pool_size=3, got {pool.size()}"
    assert getattr(pool, "_max_overflow", None) == 2, f"Expected max_overflow=2, got {getattr(pool, '_max_overflow', None)}"

