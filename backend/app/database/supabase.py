"""
Supabase client helpers for Document Copilot.

Provides:
  - Anon client: for client-equivalent user operations (JWT validation via GoTrue)
"""
from __future__ import annotations

from supabase import AsyncClient, create_async_client

from app.config import settings

_async_anon_client: AsyncClient | None = None


async def get_supabase_client() -> AsyncClient:
    """Return a shared async Supabase client initialized with the anon key."""
    global _async_anon_client
    if _async_anon_client is None:
        _async_anon_client = await create_async_client(
            settings.supabase_url,
            settings.supabase_anon_key,
        )
    return _async_anon_client
