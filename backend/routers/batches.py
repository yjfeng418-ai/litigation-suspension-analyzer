from fastapi import APIRouter, Depends, UploadFile, File, Form
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session

from database import get_db
from models.batch import Batch
from models.document import Document
from models.case_record import CaseRecord
from models.legal_basis import LegalBasis
from models.suspension_reason import SuspensionReason
from models.tag import Tag
from models.correction_log import CorrectionLog
from services.import_service import process_import, re_extract_document

router = APIRouter(prefix="/api/batches", tags=["batches"])


class CorrectionRequest(BaseModel):
    fields: dict = {}
    correction_status: str = ""
    correction_note: str = ""


@router.get("/")
def list_batches(db: Session = Depends(get_db)):
    batches = db.query(Batch).filter(Batch.deleted_at.is_(None)).order_by(Batch.imported_at.desc()).all()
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
    from datetime import datetime as dt
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()
    if batch:
        batch.deleted_at = dt.utcnow()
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
def list_documents(
    batch_id: int,
    status: str = "",
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.batch_id == batch_id)
        .order_by(Document.created_at.desc())
        .all()
    )
    result = []
    for d in docs:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == d.document_id).first()
        cstatus = case.correction_status if case else "未校对"
        if status and status != "全部" and cstatus != status:
            continue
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
            "correction_status": cstatus,
        })
    return result


@router.put("/documents/{document_id}/correct")
def correct_document(
    document_id: int,
    req: CorrectionRequest,
    db: Session = Depends(get_db),
):
    fields = req.fields
    correction_status = req.correction_status
    correction_note = req.correction_note
    case = db.query(CaseRecord).filter(CaseRecord.document_id == document_id).first()
    if not case:
        return {"error": "Case record not found"}

    editable_fields = [
        "court_name", "court_region", "court_level",
        "decision_date", "decision_year", "document_type",
        "cause_of_action", "procedure_stage",
        "plaintiff_or_applicant", "defendant_or_respondent",
        "decision_result", "case_number", "document_title",
        "application_subject",
    ]

    corrections_made = []

    for field_name, new_value in fields.items():
        if field_name not in editable_fields:
            continue
        old_value = getattr(case, field_name, None)
        old_str = str(old_value) if old_value is not None else ""
        new_str = str(new_value) if new_value is not None else ""
        if old_str == new_str:
            continue

        if field_name == "decision_date":
            from datetime import date as date_type
            if new_value:
                try:
                    new_value = date_type.fromisoformat(new_value)
                except (ValueError, TypeError):
                    continue

        setattr(case, field_name, new_value if new_value else None)

        log = CorrectionLog(
            case_id=case.case_id,
            field_name=field_name,
            old_value=old_str,
            new_value=new_str,
            correction_note=correction_note,
        )
        db.add(log)
        corrections_made.append(field_name)

    if correction_status and correction_status in ("未校对", "已修改", "存疑", "排除"):
        case.correction_status = correction_status

    db.commit()

    return {
        "corrected_fields": corrections_made,
        "correction_status": case.correction_status,
    }


@router.get("/documents/{document_id}")
def get_document_detail(document_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.document_id == document_id).first()
    if not doc:
        return {"error": "Document not found"}

    case = db.query(CaseRecord).filter(CaseRecord.document_id == document_id).first()
    legal_bases = []
    suspension_reason = None
    tags = []
    corrections = []
    if case:
        legal_bases = db.query(LegalBasis).filter(LegalBasis.case_id == case.case_id).all()
        suspension_reason = db.query(SuspensionReason).filter(SuspensionReason.case_id == case.case_id).first()
        tags = db.query(Tag).filter(Tag.case_id == case.case_id).all()
        corrections = (
            db.query(CorrectionLog)
            .filter(CorrectionLog.case_id == case.case_id)
            .order_by(CorrectionLog.corrected_at.desc())
            .all()
        )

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
            "application_subject": case.application_subject if case else None,
            "correction_status": case.correction_status if case else "未校对",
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
                "legal_basis_type": lb.legal_basis_type,
                "review_status": lb.review_status,
                "confidence_score": lb.confidence_score,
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
        "corrections": [
            {
                "correction_id": c.correction_id,
                "field_name": c.field_name,
                "old_value": c.old_value,
                "new_value": c.new_value,
                "corrected_at": c.corrected_at.isoformat() if c.corrected_at else None,
                "correction_note": c.correction_note,
            }
            for c in corrections
        ],
    }


@router.post("/documents/{document_id}/re-extract")
def re_extract(document_id: int, db: Session = Depends(get_db)):
    return re_extract_document(document_id, db)


@router.delete("/corrections/{correction_id}")
def undo_correction(correction_id: int, db: Session = Depends(get_db)):
    log = db.query(CorrectionLog).filter(CorrectionLog.correction_id == correction_id).first()
    if not log:
        return {"error": "Correction not found"}

    case = db.query(CaseRecord).filter(CaseRecord.case_id == log.case_id).first()
    if not case:
        return {"error": "Case not found"}

    old_val = log.old_value if log.old_value and log.old_value != "None" else None
    if log.field_name == "decision_date" and old_val:
        from datetime import date as date_type
        try:
            old_val = date_type.fromisoformat(old_val)
        except (ValueError, TypeError):
            pass
    elif log.field_name == "decision_year" and old_val:
        try:
            old_val = int(old_val)
        except (ValueError, TypeError):
            pass

    setattr(case, log.field_name, old_val)
    db.delete(log)
    db.commit()

    return {"undone": True, "field_name": log.field_name, "restored_value": str(old_val) if old_val else None}


