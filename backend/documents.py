import uuid

from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import User, Document
from ingestion import extract_text, create_chunks
from vector_store import store_chunks


router = APIRouter(
    prefix="/documents",
    tags=["Documents"]
)

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "storage" / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/upload")
async def upload_document(
    user_id: int = Form(...),
    doc_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="Student not found"
        )

    allowed_types = ["syllabus", "notes", "past_papers"]

    if doc_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail="Invalid document type"
        )

    extension = Path(file.filename or "").suffix.lower()

    if extension not in [".pdf", ".txt"]:
        raise HTTPException(
            status_code=400,
            detail="Only PDF and TXT files are supported"
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty"
        )

    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="File size must not exceed 10 MB"
        )

    stored_filename = f"{uuid.uuid4().hex}{extension}"

    file_path = UPLOAD_DIR / stored_filename

    try:

        file_path.write_bytes(content)

        # Step 1: Extract text
        pages = extract_text(file_path)

        if not pages:
            raise ValueError("No readable text found")

        # Step 2: Create chunks
        chunks = create_chunks(
            pages,
            file.filename,
            doc_type
        )

        if not chunks:
            raise ValueError("No text chunks generated")

        # Step 3: Create database record
        new_document = Document(
            user_id=user_id,
            filename=file.filename,
            doc_type=doc_type,
            file_path=str(file_path)
        )

        db.add(new_document)
        db.flush()

        # Step 4: Store chunks in ChromaDB
        stored_count = store_chunks(
            chunks,
            user_id,
            new_document.id
        )

        # Step 5: Commit database
        db.commit()
        db.refresh(new_document)

        return {
            "message": "Document uploaded and indexed successfully",
            "document_id": new_document.id,
            "filename": file.filename,
            "document_type": doc_type,
            "total_pages": len(pages),
            "total_chunks": len(chunks),
            "indexed_chunks": stored_count
        }

    except Exception as error:

        db.rollback()

        if file_path.exists():
            file_path.unlink()

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


@router.get("/{user_id}")
def get_documents(
    user_id: int,
    db: Session = Depends(get_db)
):

    documents = db.query(Document).filter(
        Document.user_id == user_id
    ).all()

    return documents