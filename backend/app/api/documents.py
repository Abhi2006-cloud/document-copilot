"""
API router for user document upload, listing, and lifecycle management.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.schemas import DocumentResponse
from app.auth.dependencies import get_authenticated_db, get_current_user
from app.auth.schemas import AuthenticatedUser
from app.database.chats import get_thread_by_id
from app.database.documents import (
    delete_user_document,
    get_user_document,
    list_user_documents,
)
from app.ingest.service import process_upload_and_ingest

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    thread_id: UUID | None = Form(None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_authenticated_db),
) -> DocumentResponse:
    """
    Secure authenticated document upload endpoint.

    Validates file type, size, and content, creates the document record,
    generates chunk passages, and embeds them for hybrid retrieval.
    """
    # If thread_id is provided, verify it belongs to the authenticated user
    if thread_id is not None:
        thread = get_thread_by_id(db, thread_id=thread_id, user_id=user.id)
        if thread is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Specified thread not found or unauthorized.",
            )

    content_bytes = await file.read()
    filename = file.filename or "uploaded_document.txt"

    doc = process_upload_and_ingest(
        db=db,
        user_id=user.id,
        filename=filename,
        content_bytes=content_bytes,
        thread_id=thread_id,
    )

    return DocumentResponse.from_model(doc)


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    thread_id: UUID | None = Query(None, description="Optional thread ID filter"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_authenticated_db),
) -> list[DocumentResponse]:
    """List documents uploaded by the authenticated user."""
    docs = list_user_documents(db, user_id=user.id, thread_id=thread_id)
    return [DocumentResponse.from_model(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_authenticated_db),
) -> DocumentResponse:
    """Get metadata and ingestion status for a specific user document."""
    doc = get_user_document(db, document_id=document_id, user_id=user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or unauthorized.",
        )
    return DocumentResponse.from_model(doc)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_authenticated_db),
) -> None:
    """Delete a user document and its associated chunks."""
    deleted = delete_user_document(db, document_id=document_id, user_id=user.id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or unauthorized.",
        )
