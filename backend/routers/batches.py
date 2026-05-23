from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models.batch import Batch
from models.document import Document
from models.case_record import CaseRecord
from models.legal_basis import LegalBasis
from models.suspension_reason import SuspensionReason
from models.tag import Tag
from services.import_service import process_import, re_extract_document

router = APIRouter(prefix="/api/batches", tags=["batches"])


@router.get("/")
def list_batches(db: Session = Depends(get_db)):
    batches = db.query(Batch).order_by(Batch.imported_at.desc()).all()
    return batches


@router.get("/{batch_id}")
def get_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()
    return batch


@router.post("/")
def create_batch(
    batch_name: str = Form(...),
    source_platform: str = Form(""),
    search_keywords: str = Form(""),
    notes: str = Form(""),
    db: Session = Depends(get_db),
):
    batch = Batch(
        batch_name=batch_name,
        source_platform=source_platform,
        search_keywords=search_keywords,
        notes=notes,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


@router.delete("/{batch_id}")
def delete_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()
    if batch:
        db.delete(batch)
        db.commit()
    return {"deleted": True}


MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB per file

@router.post("/{batch_id}/upload")
async def upload_files(
    batch_id: int,
    files: list[UploadFile] = File(...),
    source_platform: str = Form(""),
    db: Session = Depends(get_db),
):
    file_data = []
    for f in files:
        content = await f.read()
        if len(content) > MAX_FILE_SIZE:
            return {"error": f"File {f.filename} exceeds 100MB limit"}
        file_data.append((f.filename or "unknown", content, source_platform))

    results = process_import(batch_id, file_data, db)
    return results


@router.get("/{batch_id}/documents")
def list_documents(batch_id: int, db: Session = Depends(get_db)):
    docs = (
        db.query(Document)
        .filter(Document.batch_id == batch_id)
        .order_by(Document.created_at.desc())
        .all()
    )
    result = []
    for d in docs:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == d.document_id).first()
        result.append({
            "document_id": d.document_id,
            "batch_id": d.batch_id,
            "file_name": d.file_name,
            "file_type": d.file_type,
            "file_size": d.file_size,
            "import_status": d.import_status,
            "error_message": d.error_message,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "case_number": case.case_number if case else None,
            "court_name": case.court_name if case else None,
            "court_region": case.court_region if case else None,
            "decision_year": case.decision_year if case else None,
            "document_type": case.document_type if case else None,
            "procedure_stage": case.procedure_stage if case else None,
        })
    return result


@router.get("/documents/{document_id}")
def get_document_detail(document_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.document_id == document_id).first()
    if not doc:
        return {"error": "Document not found"}

    case = db.query(CaseRecord).filter(CaseRecord.document_id == document_id).first()
    legal_bases = []
    suspension_reason = None
    tags = []
    if case:
        legal_bases = db.query(LegalBasis).filter(LegalBasis.case_id == case.case_id).all()
        suspension_reason = db.query(SuspensionReason).filter(SuspensionReason.case_id == case.case_id).first()
        tags = db.query(Tag).filter(Tag.case_id == case.case_id).all()

    return {
        "document": {
            "document_id": doc.document_id,
            "batch_id": doc.batch_id,
            "file_name": doc.file_name,
            "file_type": doc.file_type,
            "file_size": doc.file_size,
            "original_text": doc.original_text,
            "import_status": doc.import_status,
            "error_message": doc.error_message,
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
        },
        "case_record": {
            "case_id": case.case_id if case else None,
            "case_number": case.case_number if case else None,
            "court_name": case.court_name if case else None,
            "court_region": case.court_region if case else None,
            "court_level": case.court_level if case else None,
            "decision_date": case.decision_date.isoformat() if case and case.decision_date else None,
            "decision_year": case.decision_year if case else None,
            "document_title": case.document_title if case else None,
            "document_type": case.document_type if case else None,
            "cause_of_action": case.cause_of_action if case else None,
            "procedure_stage": case.procedure_stage if case else None,
            "plaintiff_or_applicant": case.plaintiff_or_applicant if case else None,
            "defendant_or_respondent": case.defendant_or_respondent if case else None,
            "decision_result": case.decision_result if case else None,
            "is_suspension_related": case.is_suspension_related if case else None,
        } if case else None,
        "legal_bases": [
            {
                "legal_basis_id": lb.legal_basis_id,
                "original_legal_text": lb.original_legal_text,
                "original_law_name": lb.original_law_name,
                "original_article_number": lb.original_article_number,
                "original_item_number": lb.original_item_number,
                "normalized_law_category": lb.normalized_law_category,
                "current_equivalent_article": lb.current_equivalent_article,
                "current_equivalent_item": lb.current_equivalent_item,
                "is_within_153_system": lb.is_within_153_system,
                "outside_153_basis_type": lb.outside_153_basis_type,
                "law_version": lb.law_version,
            }
            for lb in legal_bases
        ],
        "suspension_reason": {
            "primary_reason": suspension_reason.primary_reason,
            "primary_reason_code": suspension_reason.primary_reason_code,
            "secondary_reason": suspension_reason.secondary_reason,
            "related_case_type": suspension_reason.related_case_type,
            "confidence_score": suspension_reason.confidence_score,
            "extraction_method": suspension_reason.extraction_method,
        } if suspension_reason else None,
        "tags": [
            {"tag_name": t.tag_name, "tag_type": t.tag_type, "confidence_score": t.confidence_score}
            for t in tags
        ],
    }


@router.post("/documents/{document_id}/re-extract")
def re_extract(document_id: int, db: Session = Depends(get_db)):
    return re_extract_document(document_id, db)


@router.put("/{batch_id}")
def update_batch(
    batch_id: int,
    batch_name: str = Form(None),
    notes: str = Form(None),
    db: Session = Depends(get_db),
):
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()
    if not batch:
        return {"error": "Batch not found"}
    if batch_name is not None:
        batch.batch_name = batch_name
    if notes is not None:
        batch.notes = notes
    db.commit()
    return batch
