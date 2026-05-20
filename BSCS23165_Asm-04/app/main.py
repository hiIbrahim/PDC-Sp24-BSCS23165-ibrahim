import asyncio
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel


STUDENT_ID = "BSCS-23165"

app = FastAPI(title="StudySync Part 3 - Optimistic Locking Demo")


@app.middleware("http")
async def add_student_id_header(request: Request, call_next):
    """
    Required by the assignment:
    Every API response must include:
    X-Student-ID: [BSCS-23165]
    """
    response = await call_next(request)
    response.headers["X-Student-ID"] = STUDENT_ID
    return response


@dataclass
class Document:
    id: int
    title: str
    content: str
    version: int = 1


class DocumentUpdateNaive(BaseModel):
    content: str


class DocumentUpdateSafe(BaseModel):
    content: str
    expected_version: int


# Minimal in-memory database for the demo.
# In a real FastAPI app, this would be a database table row.
documents: dict[int, Document] = {
    1: Document(
        id=1,
        title="Shared Notes",
        content="Original notes",
        version=1,
    )
}

# This lock protects the check-and-update step.
# In a real database, you would usually do this atomically with:
#
# UPDATE documents
# SET content = :content, version = version + 1
# WHERE id = :id AND version = :expected_version;
#
# If rows_affected == 0, return 409 Conflict.
document_lock = asyncio.Lock()


def serialize_document(doc: Document) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "content": doc.content,
        "version": doc.version,
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/test/reset")
async def reset_document():
    """
    Resets the document so tests and demos are repeatable.
    """
    documents[1] = Document(
        id=1,
        title="Shared Notes",
        content="Original notes",
        version=1,
    )

    return serialize_document(documents[1])


@app.get("/documents/{document_id}")
async def get_document(document_id: int):
    """
    Reads a document.

    The response includes the current version.
    The frontend must keep this version and send it back during updates.
    """
    doc = documents.get(document_id)

    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    return serialize_document(doc)


@app.put("/naive/documents/{document_id}")
async def update_document_naive(document_id: int, update: DocumentUpdateNaive):
    """
    BEFORE FIX:

    This endpoint demonstrates the Lost Update anomaly.

    Example:
    - User A reads version 1.
    - User B reads version 1.
    - User A saves changes.
    - User B saves changes.
    - Both requests return 200 OK.
    - User B's save silently overwrites User A's save.
    """

    doc = documents.get(document_id)

    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    # Artificial delay makes the race condition easy to reproduce.
    await asyncio.sleep(0.2)

    doc.content = update.content
    doc.version += 1

    return {
        "message": "Document updated naively. Another user's edit may have been overwritten.",
        "document": serialize_document(doc),
    }


@app.put("/safe/documents/{document_id}")
async def update_document_safe(document_id: int, update: DocumentUpdateSafe):
    """
    AFTER FIX:

    This endpoint uses Optimistic Locking.

    The client must send the document version it originally read.

    If the current server version does not match expected_version,
    the server rejects the update with HTTP 409 Conflict instead of
    silently overwriting another user's work.
    """

    async with document_lock:
        doc = documents.get(document_id)

        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found")

        if update.expected_version != doc.version:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "Version conflict",
                    "message": "Document was changed by another user. Refresh before saving.",
                    "current_document": serialize_document(doc),
                },
            )

        # This represents the atomic update section.
        await asyncio.sleep(0.2)

        doc.content = update.content
        doc.version += 1

        return {
            "message": "Document updated safely using optimistic locking.",
            "document": serialize_document(doc),
        }