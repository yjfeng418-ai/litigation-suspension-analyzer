import re
import os
import sys

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

from database import get_db
from models.case_record import CaseRecord
from models.document import Document
from models.batch import Batch
from models.suspension_reason import SuspensionReason
from models.tag import Tag
from models.legal_basis import LegalBasis

# Import suspension-context extractor for keyword breakdown
_sys_services = os.path.join(os.path.dirname(__file__), "..", "services")
if _sys_services not in sys.path:
    sys.path.insert(0, _sys_services)
from reason_classifier import _extract_suspension_context

router = APIRouter(prefix="/api/statistics", tags=["statistics"])


# ───── Keyword categories for "other_153 / 其他" breakdown ─────
# Scoped to _extract_suspension_context() — not full text.
# Categories are based on frequency analysis of 41 core+extended docs.
_OTHER_KW_CATEGORIES: list[tuple[str, list[str]]] = [
    ("鉴定 / 评估 / 审计", [
        r"鉴定", r"司法鉴定", r"评估", r"审计",
        r"造价鉴定", r"笔迹鉴定", r"工程造价", r"检测", r"鉴定意见",
    ]),
    ("送达障碍 / 下落不明", [
        r"送达", r"公告送达", r"域外送达", r"涉外送达",
        r"无法送达", r"送达不能", r"下落不明", r"地址不明",
    ]),
    ("和解 / 调解 / 协商", [
        r"和解", r"调解", r"协商", r"和解协议", r"调解协议",
        r"庭外和解", r"执行和解", r"调解中", r"和解中",
    ]),
    ("履行安排 / 分期履行", [
        r"履行中", r"履行安排", r"分期履行", r"正在履行", r"达成协议",
    ]),
    ("疫情 / 自然灾害", [
        r"疫情", r"新冠", r"防疫", r"隔离", r"封控",
        r"不可抗力", r"自然灾害", r"地震", r"洪水", r"台风",
        r"突发公共卫生", r"客观原因", r"无法参加诉讼", r"不可抗拒",
    ]),
]


def _compute_other_kw_breakdown(
    db: Session,
    case_ids: list[int],
) -> list[dict]:
    """Count keyword hits per category in other_153/其他 documents.

    Uses _extract_suspension_context() to scope keyword search.
    Multi-label: one document may match multiple categories.
    """
    if not case_ids:
        return []

    doc_map: dict[int, str] = {}
    for cid in case_ids:
        cr = db.query(CaseRecord).filter(CaseRecord.case_id == cid).first()
        if cr:
            doc = db.query(Document).filter(Document.document_id == cr.document_id).first()
            if doc and doc.original_text:
                doc_map[cid] = doc.original_text

    total_docs = len(doc_map)
    if total_docs == 0:
        return []

    counts: dict[str, int] = {cat: 0 for cat, _ in _OTHER_KW_CATEGORIES}
    counts["未命中关键词"] = 0

    for cid, text in doc_map.items():
        scoped = _extract_suspension_context(text)
        search_text = scoped if scoped else text
        # Cut off boilerplate legal appendix to avoid keyword false matches
        # (e.g. "继承人" in "(一)一方当事人死亡，需要等待继承人..." inside the
        # court-clerk-appended full text of Article 153, not the ruling itself)
        m = re.search(r'\n附[：:\s]*相关法律条文|\n\d+/\d+\s+下载日期', search_text)
        if m:
            search_text = search_text[:m.start()]
        matched_any = False
        for cat, kws in _OTHER_KW_CATEGORIES:
            for kw in kws:
                if re.search(kw, search_text):
                    counts[cat] += 1
                    matched_any = True
                    break
        if not matched_any:
            counts["未命中关键词"] += 1

    # Build response sorted by count desc
    result: list[dict] = []
    for cat, _ in _OTHER_KW_CATEGORIES:
        if counts[cat] > 0:
            result.append({
                "name": cat,
                "value": counts[cat],
                "ratio": round(counts[cat] / total_docs, 3),
            })
    result.append({
        "name": "未命中关键词",
        "value": counts["未命中关键词"],
        "ratio": round(counts["未命中关键词"] / total_docs, 3),
    })
    result.sort(key=lambda x: -x["value"])
    return result


