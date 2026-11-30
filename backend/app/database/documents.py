"""
Database operations for source documents and document chunks.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.models import DocumentChunk, SourceDocument
from app.ingest.schemas import ChunkData, ParsedDocument


def upsert_source_document(db: Session, doc: ParsedDocument) -> SourceDocument:
    """
    Insert or update a source document by its unique accession number.

    Idempotent: Re-ingesting a filing updates its metadata without creating duplicates.
    """
    stmt = select(SourceDocument).where(
        SourceDocument.accession_number == doc.accession_number
    )
    existing = db.scalars(stmt).first()

    if existing:
        existing.ticker = doc.ticker
        existing.company_name = doc.company_name
        existing.form_type = doc.form_type
        existing.filing_date = doc.filing_date
        existing.report_date = doc.report_date
        existing.source_url = doc.source_url
        existing.content_markdown = doc.content_markdown
        existing.filing_metadata = doc.filing_metadata
        db.commit()
        db.refresh(existing)
        return existing

    record = SourceDocument(
        accession_number=doc.accession_number,
        ticker=doc.ticker,
        company_name=doc.company_name,
        form_type=doc.form_type,
        filing_date=doc.filing_date,
        report_date=doc.report_date,
        source_url=doc.source_url,
        content_markdown=doc.content_markdown,
        filing_metadata=doc.filing_metadata,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def store_document_chunks(
    db: Session,
    document_id: UUID,
    chunks: list[ChunkData],
    embeddings: list[list[float]],
) -> int:
    """
    Persist chunks and their vector embeddings for a given source document.

    Deletes any existing chunks for the document to guarantee idempotency.
    The generated search_vector column is populated automatically by Postgres.
    """
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"Chunks count ({len(chunks)}) and embeddings count ({len(embeddings)}) must match"
        )

    # Clean existing chunks for this document if re-ingesting
    del_stmt = delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
    db.execute(del_stmt)

    chunk_models: list[DocumentChunk] = []
    for chunk, embedding in zip(chunks, embeddings, strict=True):
        model = DocumentChunk(
            document_id=document_id,
            chunk_index=chunk.chunk_index,
            chunk_text=chunk.chunk_text,
            token_count=chunk.token_count,
            embedding=embedding,
            chunk_metadata=chunk.chunk_metadata,
        )
        chunk_models.append(model)

    db.add_all(chunk_models)
    db.commit()
    return len(chunk_models)


def get_document_by_accession(
    db: Session, accession_number: str
) -> SourceDocument | None:
    """Retrieve a source document by its SEC accession number."""
    stmt = select(SourceDocument).where(
        SourceDocument.accession_number == accession_number
    )
    return db.scalars(stmt).first()


def count_corpus(db: Session) -> dict[str, int]:
    """Return total counts of ingested documents and chunks."""
    doc_count = db.scalar(select(func.count(SourceDocument.id))) or 0
    chunk_count = db.scalar(select(func.count(DocumentChunk.id))) or 0
    return {"documents": doc_count, "chunks": chunk_count}


def create_user_document(
    db: Session,
    user_id: UUID,
    filename: str,
    content_markdown: str,
    file_size_bytes: int,
    mime_type: str,
    thread_id: UUID | None = None,
    form_type: str = "UPLOAD",
    ticker: str = "USER",
) -> SourceDocument:
    """
    Create a private user-uploaded document record.
    Generates a unique accession number prefixed with 'DOC-'.
    """
    import datetime
    import uuid

    accession = f"DOC-{uuid.uuid4().hex[:32]}"
    now_iso = datetime.datetime.now(datetime.timezone.utc).date().isoformat()

    doc = SourceDocument(
        user_id=user_id,
        thread_id=thread_id,
        accession_number=accession,
        ticker=ticker.upper()[:16],
        company_name=filename[:256],
        form_type=form_type[:16],
        filing_date=now_iso,
        report_date=now_iso,
        source_url=None,
        content_markdown=content_markdown,
        filing_metadata={
            "original_filename": filename,
            "file_size_bytes": file_size_bytes,
            "mime_type": mime_type,
            "status": "processing",
            "chunk_count": 0,
            "error_message": None,
        },
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def list_user_documents(
    db: Session,
    user_id: UUID,
    thread_id: UUID | None = None,
) -> list[SourceDocument]:
    """List documents uploaded by the user, optionally filtered by thread."""
    stmt = (
        select(SourceDocument)
        .where(SourceDocument.user_id == user_id)
        .order_by(SourceDocument.ingested_at.desc())
    )
    if thread_id is not None:
        stmt = stmt.where(
            (SourceDocument.thread_id == thread_id) | (SourceDocument.thread_id.is_(None))
        )
    return list(db.scalars(stmt).all())


def get_user_document(
    db: Session,
    document_id: UUID,
    user_id: UUID,
) -> SourceDocument | None:
    """Retrieve a single document owned by the specified user."""
    stmt = select(SourceDocument).where(
        SourceDocument.id == document_id,
        SourceDocument.user_id == user_id,
    )
    return db.scalars(stmt).first()


def delete_user_document(
    db: Session,
    document_id: UUID,
    user_id: UUID,
) -> bool:
    """Delete a user document and cascade to its chunks. Returns True if deleted."""
    doc = get_user_document(db, document_id=document_id, user_id=user_id)
    if doc is None:
        return False
    # Explicitly delete chunks first for database engines without automatic cascade
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
    db.delete(doc)
    db.commit()
    return True


def update_document_status(
    db: Session,
    document_id: UUID,
    status: str,
    chunk_count: int = 0,
    error_message: str | None = None,
) -> None:
    """Update ingestion processing status and metadata for a document."""
    doc = db.get(SourceDocument, document_id)
    if not doc:
        return
    # Shallow copy JSONB dict to ensure SQLAlchemy detects modification
    meta = dict(doc.filing_metadata or {})
    meta["status"] = status
    meta["chunk_count"] = chunk_count
    meta["error_message"] = error_message
    doc.filing_metadata = meta
    db.commit()
    db.refresh(doc)
