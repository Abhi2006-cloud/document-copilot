"""
API Request and Response schemas for Chat Threads and Messages.
"""
from __future__ import annotations

import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ThreadCreateRequest(BaseModel):
    """Payload to create a new chat thread."""

    title: str | None = Field(default=None, max_length=512, description="Optional thread title")


class ThreadUpdateRequest(BaseModel):
    """Payload to update an existing thread's title."""

    title: str = Field(..., min_length=1, max_length=512, description="New thread title")


class MessageCreateRequest(BaseModel):
    """Payload to send a message in a chat thread."""

    content: str = Field(..., min_length=1, description="Analyst research question or prompt")


class ThreadResponse(BaseModel):
    """Chat thread summary response."""

    id: UUID
    user_id: UUID
    title: str | None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    model_config = {"from_attributes": True}


class CitationResponse(BaseModel):
    """Citation response associated with a message."""

    id: UUID
    chunk_id: UUID | None
    citation_index: int
    excerpt: str | None
    citation_metadata: dict
    created_at: datetime.datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Chat message response with nested citations."""

    id: UUID
    thread_id: UUID
    role: str
    content: str
    message_json: dict | None
    position: int
    created_at: datetime.datetime
    citations: list[CitationResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class DocumentResponse(BaseModel):
    """Uploaded document status and metadata response."""

    id: UUID
    user_id: UUID | None
    thread_id: UUID | None
    filename: str
    form_type: str
    status: str
    file_size_bytes: int
    chunk_count: int
    error_message: str | None = None
    created_at: datetime.datetime

    @classmethod
    def from_model(cls, doc: Any) -> DocumentResponse:
        meta = getattr(doc, "filing_metadata", None) or {}
        return cls(
            id=doc.id,
            user_id=doc.user_id,
            thread_id=doc.thread_id,
            filename=meta.get("original_filename") or doc.company_name or "Document",
            form_type=doc.form_type or "UPLOAD",
            status=meta.get("status", "ready"),
            file_size_bytes=meta.get("file_size_bytes", 0),
            chunk_count=meta.get("chunk_count", 0),
            error_message=meta.get("error_message"),
            created_at=doc.ingested_at,
        )