def _extract_year_from_case_number_str(case_number: str | None) -> int | None:
    """Extract 4-digit filing year from a stored case number string."""
    if not case_number:
        return None
    import datetime as _dt
    current_year = _dt.datetime.now().year
    m = re.search(r"[\[（(［]\s*(\d{4})\s*[\]）)］]", case_number)
    if m:
        y = int(m.group(1))
        if 1990 <= y <= current_year:
            return y
    m = re.search(r"(\d{4})", case_number)
    if m:
        y = int(m.group(1))
        if 1990 <= y <= current_year:
            return y
    return None


def normalize_law_name(name: str | None) -> str:
    """Normalize OCR artifacts in law names: remove all whitespace, unify brackets."""
    if not name:
        return ""
    n = name.strip()
    # Remove all whitespace (spaces, newlines, tabs, full-width spaces)
    n = re.sub(r'[\s　]+', '', n)
    # Unify angle brackets: < > ＜ ＞ → 〈 〉
    n = n.replace('<', '〈').replace('>', '〉')
    n = n.replace('＜', '〈').replace('＞', '〉')
    # Remove outer 《》 for normalization (so 《X》 and X normalize the same)
    n = re.sub(r'^《', '', n)
    n = re.sub(r'》$', '', n)
    # Clean double brackets
    n = re.sub(r'[〈《]{2,}', '〈', n)
    n = re.sub(r'[〉》]{2,}', '〉', n)
    return n.strip()


def _get_scope_case_ids(db: Session, scope: str) -> list[int]:
    """Get case_id list for sample scope filtering."""
    from models.legal_basis import LegalBasis as ScopeLB
    from models.case_record import CaseRecord as ScopeCR
    from models.document import Document as ScopeDoc
    from models.batch import Batch as ScopeBat
    import json, os

    if scope == "all":
        return []  # no filter

    # Load article map for extended detection
    map_path = os.path.join(os.path.dirname(__file__), "..", "services", "data", "suspension_article_map.json")
    article_entries = []
    if os.path.exists(map_path):
        with open(map_path, "r", encoding="utf-8") as f:
            amap = json.load(f)
        for section in ("第五项_关联案件", "第六项_其他中止情形", "第二项_特殊映射"):
            for label, entries in amap.get(section, {}).items():
                article_entries.extend(entries)

    # Core: documents with 150/153 in the 153 system
    core_ids = set()
    core_query = db.query(ScopeCR.case_id).join(
        ScopeLB, ScopeCR.case_id == ScopeLB.case_id
    ).filter(
        ScopeLB.is_within_153_system == True,
        ScopeLB.current_equivalent_article.in_(["150", "153"])
    ).distinct().all()
    core_ids = {r[0] for r in core_query}

    if scope == "core":
        return list(core_ids)

    # Extended: add documents whose LegalBasis hits special article map (excluding already-core)
    # Use Python-side normalization because OCR introduces whitespace/bracket variants
    # that break SQL contains() — same _normalize_for_match() logic as reason_classifier.
    extended_ids = set()
    if article_entries:
        # Fetch all non-core legal bases with matching article numbers
        ext_articles = {e.get("article", "") for e in article_entries if e.get("article")}
        if ext_articles:
            rows = db.query(ScopeCR.case_id, ScopeLB.original_law_name, ScopeLB.original_article_number).join(
                ScopeLB, ScopeCR.case_id == ScopeLB.case_id
            ).filter(
                ScopeLB.original_article_number.in_(ext_articles),
                ~ScopeCR.case_id.in_(core_ids) if core_ids else True,
            ).distinct().all()
            for cid, law_name, art in rows:
                if cid in core_ids:
                    continue
                nlaw = normalize_law_name(law_name or "")
                if not nlaw:
                    continue
                for entry in article_entries:
                    if entry.get("article") != art:
                        continue
                    nkw = normalize_law_name(entry.get("law_keyword", ""))
                    if nkw and nkw in nlaw:
                        extended_ids.add(cid)
                        break

    all_scope_ids = core_ids | extended_ids
    return list(all_scope_ids)


