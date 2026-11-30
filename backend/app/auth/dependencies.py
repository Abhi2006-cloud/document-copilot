"""
Supabase JWT verification and authenticated user dependency for FastAPI.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.schemas import AuthenticatedUser
from app.database.models import Profile
from app.database.session import SessionLocal
from app.database.supabase import get_supabase_client

security = HTTPBearer(auto_error=False)


async def get_jwt_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthenticatedUser:
    """
    Stage 1: Extract and cryptographically verify the Supabase Bearer token.

    Issues ZERO database queries. If authentication fails, raises 401
    immediately so no database session is ever provisioned.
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
    user_id = uuid.UUID(user_obj.id)
    email = user_obj.email or ""

    return AuthenticatedUser(id=user_id, email=email)


@contextmanager
def authenticated_session_scope(
    user: AuthenticatedUser,
    session_factory: sessionmaker[Session] | None = None,
) -> Generator[Session, None, None]:
    """
    Context manager helper that checks out a database session from `session_factory`
    and attaches an instance-scoped `after_begin` listener establishing
    PostgreSQL RLS role (`authenticated`) and JWT claims (`request.jwt.claim.sub`
    and `request.jwt.claims`) on every transaction.

    Guarantees clean detachment of the listener and closure of the session on exit.
    """
    factory = session_factory if session_factory is not None else SessionLocal
    db = factory()

    def set_rls_context(
        session: Session,
        transaction: Any,
        connection: Connection,
    ) -> None:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SET LOCAL ROLE authenticated;"))
            connection.execute(
                text("SELECT set_config('request.jwt.claim.sub', :user_id, true);"),
                {"user_id": str(user.id)},
            )
            connection.execute(
                text("SELECT set_config('request.jwt.claims', :claims_json, true);"),
                {
                    "claims_json": json.dumps({
                        "sub": str(user.id),
                        "email": user.email,
                        "role": "authenticated",
                    })
                },
            )

    event.listen(db, "after_begin", set_rls_context)
    try:
        yield db
    finally:
        event.remove(db, "after_begin", set_rls_context)
        db.close()


def get_authenticated_db(
    user: AuthenticatedUser = Depends(get_jwt_user),
) -> Generator[Session, None, None]:
    """
    Stage 2: Check out a database session and attach an instance-scoped
    `after_begin` listener that establishes RLS role and JWT claims on every transaction.
    """
    with authenticated_session_scope(user=user) as db:
        yield db


async def get_current_user(
    user: AuthenticatedUser = Depends(get_jwt_user),
    db: Session = Depends(get_authenticated_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthenticatedUser:
    """
    Stage 3: Ensure user profile exists in database using the authenticated session.

    Because `db` has the `after_begin` listener attached, `db.get` and `db.commit()`
    run strictly within the authenticated RLS context.
    """
    if not isinstance(user, AuthenticatedUser):
        if credentials is not None:
            user = await get_jwt_user(credentials=credentials)
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing authenticated user identity",
                headers={"WWW-Authenticate": "Bearer"},
            )

    profile = db.get(Profile, user.id)
    if profile is None:
        profile = Profile(id=user.id, email=user.email)
        db.add(profile)
        db.commit()

    return user
