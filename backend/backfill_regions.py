"""
Backfill: re-extract court_name, court_region, court_level from original_text
using the fixed _extract_court_name (header-only search, 600 chars).
"""
import sys
sys.path.insert(0, '.')

from database import SessionLocal
from models.case_record import CaseRecord
from models.document import Document
from services.field_extractor import _extract_court_name, _resolve_court_region_level


def backfill():
    db = SessionLocal()
    docs = db.query(Document).all()
    updated_name = 0
    updated_region = 0
    updated_level = 0
    total = 0

    for doc in docs:
        if not doc.original_text:
            continue
        case = db.query(CaseRecord).filter(CaseRecord.document_id == doc.document_id).first()
        if not case:
            continue
        total += 1

        new_name = _extract_court_name(doc.original_text)
        new_region, new_level = _resolve_court_region_level(new_name) if new_name else (None, None)

        if new_name and case.court_name != new_name:
            case.court_name = new_name
            updated_name += 1
        if new_region is not None and case.court_region != new_region:
            case.court_region = new_region
            updated_region += 1
        if new_level is not None and case.court_level != new_level:
            case.court_level = new_level
            updated_level += 1

    db.commit()

    # Show sample results
    samples = db.query(Document).join(CaseRecord, Document.document_id == CaseRecord.document_id)\
        .filter(Document.original_text.isnot(None)).limit(5).all()
    for d in samples:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == d.document_id).first()
        if case:
            print(f'{d.file_name}: name={case.court_name}, region={case.court_region}, level={case.court_level}')

    db.close()
    print(f'\nBackfill: total={total}, name={updated_name}, region={updated_region}, level={updated_level}')


if __name__ == "__main__":
    backfill()