def _apply_filters(query, db: Session, filters: dict):
    # Always join Document and Batch (inner join → excludes orphan records)
    from models.document import Document as DocFilter
    from models.batch import Batch as BatchFilter
    query = query.join(DocFilter, CaseRecord.document_id == DocFilter.document_id)\
                 .join(BatchFilter, DocFilter.batch_id == BatchFilter.batch_id)\
                 .filter(BatchFilter.deleted_at.is_(None))

    # Backward-compat: core_only=true → scope=core, core_only=false → scope=all
    scope = filters.get("sample_scope", "")
    if not scope:
        core_only = filters.get("core_only", "")
        if core_only == "true":
            scope = "core"
        elif core_only == "false":
            scope = "all"
        else:
            scope = "core_plus_extended"  # default

    if scope != "all":
        scope_ids = _get_scope_case_ids(db, scope)
        if scope_ids:
            query = query.filter(CaseRecord.case_id.in_(scope_ids))

    if filters.get("batch_ids"):
        ids = [int(x) for x in filters["batch_ids"].split(",") if x.strip()]
        if ids:
            query = query.filter(DocFilter.batch_id.in_(ids))

    if filters.get("year_from"):
        query = query.filter(CaseRecord.decision_year >= int(filters["year_from"]))
    if filters.get("year_to"):
        query = query.filter(CaseRecord.decision_year <= int(filters["year_to"]))
    if filters.get("region"):
        query = query.filter(CaseRecord.court_region == filters["region"])
    if filters.get("court_level"):
        query = query.filter(CaseRecord.court_level == filters["court_level"])
    if filters.get("document_type"):
        query = query.filter(CaseRecord.document_type == filters["document_type"])
    if filters.get("procedure_stage"):
        query = query.filter(CaseRecord.procedure_stage == filters["procedure_stage"])
    if filters.get("decision_result"):
        query = query.filter(CaseRecord.decision_result == filters["decision_result"])
    if filters.get("correction_status"):
        if filters["correction_status"] == "exclude_excluded":
            query = query.filter(CaseRecord.correction_status != "排除")
        else:
            query = query.filter(CaseRecord.correction_status == filters["correction_status"])

    if filters.get("primary_reason_code"):
        query = query.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id)
        query = query.filter(SuspensionReason.primary_reason_code == filters["primary_reason_code"])

    if filters.get("tag"):
        query = query.join(Tag, CaseRecord.case_id == Tag.case_id)
        query = query.filter(Tag.tag_name == filters["tag"])
        query = query.distinct()

    return query


def _count_by_field(query, field, null_label="不明"):
    rows = query.with_entities(field, func.count()).group_by(field).all()
    result = []
    for val, cnt in rows:
        result.append({"name": val or null_label, "value": cnt})
    return result


