"""Add user document ownership, thread scoping, and isolated RLS policies.

Revision ID: 004
Revises: 003
Create Date: 2026-11-20

Applies:
  - Adds user_id and thread_id columns with foreign keys to source_documents.
  - Grants SELECT, INSERT, UPDATE, DELETE on source_documents and document_chunks to 'authenticated'.
  - Upgrades RLS on source_documents so authenticated users can view shared reference filings
    (user_id IS NULL) and their own uploaded documents (user_id = auth.uid()), while strictly
    isolating write/delete actions to their own documents.
  - Upgrades RLS on document_chunks with cascaded document ownership checks.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    # 1. Add columns to source_documents
    op.add_column(
        "source_documents",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "source_documents",
        sa.Column(
            "thread_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_threads.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index("ix_source_documents_user_id", "source_documents", ["user_id"])
    op.create_index("ix_source_documents_thread_id", "source_documents", ["thread_id"])

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # 2. Grant CRUD table permissions to authenticated role for user documents
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON source_documents TO authenticated;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON document_chunks TO authenticated;")

    # 3. Replace read-only corpus policies with user-isolated + shared reference policies
    op.execute('DROP POLICY IF EXISTS "documents_select_authenticated" ON source_documents;')
    op.execute('DROP POLICY IF EXISTS "chunks_select_authenticated" ON document_chunks;')

    # source_documents policies
    op.execute(
        """
        CREATE POLICY "documents_select_user_or_public"
        ON source_documents FOR SELECT
        TO authenticated
        USING (user_id = auth.uid() OR user_id IS NULL);
        """
    )
    op.execute(
        """
        CREATE POLICY "documents_insert_own"
        ON source_documents FOR INSERT
        TO authenticated
        WITH CHECK (user_id = auth.uid());
        """
    )
    op.execute(
        """
        CREATE POLICY "documents_update_own"
        ON source_documents FOR UPDATE
        TO authenticated
        USING (user_id = auth.uid())
        WITH CHECK (user_id = auth.uid());
        """
    )
    op.execute(
        """
        CREATE POLICY "documents_delete_own"
        ON source_documents FOR DELETE
        TO authenticated
        USING (user_id = auth.uid());
        """
    )

    # document_chunks policies
    op.execute(
        """
        CREATE POLICY "chunks_select_user_or_public"
        ON document_chunks FOR SELECT
        TO authenticated
        USING (
            EXISTS (
                SELECT 1 FROM source_documents
                WHERE source_documents.id = document_chunks.document_id
                  AND (source_documents.user_id = auth.uid() OR source_documents.user_id IS NULL)
            )
        );
        """
    )
    op.execute(
        """
        CREATE POLICY "chunks_insert_own"
        ON document_chunks FOR INSERT
        TO authenticated
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM source_documents
                WHERE source_documents.id = document_chunks.document_id
                  AND source_documents.user_id = auth.uid()
            )
        );
        """
    )
    op.execute(
        """
        CREATE POLICY "chunks_update_own"
        ON document_chunks FOR UPDATE
        TO authenticated
        USING (
            EXISTS (
                SELECT 1 FROM source_documents
                WHERE source_documents.id = document_chunks.document_id
                  AND source_documents.user_id = auth.uid()
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM source_documents
                WHERE source_documents.id = document_chunks.document_id
                  AND source_documents.user_id = auth.uid()
            )
        );
        """
    )
    op.execute(
        """
        CREATE POLICY "chunks_delete_own"
        ON document_chunks FOR DELETE
        TO authenticated
        USING (
            EXISTS (
                SELECT 1 FROM source_documents
                WHERE source_documents.id = document_chunks.document_id
                  AND source_documents.user_id = auth.uid()
            )
        );
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute('DROP POLICY IF EXISTS "chunks_delete_own" ON document_chunks;')
        op.execute('DROP POLICY IF EXISTS "chunks_update_own" ON document_chunks;')
        op.execute('DROP POLICY IF EXISTS "chunks_insert_own" ON document_chunks;')
        op.execute('DROP POLICY IF EXISTS "chunks_select_user_or_public" ON document_chunks;')

        op.execute('DROP POLICY IF EXISTS "documents_delete_own" ON source_documents;')
        op.execute('DROP POLICY IF EXISTS "documents_update_own" ON source_documents;')
        op.execute('DROP POLICY IF EXISTS "documents_insert_own" ON source_documents;')
        op.execute('DROP POLICY IF EXISTS "documents_select_user_or_public" ON source_documents;')

        op.execute(
            """
            CREATE POLICY "documents_select_authenticated"
            ON source_documents FOR SELECT
            TO authenticated
            USING (true);
            """
        )
        op.execute(
            """
            CREATE POLICY "chunks_select_authenticated"
            ON document_chunks FOR SELECT
            TO authenticated
            USING (true);
            """
        )
        op.execute("REVOKE INSERT, UPDATE, DELETE ON source_documents FROM authenticated;")
        op.execute("REVOKE INSERT, UPDATE, DELETE ON document_chunks FROM authenticated;")

    op.drop_index("ix_source_documents_thread_id", "source_documents")
    op.drop_index("ix_source_documents_user_id", "source_documents")
    op.drop_column("source_documents", "thread_id")
    op.drop_column("source_documents", "user_id")
