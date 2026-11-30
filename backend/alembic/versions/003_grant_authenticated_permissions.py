"""Grant authenticated role permissions, add missing RLS policies, and configure dcopilot_app role.

Revision ID: 003
Revises: 002
Create Date: 2026-11-18

Applies:
  - Explicit table CRUD permissions on application tables to 'authenticated' role.
  - Explicit read-only SELECT permissions on SEC corpus tables to 'authenticated' role.
  - Revocation of INSERT, UPDATE, DELETE on corpus tables from 'authenticated' and PUBLIC.
  - Missing UPDATE policy on chat_messages ('messages_update_own_thread').
  - Missing DELETE policy on message_citations ('citations_delete_own_message').
  - Safe role membership grant and schema usage for 'dcopilot_app' if created by operator.
  - Defensive revocation of alembic_version access from runtime roles.
  - Strict exclusion of blanket default privileges and unnecessary sequence grants.
"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003"
down_revision: str | None = "002"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # ------------------------------------------------------------------
    # 1. Schema Usage for runtime roles
    # ------------------------------------------------------------------
    op.execute("GRANT USAGE ON SCHEMA public TO authenticated;")

    # ------------------------------------------------------------------
    # 2. Explicit table CRUD permissions on user application tables
    # ------------------------------------------------------------------
    op.execute("GRANT SELECT, INSERT, UPDATE ON profiles TO authenticated;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON chat_threads TO authenticated;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON chat_messages TO authenticated;")
    op.execute("GRANT SELECT, INSERT, DELETE ON message_citations TO authenticated;")

    # ------------------------------------------------------------------
    # 3. Explicit read-only permissions on SEC reference corpus
    # ------------------------------------------------------------------
    op.execute("GRANT SELECT ON source_documents TO authenticated;")
    op.execute("GRANT SELECT ON document_chunks TO authenticated;")

    # Defensively revoke write permissions on corpus
    op.execute("REVOKE INSERT, UPDATE, DELETE ON source_documents FROM authenticated, PUBLIC;")
    op.execute("REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM authenticated, PUBLIC;")

    # ------------------------------------------------------------------
    # 4. Missing RLS Policies
    # ------------------------------------------------------------------
    # 4a. chat_messages UPDATE policy
    op.execute(
        """
        CREATE POLICY "messages_update_own_thread"
        ON chat_messages FOR UPDATE
        TO authenticated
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
        """
    )

    # 4b. message_citations DELETE policy
    op.execute(
        """
        CREATE POLICY "citations_delete_own_message"
        ON message_citations FOR DELETE
        TO authenticated
        USING (
            EXISTS (
                SELECT 1 FROM chat_messages
                JOIN chat_threads ON chat_threads.id = chat_messages.thread_id
                WHERE chat_messages.id = message_citations.message_id
                  AND chat_threads.user_id = auth.uid()
            )
        );
        """
    )

    # ------------------------------------------------------------------
    # 5. Dedicated dcopilot_app role configuration (if provisioned)
    # ------------------------------------------------------------------
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'dcopilot_app') THEN
                GRANT authenticated TO dcopilot_app;
                GRANT USAGE ON SCHEMA public TO dcopilot_app;
                REVOKE INSERT, UPDATE, DELETE ON source_documents FROM dcopilot_app;
                REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM dcopilot_app;
            END IF;
        END $$;
        """
    )

    # ------------------------------------------------------------------
    # 6. Defensive protection of alembic_version from runtime roles
    # ------------------------------------------------------------------
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'alembic_version'
            ) THEN
                REVOKE ALL ON alembic_version FROM authenticated, PUBLIC;
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'dcopilot_app') THEN
                    REVOKE ALL ON alembic_version FROM dcopilot_app;
                END IF;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Drop added policies
    op.execute('DROP POLICY IF EXISTS "citations_delete_own_message" ON message_citations;')
    op.execute('DROP POLICY IF EXISTS "messages_update_own_thread" ON chat_messages;')

    # Revoke permissions from authenticated
    op.execute("REVOKE SELECT, INSERT, UPDATE ON profiles FROM authenticated;")
    op.execute("REVOKE SELECT, INSERT, UPDATE, DELETE ON chat_threads FROM authenticated;")
    op.execute("REVOKE SELECT, INSERT, UPDATE, DELETE ON chat_messages FROM authenticated;")
    op.execute("REVOKE SELECT, INSERT, DELETE ON message_citations FROM authenticated;")
    op.execute("REVOKE SELECT ON source_documents FROM authenticated;")
    op.execute("REVOKE SELECT ON document_chunks FROM authenticated;")
    op.execute("REVOKE USAGE ON SCHEMA public FROM authenticated;")

    # Revoke role membership if role exists
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'dcopilot_app') THEN
                REVOKE authenticated FROM dcopilot_app;
                REVOKE USAGE ON SCHEMA public FROM dcopilot_app;
            END IF;
        END $$;
        """
    )