@router.get("/overview")
def overview(
    batch_ids: str = "",
    year_from: str = "",
    year_to: str = "",
    region: str = "",
    court_level: str = "",
    document_type: str = "",
    procedure_stage: str = "",
    decision_result: str = "",
    primary_reason_code: str = "",
    tag: str = "",
    correction_status: str = "exclude_excluded",
    sample_scope: str = "core_plus_extended",
    db: Session = Depends(get_db),
):
    filters = {k: v for k, v in locals().items() if v and k not in ("db", "batch_ids")}
    if batch_ids:
        filters["batch_ids"] = batch_ids

    base = db.query(CaseRecord)
    base = _apply_filters(base, db, filters)
    # deleted_at / orphan exclusion is now handled inside _apply_filters

    # Year stats — extract year from case_number as primary source,
    # fall back to decision_year when case_number is unavailable.
    year_rows = base.with_entities(
        CaseRecord.case_number, CaseRecord.decision_year
    ).all()
    year_counter: dict[str, int] = {}
    for cn, dy in year_rows:
        y = _extract_year_from_case_number_str(cn)
        if y:
            year_counter[str(y)] = year_counter.get(str(y), 0) + 1
        elif dy:
            year_counter[str(dy)] = year_counter.get(str(dy), 0) + 1
        else:
            year_counter["年份不明"] = year_counter.get("年份不明", 0) + 1
    year_stats = [
        {"name": k, "value": v}
        for k, v in sorted(year_counter.items(), key=lambda x: (x[0] == "年份不明", x[0]))
    ]

    # Primary reason stats
    reason_base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id)
    reason_rows = reason_base.with_entities(
        SuspensionReason.primary_reason_code, SuspensionReason.primary_reason, func.count()
    ).group_by(SuspensionReason.primary_reason_code, SuspensionReason.primary_reason).all()
    reason_stats = [
        {"code": r[0] or "unknown", "name": r[1] or "未分类", "value": r[2]}
        for r in reason_rows
    ]

    # Related case type (drill-down from reason code "related_case")
    related_base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id).filter(
        SuspensionReason.primary_reason_code == "related_case"
    )
    related_rows = related_base.with_entities(
        SuspensionReason.related_case_type, func.count()
    ).group_by(SuspensionReason.related_case_type).all()
    related_stats = [{"name": r[0] or "类型不明", "value": r[1]} for r in related_rows]

    # Other reason secondary (drill-down from "other_153")
    other_base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id).filter(
        SuspensionReason.primary_reason_code == "other_153"
    )
    other_rows = other_base.with_entities(
        SuspensionReason.secondary_reason, func.count()
    ).group_by(SuspensionReason.secondary_reason).all()
    other_stats = [{"name": r[0] or "未分类", "value": r[1]} for r in other_rows]

    # Keyword breakdown for "other_153 / 其他"
    other_kw_base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id).filter(
        SuspensionReason.primary_reason_code == "other_153",
        SuspensionReason.secondary_reason == "其他",
    )
    other_kw_ids = [r[0] for r in other_kw_base.with_entities(CaseRecord.case_id).all()]
    other_kw_breakdown = _compute_other_kw_breakdown(db, other_kw_ids)

    # Region stats
    region_rows = base.with_entities(CaseRecord.court_region, func.count()).group_by(CaseRecord.court_region).order_by(func.count().desc()).all()
    region_stats = [{"name": r[0] or "地区不明", "value": r[1]} for r in region_rows]

    # Region × Reason cross table
    cross_base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id)
    cross_rows = cross_base.with_entities(
        CaseRecord.court_region,
        SuspensionReason.primary_reason,
        func.count()
    ).group_by(CaseRecord.court_region, SuspensionReason.primary_reason).order_by(CaseRecord.court_region).all()

    cross_data = {}
    regions_set = set()
    reasons_set = set()
    for region, reason, cnt in cross_rows:
        rname = region or "地区不明"
        pname = reason or "未分类"
        regions_set.add(rname)
        reasons_set.add(pname)
        cross_data[(rname, pname)] = cnt

    regions_list = sorted(regions_set)
    reasons_list = sorted(reasons_set)
    cross_stats = {
        "regions": regions_list,
        "reasons": reasons_list,
        "data": [[cross_data.get((r, p), 0) for p in reasons_list] for r in regions_list],
    }

    # Document type stats
    doc_type_stats = _count_by_field(base, CaseRecord.document_type, "其他/无法识别")

    # Procedure stage stats
    stage_stats = _count_by_field(base, CaseRecord.procedure_stage, "其他/不明")

    # Applicant stats
    applicant_rows = base.with_entities(CaseRecord.application_subject, func.count()).group_by(CaseRecord.application_subject).all()
    applicant_stats = [{"name": r[0] or "其他/不明", "value": r[1]} for r in applicant_rows]

    # Tag stats
    tag_base = base.join(Tag, CaseRecord.case_id == Tag.case_id)
    tag_rows = tag_base.with_entities(Tag.tag_name, func.count()).group_by(Tag.tag_name).order_by(func.count().desc()).all()
    tag_stats = [{"name": r[0] or "未知", "value": r[1]} for r in tag_rows]

    total = base.count()

    # Scope counts
    all_filters = filters.copy()
    all_filters.pop("sample_scope", None)
    base_all = db.query(CaseRecord)
    base_all = _apply_filters(base_all, db, all_filters)
    total_doc_count = base_all.distinct().count()

    # Core count
    core_filters = all_filters.copy()
    core_filters["sample_scope"] = "core"
    base_core = db.query(CaseRecord)
    base_core = _apply_filters(base_core, db, core_filters)
    core_doc_count = base_core.distinct().count()

    # Core+extended count
    cpe_filters = all_filters.copy()
    cpe_filters["sample_scope"] = "core_plus_extended"
    base_cpe = db.query(CaseRecord)
    base_cpe = _apply_filters(base_cpe, db, cpe_filters)
    cpe_doc_count = base_cpe.distinct().count()

    extended_doc_count = cpe_doc_count - core_doc_count
    excluded_doc_count = total_doc_count - cpe_doc_count
    current_scope_doc_count = total

    return {
        "total": total,
        "total_doc_count": total_doc_count,
        "core_doc_count": core_doc_count,
        "extended_doc_count": extended_doc_count,
        "excluded_doc_count": excluded_doc_count,
        "current_scope_doc_count": current_scope_doc_count,
        "year_stats": year_stats,
        "reason_stats": reason_stats,
        "related_case_stats": related_stats,
        "other_reason_stats": other_stats,
        "region_stats": region_stats,
        "region_reason_cross": cross_stats,
        "document_type_stats": doc_type_stats,
        "procedure_stage_stats": stage_stats,
        "applicant_stats": applicant_stats,
        "tag_stats": tag_stats,
        "other_kw_breakdown": other_kw_breakdown,
    }


