"""
Backfill: re-extract legal basis. Preserves confirmed records.
Only updates/replaces pending records.
"""
import sys
sys.path.insert(0, '.')

from database import SessionLocal
from models.case_record import CaseRecord
from models.document import Document
from models.legal_basis import LegalBasis
from services.field_extractor import _extract_legal_basis


def backfill():
    db = SessionLocal()
    docs = db.query(Document).filter(Document.original_text.isnot(None)).all()
    total_cases = 0
    total_lb = 0
    preserved = 0
    new_or_updated = 0
    failed = 0
    samples = []

    for doc in docs:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == doc.document_id).first()
        if not case:
            continue
        total_cases += 1

        try:
            # Delete only PENDING legal bases for this case
            deleted = db.query(LegalBasis).filter(
                LegalBasis.case_id == case.case_id,
                (LegalBasis.review_status == None) | (LegalBasis.review_status != "confirmed")
            ).delete(synchronize_session=False)

            # Count preserved confirmed records
            confirmed = db.query(LegalBasis).filter(
                LegalBasis.case_id == case.case_id,
                LegalBasis.review_status == "confirmed"
            ).count()
            preserved += confirmed

            # Re-extract from original text
            lbs = _extract_legal_basis(doc.original_text)
            for lb in lbs:
                # Check if this same law+article already exists as confirmed
                exists = db.query(LegalBasis).filter(
                    LegalBasis.case_id == case.case_id,
                    LegalBasis.original_law_name == lb.get("original_law_name", ""),
                    LegalBasis.original_article_number == lb.get("original_article_number"),
                    LegalBasis.review_status == "confirmed"
                ).first()
                if exists:
                    preserved += 1
                    continue

                legal = LegalBasis(
                    case_id=case.case_id,
                    original_legal_text=lb.get("original_legal_text"),
                    original_law_name=lb.get("original_law_name"),
                    original_article_number=lb.get("original_article_number"),
                    original_item_number=lb.get("original_item_number"),
                    decision_year=case.decision_year,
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
                new_or_updated += 1
                total_lb += 1

            if len(samples) < 5 and lbs:
                samples.append((doc.file_name, lbs[:2]))
        except Exception as e:
            failed += 1
            print(f"  FAIL {doc.file_name}: {e}")

    db.commit()

    still_pending = db.query(LegalBasis).filter(
        (LegalBasis.review_status == None) | (LegalBasis.review_status != "confirmed")
    ).count()

    print("=== Samples ===")
    for fname, lbs in samples:
        for lb in lbs:
            print(f"  {fname}: [{lb.get('legal_basis_type','?')}] {lb.get('original_law_name','')[:30]} 第{lb.get('original_article_number','?')}条")

    db.close()
    print(f"\nBackfill: cases={total_cases}, re-extracted={new_or_updated}, preserved={preserved}, pending={still_pending}, failed={failed}")


if __name__ == "__main__":
    backfill()
