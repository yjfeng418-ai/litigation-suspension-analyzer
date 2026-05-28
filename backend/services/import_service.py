import os
from typing import Callable

from sqlalchemy.orm import Session

from models.batch import Batch
from models.document import Document
from models.case_record import CaseRecord
from models.legal_basis import LegalBasis
from models.suspension_reason import SuspensionReason
from models.tag import Tag
from services.file_handler import (
    save_upload,
    get_file_hash,
    detect_file_type,
    is_supported,
    is_zip,
    extract_zip,
)
from services.text_extractor import extract_text
from services.field_extractor import extract_all_fields


def process_import(
    batch_id: int,
    files: list[tuple[str, bytes, str]],
    db: Session,
    progress_callback: Callable[[int, int], None] = None,
) -> dict:
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()
    if not batch:
        return {"error": "Batch not found"}

    results = {
        "total": len(files),
        "success": 0,
        "failed": 0,
        "duplicate": 0,
        "unsupported": 0,
        "errors": [],
    }

    all_hash_map = {
        d.file_hash: d
        for d in db.query(Document)
        .join(Batch, Document.batch_id == Batch.batch_id)
        .filter(Document.file_hash.isnot(None))
        .filter(Batch.deleted_at.is_(None))
        .all()
    }

    expanded_files = []
    for original_name, content, source_platform in files:
        file_type = detect_file_type(original_name)

        if is_zip(original_name):
            zip_path = save_upload(content, original_name)
            try:
                extracted_paths = extract_zip(zip_path)
                for ep in extracted_paths:
                    extracted_name = os.path.basename(ep)
                    ext_type = detect_file_type(extracted_name)
                    with open(ep, "rb") as f:
                        expanded_files.append((extracted_name, f.read(), source_platform, ext_type))
            except Exception as e:
                results["failed"] += 1
                results["errors"].append({"file": original_name, "error": f"ZIP extraction failed: {str(e)}"})
            continue

        if not is_supported(original_name):
            results["unsupported"] += 1
            continue

        expanded_files.append((original_name, content, source_platform, file_type))

    for filename, content, source_platform, file_type in expanded_files:
        try:
            file_path = save_upload(content, filename)
            file_hash = get_file_hash(file_path)

            if file_hash in all_hash_map:
                results["duplicate"] += 1
                continue

            text = extract_text(file_path, file_type)

            doc = Document(
                batch_id=batch_id,
                file_name=filename,
                file_type=file_type,
                file_size=os.path.getsize(file_path),
                file_hash=file_hash,
                source_platform=source_platform or batch.source_platform or "",
                original_file_path=file_path,
                original_text=text,
                import_status="imported",
            )
            db.add(doc)
            db.flush()

            fields = extract_all_fields(text, filename)

            case_record = CaseRecord(
                document_id=doc.document_id,
                case_number=fields.get("case_number"),
                court_name=fields.get("court_name"),
                court_region=fields.get("court_region"),
                court_level=fields.get("court_level"),
                decision_date=fields.get("decision_date"),
                decision_year=fields.get("decision_year"),
                document_title=fields.get("document_title"),
                document_type=fields.get("document_type"),
                cause_of_action=fields.get("cause_of_action"),
                procedure_stage=fields.get("procedure_stage"),
                plaintiff_or_applicant=fields.get("plaintiff_or_applicant"),
                defendant_or_respondent=fields.get("defendant_or_respondent"),
                decision_result=fields.get("decision_result"),
                is_suspension_related=fields.get("is_suspension_related", True),
                application_subject=fields.get("application_subject"),
            )
            db.add(case_record)
            db.flush()

            for lb in fields.get("legal_basis", []):
                legal = LegalBasis(
                    case_id=case_record.case_id,
                    original_legal_text=lb.get("original_legal_text"),
                    original_law_name=lb.get("original_law_name"),
                    original_article_number=lb.get("original_article_number"),
                    original_item_number=lb.get("original_item_number"),
                    decision_year=fields.get("decision_year"),
                    law_version=lb.get("law_version"),
                    normalized_law_category=lb.get("normalized_law_category"),
                    current_equivalent_article=lb.get("current_equivalent_article"),
                    current_equivalent_item=lb.get("current_equivalent_item"),
                    is_within_153_system=lb.get("is_within_153_system"),
                    outside_153_basis_type=lb.get("outside_153_basis_type"),
                    legal_basis_type=lb.get("legal_basis_type", "unknown"),
                    review_status="confirmed" if lb.get("is_complete") else "pending",
                )
                db.add(legal)

            sr_data = fields.get("suspension_reason", {})
            if sr_data and sr_data.get("primary_reason_code"):
                sr = SuspensionReason(
                    case_id=case_record.case_id,
                    primary_reason=sr_data.get("primary_reason"),
                    primary_reason_code=sr_data.get("primary_reason_code"),
                    secondary_reason=sr_data.get("secondary_reason"),
                    related_case_type=sr_data.get("related_case_type"),
                    confidence_score=sr_data.get("confidence_score"),
                    extraction_method=sr_data.get("extraction_method"),
                )
                db.add(sr)

            for tag_data in sr_data.get("tags", []):
                tag = Tag(
                    case_id=case_record.case_id,
                    tag_name=tag_data.get("tag_name"),
                    tag_type=tag_data.get("tag_type", "auto"),
                    confidence_score=tag_data.get("confidence_score", 1.0),
                )
                db.add(tag)

            all_hash_map[file_hash] = doc
            results["success"] += 1
        except Exception as e:
            results["failed"] += 1
            results["errors"].append({"file": filename, "error": str(e)})

    db.commit()

    batch.total_files = (batch.total_files or 0) + results["success"]
    batch.success_count = (batch.success_count or 0) + results["success"]
    batch.failed_count = (batch.failed_count or 0) + results["failed"]
    batch.duplicate_count = (batch.duplicate_count or 0) + results["duplicate"]
    db.commit()

    return results