@router.get("/batch/{batch_id}")
def batch_overview(batch_id: int, db: Session = Depends(get_db)):
    return overview(batch_ids=str(batch_id), db=db)


@router.post("/custom")
def custom_stats(body: dict, db: Session = Depends(get_db)):
    field1 = body.get("field1", "")
    field2 = body.get("field2", "")
    filters = body.get("filters", {})

    base = db.query(CaseRecord)
    base = _apply_filters(base, db, filters)

    field_map = {
        "court_region": CaseRecord.court_region,
        "court_level": CaseRecord.court_level,
        "document_type": CaseRecord.document_type,
        "decision_year": CaseRecord.decision_year,
        "procedure_stage": CaseRecord.procedure_stage,
        "decision_result": CaseRecord.decision_result,
        "application_subject": CaseRecord.application_subject,
    }

    reason_map = {
        "primary_reason_code": SuspensionReason.primary_reason_code,
        "primary_reason": SuspensionReason.primary_reason,
        "related_case_type": SuspensionReason.related_case_type,
        "secondary_reason": SuspensionReason.secondary_reason,
    }

    col1 = field_map.get(field1) or reason_map.get(field1)
    col2 = field_map.get(field2) or reason_map.get(field2) if field2 else None

    if not col1:
        return {"error": f"Unknown field: {field1}"}

    need_join = field1 in reason_map or field2 in reason_map
    if need_join:
        base = base.join(SuspensionReason, CaseRecord.case_id == SuspensionReason.case_id)

    if col2:
        rows = base.with_entities(col1, col2, func.count()).group_by(col1, col2).all()
        labels1 = sorted(set(str(r[0] or "不明") for r in rows))
        labels2 = sorted(set(str(r[1] or "不明") for r in rows))
        data = {}
        for v1, v2, cnt in rows:
            data[(str(v1 or "不明"), str(v2 or "不明"))] = cnt
        matrix = [[data.get((l1, l2), 0) for l2 in labels2] for l1 in labels1]
        return {"field1": labels1, "field2": labels2, "data": matrix, "type": "cross"}
    else:
        rows = base.with_entities(col1, func.count()).group_by(col1).all()
        return {"labels": [str(r[0] or "不明") for r in rows], "values": [r[1] for r in rows], "type": "single"}