@router.put("/{batch_id}/mark-all")
def mark_all_documents(
    batch_id: int,
    status: str = Form(...),
    db: Session = Depends(get_db),
):
    if status not in ("未校对", "已修改", "存疑", "排除"):
        return {"error": f"Invalid status: {status}"}

    docs = db.query(Document).filter(Document.batch_id == batch_id).all()
    count = 0
    for doc in docs:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == doc.document_id).first()
        if case and case.correction_status != status:
            case.correction_status = status
            count += 1
    db.commit()
    return {"updated": count, "status": status}


# -- Legal Basis CRUD --

def _build_full_citation(law_name: str, article: str, item: str) -> str:
    if not law_name:
        return f"第{article}条" if article else ""
    prefix = f"《{law_name}》"
    if article:
        prefix += f"第{article}条"
    if item:
        prefix += f"第{item}项"
    return prefix


@router.put("/legal-bases/{legal_basis_id}")
def update_legal_basis(legal_basis_id: int, body: dict, db: Session = Depends(get_db)):
    lb = db.query(LegalBasis).filter(LegalBasis.legal_basis_id == legal_basis_id).first()
    if not lb:
        return {"error": "Legal basis not found"}

    for field in ["original_law_name", "original_article_number", "original_item_number",
                  "legal_basis_type", "original_legal_text", "review_status"]:
        if field in body:
            setattr(lb, field, body[field])

    if "confidence_score" in body:
        lb.confidence_score = body["confidence_score"]

    # Auto-update law_version/normalized fields
    if body.get("original_law_name") or body.get("original_article_number"):
        norm = _normalize_article_simple(lb.original_law_name or "",
                                         lb.original_article_number or "",
                                         lb.original_item_number or "")
        if "law_version" not in body:
            lb.law_version = norm.get("law_version", lb.law_version)
        if "normalized_law_category" not in body:
            lb.normalized_law_category = norm.get("normalized_law_category", lb.normalized_law_category)
        if "is_within_153_system" not in body:
            lb.is_within_153_system = norm.get("is_within_153_system", lb.is_within_153_system)

    db.commit()
    db.refresh(lb)
    return {
        "legal_basis_id": lb.legal_basis_id,
        "original_law_name": lb.original_law_name,
        "original_article_number": lb.original_article_number,
        "original_item_number": lb.original_item_number,
        "legal_basis_type": lb.legal_basis_type,
        "review_status": lb.review_status,
        "confidence_score": lb.confidence_score,
        "full_citation": _build_full_citation(lb.original_law_name or "",
                                               lb.original_article_number or "",
                                               lb.original_item_number or ""),
    }


@router.delete("/legal-bases/{legal_basis_id}")
def delete_legal_basis(legal_basis_id: int, db: Session = Depends(get_db)):
    lb = db.query(LegalBasis).filter(LegalBasis.legal_basis_id == legal_basis_id).first()
    if not lb:
        return {"error": "Legal basis not found"}
    db.delete(lb)
    db.commit()
    return {"deleted": True, "legal_basis_id": legal_basis_id}


@router.post("/documents/{document_id}/legal-bases")
def create_legal_basis(document_id: int, body: dict, db: Session = Depends(get_db)):
    case = db.query(CaseRecord).filter(CaseRecord.document_id == document_id).first()
    if not case:
        return {"error": "Case record not found for this document"}

    lb = LegalBasis(
        case_id=case.case_id,
        original_law_name=body.get("original_law_name", ""),
        original_article_number=body.get("original_article_number"),
        original_item_number=body.get("original_item_number"),
        legal_basis_type=body.get("legal_basis_type", "unknown"),
        original_legal_text=body.get("original_legal_text", ""),
        review_status=body.get("review_status", "confirmed"),
        confidence_score=body.get("confidence_score", 1.0),
        decision_year=case.decision_year,
    )
    norm = _normalize_article_simple(body.get("original_law_name", ""),
                                      body.get("original_article_number") or "",
                                      body.get("original_item_number") or "")
    lb.law_version = norm.get("law_version")
    lb.normalized_law_category = norm.get("normalized_law_category")
    lb.is_within_153_system = norm.get("is_within_153_system")
    db.add(lb)
    db.commit()
    db.refresh(lb)
    return {
        "legal_basis_id": lb.legal_basis_id,
        "full_citation": _build_full_citation(lb.original_law_name or "",
                                               lb.original_article_number or "",
                                               lb.original_item_number or ""),
        "review_status": lb.review_status,
    }


@router.patch("/legal-bases/{legal_basis_id}/confirm")
def confirm_legal_basis(legal_basis_id: int, db: Session = Depends(get_db)):
    lb = db.query(LegalBasis).filter(LegalBasis.legal_basis_id == legal_basis_id).first()
    if not lb:
        return {"error": "Legal basis not found"}
    lb.review_status = "confirmed"
    db.commit()
    return {"legal_basis_id": legal_basis_id, "review_status": "confirmed"}


def _normalize_article_simple(law_name: str, article: str, item: str) -> dict:
    """Lightweight version for manual corrections — no heavy LAW_ARTICLE_MAP dependency."""
    import json, os
    map_path = os.path.join(os.path.dirname(__file__), "..", "services", "data", "law_article_map.json")
    is_153 = False
    law_version = ""
    out_type = None
    current_art = article
    if os.path.exists(map_path):
        with open(map_path, "r", encoding="utf-8") as f:
            amap = json.load(f).get("article_to_current_153", {})
        if article in amap:
            info = amap[article]
            is_153 = info.get("is_153_equivalent", False)
            current_art = "153"
            law_version = info.get("law", "")
    elif "民事诉讼法" in law_name and article == "153":
        is_153 = True
    return {
        "is_within_153_system": is_153,
        "law_version": law_version,
        "normalized_law_category": "民诉法诉讼中止一般条款" if is_153 else "",
    }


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
