"""
Document ingestion service: validation, text parsing, chunking, and embedding.
"""
from __future__ import annotations

import os
import re
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.database.documents import (
    create_user_document,
    store_document_chunks,
    update_document_status,
)
from app.database.models import SourceDocument
from app.ingest.chunker import DocumentChunker
from app.ingest.embedder import EmbeddingGenerator
from app.ingest.parser import parse_sec_html
from app.ingest.schemas import ParsedDocument

logger = structlog.get_logger(__name__)

# Allowed file extensions and corresponding MIME types
ALLOWED_EXTENSIONS: dict[str, str] = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".json": "application/json",
}

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MIN_CONTENT_LENGTH = 10  # Minimum readable characters


def validate_uploaded_file(
    filename: str,
    content_bytes: bytes,
    max_size: int = MAX_FILE_SIZE_BYTES,
) -> tuple[str, str]:
    """
    Validate uploaded file format, size, content integrity, and encoding.

    Returns:
      tuple of (clean_text, mime_type)

    Raises:
      HTTPException (400 or 413) on validation failure.
    """
    if not filename or "." not in filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is missing or lacks a valid extension.",
        )

    _, ext = os.path.splitext(filename.lower())
    if ext not in ALLOWED_EXTENSIONS:
        allowed_list = ", ".join(ALLOWED_EXTENSIONS.keys())
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed types: {allowed_list}",
        )

    if len(content_bytes) > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_size // (1024 * 1024)} MB.",
        )

    if len(content_bytes) < MIN_CONTENT_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File is empty or contains insufficient content.",
        )

    # Check for binary null bytes indicative of non-text files (e.g. executables, raw images)
    sample = content_bytes[:min(8000, len(content_bytes))]
    if b"\x00" in sample:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Binary or corrupted file detected. Only text-based formats are supported.",
        )

    # Decode bytes to text
    try:
        decoded_text = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            # Fallback to Latin-1
            decoded_text = content_bytes.decode("latin-1")
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unable to decode text file. Ensure valid UTF-8 encoding: {e}",
            ) from e

    # Content normalization
    mime_type = ALLOWED_EXTENSIONS[ext]
    if ext in (".html", ".htm"):
        clean_text = parse_sec_html(decoded_text)
    else:
        # Standardize line breaks and trim excessive whitespace
        clean_text = decoded_text.replace("\r\n", "\n").replace("\r", "\n")
        clean_text = re.sub(r"\n{3,}", "\n\n", clean_text).strip()

    if len(clean_text) < MIN_CONTENT_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parsed text content contains insufficient readable characters.",
        )

    return clean_text, mime_type


def ingest_user_document(
    db: Session,
    document_id: UUID,
    embedder: EmbeddingGenerator | None = None,
) -> int:
    """
    Chunk, embed, and index an existing SourceDocument.
    Updates document status to 'ready' or 'failed'.

    Returns:
      number of chunks persisted.
    """
    doc = db.get(SourceDocument, document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found.")

    logger.info("Ingesting user document", document_id=str(document_id), filename=doc.company_name)

    try:
        parsed_doc = ParsedDocument(
            accession_number=doc.accession_number,
            ticker=doc.ticker or "USER",
            company_name=doc.company_name or "Uploaded Document",
            form_type=doc.form_type or "UPLOAD",
            filing_date=doc.filing_date or "",
            report_date=doc.report_date or "",
            source_url=doc.source_url or "",
            content_markdown=doc.content_markdown or "",
            filing_metadata=doc.filing_metadata or {},
        )

        chunker = DocumentChunker()
        chunks = chunker.chunk_document(parsed_doc)

        if not chunks:
            raise ValueError("Document yielded 0 chunks.")

        chunk_texts = [c.chunk_text for c in chunks]
        gen = embedder or EmbeddingGenerator()
        embeddings = gen.generate_embeddings(chunk_texts)

        persisted_count = store_document_chunks(
            db=db,
            document_id=doc.id,
            chunks=chunks,
            embeddings=embeddings,
        )

        update_document_status(
            db=db,
            document_id=doc.id,
            status="ready",
            chunk_count=persisted_count,
            error_message=None,
        )
        logger.info(
            "User document ingestion completed",
            document_id=str(document_id),
            chunks=persisted_count,
        )
        return persisted_count

    except Exception as exc:
        err_msg = str(exc)
        logger.error(
            "User document ingestion failed",
            document_id=str(document_id),
            error=err_msg,
        )
        db.rollback()
        # Clean up any partial chunks to guarantee zero partial indexing
        try:
            from sqlalchemy import delete
            from app.database.models import DocumentChunk
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            db.commit()
        except Exception:
            db.rollback()

        update_document_status(
            db=db,
            document_id=doc.id,
            status="failed",
            chunk_count=0,
            error_message=err_msg,
        )
        raise


def process_upload_and_ingest(
    db: Session,
    user_id: UUID,
    filename: str,
    content_bytes: bytes,
    thread_id: UUID | None = None,
    embedder: EmbeddingGenerator | None = None,
    raise_on_error: bool = False,
) -> SourceDocument:
    """
    End-to-end upload validation, document creation, chunking, and embedding.
    """
    clean_text, mime_type = validate_uploaded_file(
        filename=filename,
        content_bytes=content_bytes,
    )

    doc = create_user_document(
        db=db,
        user_id=user_id,
        filename=filename,
        content_markdown=clean_text,
        file_size_bytes=len(content_bytes),
        mime_type=mime_type,
        thread_id=thread_id,
    )

    try:
        ingest_user_document(
            db=db,
            document_id=doc.id,
            embedder=embedder,
        )
    except Exception:
        if raise_on_error:
            raise

    db.refresh(doc)
    return doc