@router.get("/legal-basis")
def legal_basis_stats(
    batch_ids: str = "",
    correction_status: str = "exclude_excluded",
    core_only: str = "",
    sample_scope: str = "core_plus_extended",
    db: Session = Depends(get_db),
):
    from models.document import Document as DocLB
    from models.batch import Batch as BatLB

    base = db.query(LegalBasis)\
        .join(CaseRecord, LegalBasis.case_id == CaseRecord.case_id)\
        .join(DocLB, CaseRecord.document_id == DocLB.document_id)\
        .join(BatLB, DocLB.batch_id == BatLB.batch_id)\
        .filter(BatLB.deleted_at.is_(None))

    # Backward-compat: map core_only to sample_scope if sample_scope not provided
    if not sample_scope and core_only:
        sample_scope = "core" if core_only == "true" else "all"
    if sample_scope != "all":
        scope_ids = _get_scope_case_ids(db, sample_scope)
        if scope_ids:
            base = base.filter(CaseRecord.case_id.in_(scope_ids))

    if batch_ids:
        ids = [int(x) for x in batch_ids.split(",") if x.strip()]
        if ids:
            base = base.filter(DocLB.batch_id.in_(ids))

    if correction_status == "exclude_excluded":
        base = base.filter(CaseRecord.correction_status != "排除")
    elif correction_status:
        base = base.filter(CaseRecord.correction_status == correction_status)

    # Count truly incomplete items for display (pending + no law_name)
    pending_base = db.query(LegalBasis)\
        .join(CaseRecord, LegalBasis.case_id == CaseRecord.case_id)\
        .join(DocLB, CaseRecord.document_id == DocLB.document_id)\
        .join(BatLB, DocLB.batch_id == BatLB.batch_id)\
        .filter(BatLB.deleted_at.is_(None))
    if batch_ids:
        ids = [int(x) for x in batch_ids.split(",") if x.strip()]
        if ids:
            pending_base = pending_base.filter(DocLB.batch_id.in_(ids))
    if correction_status == "exclude_excluded":
        pending_base = pending_base.filter(CaseRecord.correction_status != "排除")
    pending_count = pending_base.filter(
        (LegalBasis.original_law_name == None) | (LegalBasis.original_law_name == "") |
        (LegalBasis.original_article_number == None) | (LegalBasis.original_article_number == "") |
        (LegalBasis.legal_basis_type == "unknown")
    ).count()

    # Include confirmed AND complete (structurally valid) items in statistics
    confirmed_base = base.filter(
        (LegalBasis.review_status == "confirmed") |
        (
            (LegalBasis.review_status != "confirmed") &
            LegalBasis.original_law_name.isnot(None) & (LegalBasis.original_law_name != "") &
            LegalBasis.original_article_number.isnot(None) & (LegalBasis.original_article_number != "") &
            (LegalBasis.legal_basis_type != "unknown")
        )
    )
    total_occurrences = confirmed_base.count()
    total_docs = confirmed_base.with_entities(func.count(func.distinct(CaseRecord.case_id))).scalar() or 1

    # By law name
    law_rows = confirmed_base.with_entities(
        LegalBasis.original_law_name, LegalBasis.legal_basis_type,
        func.count(), func.count(func.distinct(CaseRecord.case_id))
    ).group_by(LegalBasis.original_law_name, LegalBasis.legal_basis_type)\
     .order_by(func.count(func.distinct(CaseRecord.case_id)).desc()).all()

    by_law_name = [
        {"name": r[0] or "未识别", "type": r[1] or "unknown",
         "occurrence_count": r[2], "document_count": r[3],
         "occurrence_ratio": round(r[2] / max(total_occurrences, 1), 4),
         "document_ratio": round(r[3] / max(total_docs, 1), 4)}
        for r in law_rows
    ]

    # By citation: fetch all confirmed rows, normalize in Python, aggregate by (norm_law, art)
    raw_rows = confirmed_base.with_entities(
        LegalBasis.original_law_name, LegalBasis.original_article_number,
        LegalBasis.legal_basis_type, CaseRecord.case_id
    ).all()

    from collections import defaultdict
    cit_agg = defaultdict(lambda: {"occ": 0, "docs": set(), "best_type": "unknown", "best_raw": ""})

    for row in raw_rows:
        raw_law = row[0] or ""
        art = row[1] or ""
        norm_law = normalize_law_name(raw_law)
        norm_key = f"{norm_law}|{art}"
        entry = cit_agg[norm_key]
        entry["occ"] += 1
        entry["docs"].add(row[3])  # case_id
        if not entry["best_raw"] or len(raw_law) < len(entry["best_raw"]):
            entry["best_raw"] = raw_law
        if row[2] and row[2] != "unknown":
            entry["best_type"] = row[2]

    sorted_cits = sorted(cit_agg.items(), key=lambda x: len(x[1]["docs"]), reverse=True)

    by_citation = []
    for norm_key, entry in sorted_cits:
        nlaw, art = norm_key.split("|", 1)
        display_law = normalize_law_name(entry["best_raw"])
        doc_cnt = len(entry["docs"])
        occ = entry["occ"]
        citation = f"《{display_law}》第{art}条" if display_law and art else (f"第{art}条" if art else display_law)
        by_citation.append({
            "citation": citation,
            "law_name": display_law,
            "article": art,
            "type": entry["best_type"],
            "occurrence_count": occ,
            "document_count": doc_cnt,
            "occurrence_ratio": round(occ / max(total_occurrences, 1), 4),
            "document_ratio": round(doc_cnt / max(total_docs, 1), 4),
        })

    return {"by_law_name": by_law_name, "by_citation": by_citation, "pending_count": pending_count}