def re_extract_document(document_id: int, db: Session) -> dict:
    doc = db.query(Document).filter(Document.document_id == document_id).first()
    if not doc:
        return {"error": "Document not found"}
    if not doc.original_text:
        return {"error": "No original text available"}

    from models.correction_log import CorrectionLog

    fields = extract_all_fields(doc.original_text, doc.file_name)

    case_record = db.query(CaseRecord).filter(CaseRecord.document_id == document_id).first()
    manually_corrected = set()
    if case_record:
        logs = db.query(CorrectionLog).filter(CorrectionLog.case_id == case_record.case_id).all()
        manually_corrected = {log.field_name for log in logs}

    editable_fields = [
        "case_number", "court_name", "court_region", "court_level",
        "decision_date", "decision_year", "document_title", "document_type",
        "cause_of_action", "procedure_stage", "plaintiff_or_applicant",
        "defendant_or_respondent", "decision_result", "application_subject",
    ]
    skipped = []

    if case_record:
        for field_name in editable_fields:
            if field_name in manually_corrected:
                skipped.append(field_name)
                continue
            setattr(case_record, field_name, fields.get(field_name))
    else:
        case_record = CaseRecord(
            document_id=doc.document_id,
            case_number=fields.get("case_number"),
            court_name=fields.get("court_name"),
            court_region=fields.get("court_region"),
            court_level=fields.get("court_level"),
            decision_date=fields.get("decision_date"),
            decision_year=fields.get("decision_year"),
            document_title=fields.get("document_title"),
            document_type=fields.get("document_type"),
            cause_of_action=fields.get("cause_of_action"),
            procedure_stage=fields.get("procedure_stage"),
            plaintiff_or_applicant=fields.get("plaintiff_or_applicant"),
            defendant_or_respondent=fields.get("defendant_or_respondent"),
            decision_result=fields.get("decision_result"),
            application_subject=fields.get("application_subject"),
        )
        db.add(case_record)
        db.flush()

    db.query(LegalBasis).filter(
        LegalBasis.case_id == case_record.case_id,
        (LegalBasis.review_status == None) | (LegalBasis.review_status != "confirmed")
    ).delete(synchronize_session=False)
    for lb in fields.get("legal_basis", []):
        # Skip if a confirmed record with same law+article already exists
        existing = db.query(LegalBasis).filter(
            LegalBasis.case_id == case_record.case_id,
            LegalBasis.original_law_name == lb.get("original_law_name", ""),
            LegalBasis.original_article_number == lb.get("original_article_number"),
            LegalBasis.review_status == "confirmed"
        ).first()
        if existing:
            continue
        legal = LegalBasis(
            case_id=case_record.case_id,
            original_legal_text=lb.get("original_legal_text"),
            original_law_name=lb.get("original_law_name"),
            original_article_number=lb.get("original_article_number"),
            original_item_number=lb.get("original_item_number"),
            decision_year=fields.get("decision_year"),
            law_version=lb.get("law_version"),
            normalized_law_category=lb.get("normalized_law_category"),
            current_equivalent_article=lb.get("current_equivalent_article"),
            current_equivalent_item=lb.get("current_equivalent_item"),
            is_within_153_system=lb.get("is_within_153_system"),
            outside_153_basis_type=lb.get("outside_153_basis_type"),
            legal_basis_type=lb.get("legal_basis_type", "unknown"),
            review_status="confirmed" if lb.get("is_complete") else "pending",
        )
        db.add(legal)

    db.query(SuspensionReason).filter(SuspensionReason.case_id == case_record.case_id).delete()
    db.query(Tag).filter(Tag.case_id == case_record.case_id).delete()
    sr_data = fields.get("suspension_reason", {})
    if sr_data and sr_data.get("primary_reason_code"):
        sr = SuspensionReason(
            case_id=case_record.case_id,
            primary_reason=sr_data.get("primary_reason"),
            primary_reason_code=sr_data.get("primary_reason_code"),
            secondary_reason=sr_data.get("secondary_reason"),
            related_case_type=sr_data.get("related_case_type"),
            confidence_score=sr_data.get("confidence_score"),
            extraction_method=sr_data.get("extraction_method"),
        )
        db.add(sr)
    for tag_data in sr_data.get("tags", []):
        tag = Tag(
            case_id=case_record.case_id,
            tag_name=tag_data.get("tag_name"),
            tag_type=tag_data.get("tag_type", "auto"),
            confidence_score=tag_data.get("confidence_score", 1.0),
        )
        db.add(tag)

    db.commit()
    fields["_skipped_manual_corrections"] = skipped
    return fields