@router.get("/filter-values")
def filter_values(db: Session = Depends(get_db)):
    regions = [r[0] for r in db.query(CaseRecord.court_region).filter(CaseRecord.court_region.isnot(None)).distinct().all()]
    levels = [r[0] for r in db.query(CaseRecord.court_level).filter(CaseRecord.court_level.isnot(None)).distinct().all()]
    doc_types = [r[0] for r in db.query(CaseRecord.document_type).filter(CaseRecord.document_type.isnot(None)).distinct().all()]
    stages = [r[0] for r in db.query(CaseRecord.procedure_stage).filter(CaseRecord.procedure_stage.isnot(None)).distinct().all()]
    tags = [r[0] for r in db.query(Tag.tag_name).filter(Tag.tag_name.isnot(None)).distinct().all()]
    reason_codes = [r[0] for r in db.query(SuspensionReason.primary_reason_code).filter(SuspensionReason.primary_reason_code.isnot(None)).distinct().all()]

    batches = []
    for b in db.query(Batch.batch_id, Batch.batch_name, Batch.imported_at)\
               .filter(Batch.deleted_at.is_(None))\
               .order_by(Batch.imported_at.desc()).all():
        batches.append({
            "batch_id": b[0],
            "batch_name": b[1],
            "imported_at": b[2].isoformat() if b[2] else None,
        })

    return {
        "regions": sorted([r for r in regions if r]),
        "court_levels": sorted([r for r in levels if r]),
        "document_types": sorted([r for r in doc_types if r]),
        "procedure_stages": sorted([r for r in stages if r]),
        "primary_reason_codes": sorted([r for r in reason_codes if r]),
        "tags": sorted([r for r in tags if r]),
        "batches": batches,
    }
