import json
import os
import re
from typing import Any

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

with open(os.path.join(DATA_DIR, "suspension_keywords.json"), "r", encoding="utf-8") as f:
    KW = json.load(f)

with open(os.path.join(DATA_DIR, "suspension_article_map.json"), "r", encoding="utf-8") as f:
    ARTICLE_MAP = json.load(f)

# Document types where the court did NOT approve the suspension
# If primary_reason exists, it may reflect applicant's argument, not court's ruling
NON_APPROVAL_TYPES = {
    "不予中止诉讼",
    "驳回中止申请",
}


def _normalize_for_match(name: str) -> str:
    """Normalize a law name for matching: remove whitespace, unify brackets."""
    if not name:
        return ""
    n = re.sub(r"[\s　]+", "", name)
    n = n.replace("<", "〈").replace(">", "〉").replace("＜", "〈").replace("＞", "〉")
    n = n.replace("《", "").replace("》", "")
    return n.strip()


def _match_article_in_map(law_name: str, article: str, section: str) -> str | None:
    """Look up a (law_name, article) in ARTICLE_MAP[section]. Return label or None."""
    if not law_name or not article:
        return None
    nlaw = _normalize_for_match(law_name)
    section_data = ARTICLE_MAP.get(section, {})
    for label, entries in section_data.items():
        for entry in entries:
            kw = _normalize_for_match(entry.get("law_keyword", ""))
            art = entry.get("article", "")
            if kw and kw in nlaw and art == article:
                return label
    return None


def _check_item2_override(legal_bases: list[dict]) -> str | None:
    """Check if any legal basis maps to item 2 special override (347条→第二项)."""
    section = ARTICLE_MAP.get("第二项_特殊映射", {})
    for lb in legal_bases:
        law = lb.get("original_law_name", "")
        art = lb.get("original_article_number", "")
        nlaw = _normalize_for_match(law)
        for label, entries in section.items():
            for entry in entries:
                kw = _normalize_for_match(entry.get("law_keyword", ""))
                eart = entry.get("article", "")
                if kw and kw in nlaw and eart == art:
                    return label
    return None


# ═══════════════════════════════════════════════════════════════
# Suspension Basis Gate — prevents non-suspension docs from
# entering 153-system keyword classification (Step 2 / Step 4).
# ═══════════════════════════════════════════════════════════════


def _has_suspension_basis(legal_bases: list[dict], text: str) -> bool:
    """Check whether the document has a genuine suspension-relevant legal basis.

    This is the准入 gate for keyword-based primary-reason classification.
    Only documents whose final ruling cites an actual suspension legal basis
    may enter Step 2 (keyword scoring) or Step 4 (generic keyword fallback).

    Returns True when ANY of the following holds:
      1. At least one legal basis is within the 153 system and maps to
         article 150 or 153 (direct statutory suspension basis).
      2. At least one legal basis matches the special article map
         (suspension_article_map.json) — e.g. 破产法20, 仲裁法74.
      3. At least one legal basis has current_equivalent_item = '6'
         (157条第6项 — 裁定形式依据) AND the judgment region near
         the ruling conclusion or the article reference explicitly
         orders 中止诉讼 / 中止审理 / 本案中止诉讼.

    Documents that fail ALL three conditions are NOT suspension rulings
    and must NOT be classified via keyword matching into the 153 system.
    """
    # Condition 1: Direct 150 / 153 statutory basis
    for lb in legal_bases:
        if lb.get("is_within_153_system") and \
           lb.get("current_equivalent_article") in ("150", "153"):
            return True

    # Condition 2: Special article map match
    for lb in legal_bases:
        law = lb.get("original_law_name", "")
        art = lb.get("original_article_number", "")
        for section in ["第二项_特殊映射", "第五项_关联案件", "第六项_其他中止情形"]:
            if _match_article_in_map(law, art, section):
                return True

    # Condition 3: 157条第6项 + explicit suspension ruling in judgment region
    # 157条第6项 is only a procedural-form basis, NOT a substantive suspension
    # basis by itself. It only counts when the judgment text actually orders
    # suspension — verified by checking the region around the ruling conclusion
    # or the 157 article reference itself.
    for lb in legal_bases:
        if lb.get("current_equivalent_item") == "6":
            # Search near the last "裁定如下/判决如下" for suspension language
            ruling_matches = list(re.finditer(r'裁定如下|判决如下', text))
            if ruling_matches:
                last_ruling = ruling_matches[-1]
                start = max(0, last_ruling.start() - 200)
                end = min(len(text), last_ruling.end() + 200)
                if re.search(r'中止诉讼|中止审理|本案中止', text[start:end]):
                    return True
            # Fallback: search near the 157 article reference itself
            for m in re.finditer(r'第.{0,5}157条|第一百五十七条', text):
                start = max(0, m.start() - 200)
                end = min(len(text), m.end() + 200)
                if re.search(r'中止诉讼|中止审理|本案中止', text[start:end]):
                    return True

    return False


def _extract_suspension_context(text: str) -> str:
    """Extract focused text portions relevant to suspension-reason classification.

    Keyword matching in Step 2 / Step 4 must operate on this scoped context,
    NOT on the full document text.  This prevents false matches from:

      - Party arguments (当事人主张)
      - Prior-court transcriptions (原审转述)
      - Procedural history (程序历史)
      - Reasoning about legal provisions the court did NOT adopt
      - Headers, titles, case numbers, signatures

    Returns:
      Concatenated relevant text portions, or empty string if nothing found.
    """
    if not text:
        return ""

    parts: list[str] = []

    # ── Source 1: Final judgment basis region ──
    # The last "依照/依据/根据 ... 裁定如下/判决如下" pair carries the
    # court's actual ruling basis.
    ruling_matches = list(re.finditer(r'裁定如下|判决如下', text))
    if ruling_matches:
        last_ruling = ruling_matches[-1]
        before_ruling = text[:last_ruling.start()]
        basis_matches = list(re.finditer(r'依照|依据|根据', before_ruling))
        if basis_matches:
            last_basis = basis_matches[-1]
            start = max(0, last_basis.start() - 80)
            end = min(len(text), last_ruling.end() + 50)
            parts.append(text[start:end])

    # ── Source 2: Paragraphs with explicit suspension ruling language ──
    paragraphs = re.split(r'\n\s*\n', text)
    for para in paragraphs:
        para = para.strip()
        if not para or len(para) < 15:
            continue

        # Skip header-like paragraphs (court name lines)
        if re.match(r'^[\s　]*[A-Za-z0-9\-〔〕一-鿿]{0,10}'
                    r'(?:人民法院|中级|高级|最高|基层|特区|互联网)', para):
            continue

        # Skip party-argument paragraphs:
        #   上诉人/被上诉人/原告/被告 ... 称/主张/申请再审/辩称
        if re.search(r'(?:上诉人|被上诉人|申请再审人|再审申请人|'
                     r'原告|被告|第三人|申请人|异议人|申诉人)'
                     r'[^，。；]{0,30}(?:称|主张|认为|申请再审|辩称)', para):
            # Keep if court's own response (本院认为/本院经审查) is in same para
            if not re.search(r'本院(?:认为|经审查|经审理)', para):
                continue

        # Skip pure procedural-history paragraphs (prior court, not this ruling)
        if re.search(r'^.{0,30}(?:一审法院|原审法院|原审判决|原审查明|一审查明)', para) and \
           not re.search(r'本院|本裁定|本案', para):
            continue

        # Include paragraphs that explicitly mention suspension ruling
        if re.search(r'中止诉讼|中止审理|本案中止', para):
            parts.append(para)

    # ── Source 3: Sentences near 150 / 153 article references ──
    # Catches the suspension-reason discussion that might not use the exact
    # phrase "中止诉讼" but is next to the statutory basis.
    art_refs = list(re.finditer(
        r'第.{0,5}150条|第.{0,5}153条|第一百五十条|第一百五十三条', text))
    for m in art_refs:
        start = max(0, m.start() - 150)
        end = min(len(text), m.end() + 150)
        parts.append(text[start:end])

    return '\n'.join(parts)


# ═══════════════════════════════════════════════════════════════
# Primary classifier
# ═══════════════════════════════════════════════════════════════


def classify_reason(
    text: str,
    legal_bases: list[dict],
    document_type: str = "",
) -> dict[str, Any]:
    result = {
        "primary_reason": None,
        "primary_reason_code": None,
        "secondary_reason": None,
        "related_case_type": None,
        "tags": [],
        "confidence_score": 0.0,
        "extraction_method": "rule",
        "conflict_detected": False,
    }

    if not text:
        result["extraction_method"] = "failed"
        return result

    item2_override = _check_item2_override(legal_bases)
    if item2_override:
        primary = {"name": "一方当事人丧失诉讼行为能力", "code": "incapacity", "confidence": 0.9}
        result["primary_reason"] = primary["name"]
        result["primary_reason_code"] = primary["code"]
        result["secondary_reason"] = item2_override
        result["confidence_score"] += 0.36
    else:
        primary = _classify_primary(legal_bases, text)
        result["primary_reason"] = primary["name"]
        result["primary_reason_code"] = primary["code"]
        result["confidence_score"] += primary["confidence"] * 0.4

        if primary["code"] == "related_case":
            sub = _classify_related_case_type(legal_bases, text)
            result["related_case_type"] = _normalize_drilldown("related_case", sub["name"])
            result["confidence_score"] += sub["confidence"] * 0.2

        elif primary["code"] == "other_153":
            sub = _classify_other_reason(legal_bases, text)
            result["secondary_reason"] = _normalize_drilldown("other_153", sub["name"])
            result["confidence_score"] += sub["confidence"] * 0.2

        elif primary["code"] == "outside_153":
            sub = _classify_outside_153_type(legal_bases, text)
            result["tags"].append({
                "tag_name": sub["name"],
                "tag_type": "outside_153_type",
                "confidence_score": sub["confidence"],
            })
            result["confidence_score"] += sub["confidence"] * 0.2

    tags = _extract_tags(text)
    result["tags"].extend(tags)
    if tags:
        result["confidence_score"] += min(0.2, len(tags) * 0.04)

    result = _validate_consistency(result, document_type)

    result["confidence_score"] = round(min(1.0, result["confidence_score"]), 2)

    has_primary = (
        primary["code"] is not None
        and primary["code"] != "unclassified"
    )
    if not has_primary:
        result["extraction_method"] = "pending_ai"

    return result


def _validate_consistency(result: dict, document_type: str) -> dict:
    """Detect when document type suggests non-approval but a suspension reason was found.

    This is NOT treated as an error: the suspension reason may reflect what the
    applicant argued, while the court ultimately did not approve it.
    We flag it for manual review rather than deleting or overriding the reason.
    """
    if document_type not in NON_APPROVAL_TYPES:
        return result

    primary_code = result.get("primary_reason_code")
    if not primary_code or primary_code == "unclassified":
        return result

    result["conflict_detected"] = True
    result["confidence_score"] *= 0.6

    conflict_tag = {
        "tag_name": "分类冲突待确认",
        "tag_type": "conflict",
        "confidence_score": 0.9,
    }
    if conflict_tag not in result["tags"]:
        result["tags"].append(conflict_tag)

    return result


# ───── Label normalization: old keyword labels → unified drilldown labels ─────
_ITEM5_NORMALIZE = {
    "关联民事诉讼": "民事案件", "民事诉讼": "民事案件", "民事案件": "民事案件",
    "关联民事案件": "民事案件",
    "关联刑事诉讼": "刑事诉讼", "刑事案件": "刑事诉讼", "刑事诉讼": "刑事诉讼",
    "关联行政诉讼": "行政先决", "关联行政处理/行政复议程序": "行政先决",
    "行政处理/行政复议程序": "行政先决", "行政案件": "行政先决", "行政先决": "行政先决",
    "关联行政处理/行政复议程序": "行政先决",
    "关联案件类型不明": "无法识别", "无法识别": "无法识别",
}

_ITEM6_NORMALIZE = {
    "管辖/管辖尚未确定": "管辖尚未确定", "管辖": "管辖尚未确定", "管辖尚未确定": "管辖尚未确定",
    "涉外案件": "涉外案件", "涉外": "涉外案件",
    "关联破产程序": "破产", "破产程序": "破产", "破产": "破产",
    "关联仲裁案件": "仲裁", "仲裁程序": "仲裁", "仲裁": "仲裁",
    "离婚涉及婚姻无效": "离婚涉及婚姻无效",
    "证券纠纷代表人诉讼": "证券纠纷代表人诉讼",
    "和解": "其他", "调解": "其他", "送达障碍": "其他", "鉴定": "其他",
    "鉴定、评估、审计等辅助程序尚未完成": "其他",
    "送达、公告、域外送达等程序障碍": "其他",
    "当事人协商、和解、调解或履行安排": "其他",
    "其他/无法归类": "其他", "其他": "其他",
}


def _normalize_drilldown(code: str, label: str) -> str:
    if not label:
        return "无法识别" if code == "related_case" else "其他"
    if code == "related_case":
        return _ITEM5_NORMALIZE.get(label, "无法识别")
    if code == "other_153":
        return _ITEM6_NORMALIZE.get(label, "其他")
    return label


def _classify_primary(legal_bases: list[dict], text: str) -> dict:
    # ── Step 0: Special article map — always takes priority ──
    # These are structural matches against suspension_article_map.json.
    # No gate needed — the map itself defines what is a suspension basis.
    for lb in legal_bases:
        law = lb.get("original_law_name", "")
        art = lb.get("original_article_number", "")
        if _match_article_in_map(law, art, "第五项_关联案件"):
            reason = KW["primary_reasons"]["5"]
            return {"name": reason["name"], "code": reason["code"], "confidence": 0.9}
        if _match_article_in_map(law, art, "第六项_其他中止情形"):
            reason = KW["primary_reasons"]["6"]
            return {"name": reason["name"], "code": reason["code"], "confidence": 0.9}

    # ── Step 1: 153 system with specific item — structural match ──
    # Also no gate needed — based on structured legal basis data.
    for lb in legal_bases:
        if lb.get("is_within_153_system"):
            item = lb.get("current_equivalent_item")
            if item and item in KW.get("primary_reasons", {}):
                reason = KW["primary_reasons"][item]
                return {"name": reason["name"], "code": reason["code"], "confidence": 0.9}
            return {
                "name": KW["primary_reasons"]["6"]["name"],
                "code": "other_153",
                "confidence": 0.5,
            }

    # ── Gate: does this document have ANY suspension legal basis? ──
    # Documents that fail this gate are NOT suspension rulings.
    # They must not enter keyword-based 153-system classification.
    has_basis = _has_suspension_basis(legal_bases, text)

    if has_basis:
        scoped_text = _extract_suspension_context(text)
        search_text = scoped_text if scoped_text else text
    else:
        search_text = ""

    # ── Step 2: Keyword scoring — GATED ──
    # Only runs when the document has a genuine suspension basis.
    # Keywords are matched against scoped suspension context, NOT full text.
    if has_basis:
        scores: dict[str, tuple[dict, int]] = {}
        for key, info in KW.get("primary_reasons", {}).items():
            if key == "7":
                continue
            score = 0
            for kw in info.get("keywords", []):
                if re.search(kw, search_text):
                    score += info.get("weight", 1)
            if score > 0:
                scores[key] = (info, score)

        if scores:
            best_key = max(scores, key=lambda k: scores[k][1])
            info = scores[best_key][0]
            conf = min(0.8, scores[best_key][1] / 15)
            return {"name": info["name"], "code": info["code"], "confidence": conf}

    # ── Step 3: Outside-153 basis — GATED ──
    # "民诉法其他条文" (e.g. art.171, 204, 148) is NOT a suspension basis
    # and must not produce an outside_153 classification. Only documents
    # that pass the suspension-basis gate may be classified as outside_153.
    if has_basis:
        for lb in legal_bases:
            if lb.get("outside_153_basis_type"):
                return {
                    "name": KW["primary_reasons"]["7"]["name"],
                    "code": "outside_153",
                    "confidence": 0.6,
                }

    # ── Step 4: Generic suspension keyword fallback — GATED ──
    # Same gate as Step 2. Without a suspension basis, even seeing "中止"
    # in the text does not make this a suspension ruling.
    if has_basis and re.search(r"中止|中止诉讼|暂停审理", search_text):
        return {
            "name": KW["primary_reasons"]["6"]["name"],
            "code": "other_153",
            "confidence": 0.3,
        }

    return {"name": None, "code": "unclassified", "confidence": 0.0}


def _extract_related_case_scope(text: str) -> str:
    """Extract paragraphs around suspension-related-case indicators. Uses re.S for cross-line."""
    patterns = [
        r"本案.{0,80}(?:必须|需).{0,50}(?:以.{0,30}(?:审理|处理|侦查).{0,30}(?:结果|结论)为|依据)",
        r"(?:基本案件事实|案件基本事实).{0,30}必须.{0,50}依据",
        r"(?:另案|另一案|刑事.{0,5}案件?|行政.{0,5}案件?|破产.{0,5}程序|执行.{0,5}程序).{0,30}(?:尚未|未).{0,10}(?:审结|结案|终结|处理完毕)",
        r"(?:公安|刑警|派出).{0,20}(?:报案|立案|侦查|受案)",
        r"(?:报案|受案回执|立案侦查|涉嫌犯罪|被诈骗)",
        r"中止.{0,5}(?:事由|理由|原因)",
        r"第一(?:款|百五十三条.{0,5}第五项)",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.S)
        if m:
            start = max(0, m.start() - 300)
            end = min(len(text), m.end() + 300)
            return text[start:end]

    # Fallback: search for Chinese numeral 153 or article-5 indicators
    fallback_pats = [
        r"第一百五十三条.{0,10}第.{0,2}五项",
        r"第153条.{0,10}第.{0,2}5项",
        r"第一款第五项",
        r"本案必须以",
        r"基本案件事实必须以",
    ]
    for pat in fallback_pats:
        m = re.search(pat, text, flags=re.S)
        if m:
            start = max(0, m.start() - 300)
            end = min(len(text), m.end() + 300)
            return text[start:end]

    return ""


def _classify_related_case_type(legal_bases: list[dict], text: str) -> dict:
    # Priority 1: Check article map first
    for section in ["第五项_关联案件"]:
        for lb in legal_bases:
            law = lb.get("original_law_name", "")
            art = lb.get("original_article_number", "")
            mapped = _match_article_in_map(law, art, section)
            if mapped and mapped != "无法识别":
                return {"name": mapped, "confidence": 0.9}
    scope = _extract_related_case_scope(text)
    if not scope:
        return {"name": "关联案件类型不明", "confidence": 0.1}

    # Priority 1: Criminal — any hit in scope → immediate return
    criminal_kws = [
        r"刑事案件", r"刑事诉讼", r"刑事侦查", r"刑事立案",
        r"公安机关", r"公安局", r"刑警队", r"派出所",
        r"报案", r"受案回执", r"立案侦查",
        r"涉嫌犯罪", r"被诈骗", r"诈骗", r"犯罪嫌疑人", r"被告人",
        r"检察院", r"人民检察院", r"公诉",
        r"刑事判决", r"刑事裁定", r"刑法", r"刑事诉讼法",
    ]
    for kw in criminal_kws:
        if re.search(kw, scope):
            return {"name": "关联刑事诉讼", "confidence": 0.85}

    # Priority 2: Administrative
    for kw in [r"行政案件", r"行政诉讼", r"行政机关", r"行政处理", r"行政复议"]:
        if re.search(kw, scope):
            return {"name": "关联行政处理/行政复议程序", "confidence": 0.8}

    # Priority 3: Bankruptcy
    for kw in [r"破产程序", r"破产清算", r"破产重整", r"破产管理人", r"企业破产"]:
        if re.search(kw, scope):
            return {"name": "关联破产程序", "confidence": 0.8}

    # Priority 4: Enforcement
    for kw in [r"执行程序", r"执行案件", r"执行异议", r"执行标的"]:
        if re.search(kw, scope):
            return {"name": "关联执行程序", "confidence": 0.75}

    # Priority 5: Arbitration
    for kw in [r"仲裁程序", r"仲裁庭", r"仲裁委员会", r"仲裁裁决"]:
        if re.search(kw, scope):
            return {"name": "关联仲裁案件", "confidence": 0.75}

    # Priority 6: Civil — ONLY when scope explicitly mentions another civil case
    for kw in [r"另案.{0,5}民事", r"民事.{0,5}另案", r"另一.{0,3}民事案件",
                r"民事案件.{0,5}尚未审结", r"另一种民事诉讼"]:
        if re.search(kw, scope):
            return {"name": "关联民事诉讼", "confidence": 0.7}

    return {"name": "关联案件类型不明", "confidence": 0.1}


def _classify_other_reason(legal_bases: list[dict], text: str) -> dict:
    # Priority 1: Check article map first (structural, always active)
    for section in ["第六项_其他中止情形"]:
        for lb in legal_bases:
            law = lb.get("original_law_name", "")
            art = lb.get("original_article_number", "")
            mapped = _match_article_in_map(law, art, section)
            if mapped and mapped != "其他":
                return {"name": mapped, "confidence": 0.9}

    # Priority 2: If item-6 was matched but no specific mapping, mark as 其他
    # (structural — based on legal basis data)
    for lb in legal_bases:
        if lb.get("is_within_153_system") and lb.get("current_equivalent_item") == "6":
            return {"name": "其他", "confidence": 0.6}

    # Priority 3: Keyword-based extraction — SCOPED to suspension context
    scoped = _extract_suspension_context(text)
    search_text = scoped if scoped else text
    scores: dict[str, int] = {}
    for name, info in KW.get("other_reasons", {}).items():
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, search_text):
                score += info.get("weight", 1)
        if score > 0:
            scores[name] = score

    if scores:
        best = max(scores, key=scores.get)
        conf = min(0.85, scores[best] / 10)
        return {"name": best, "confidence": conf}

    return {"name": "其他/无法归类", "confidence": 0.1}


def _classify_outside_153_type(legal_bases: list[dict], text: str) -> dict:
    # Structural: directly from legal_basis data
    for lb in legal_bases:
        if lb.get("outside_153_basis_type"):
            return {"name": lb["outside_153_basis_type"], "confidence": 0.8}

    # Keyword fallback — SCOPED to suspension context
    scoped = _extract_suspension_context(text)
    search_text = scoped if scoped else text
    scores: dict[str, int] = {}
    for name, info in KW.get("outside_153_types", {}).items():
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, search_text):
                score += info.get("weight", 1)
        if score > 0:
            scores[name] = score

    if scores:
        best = max(scores, key=scores.get)
        conf = min(0.7, scores[best] / 10)
        return {"name": best, "confidence": conf}

    return {"name": "其他法律/不明", "confidence": 0.1}


def _extract_tags(text: str) -> list[dict]:
    tags = []
    for tag_name, info in KW.get("tags", {}).items():
        for kw in info.get("keywords", []):
            if re.search(kw, text):
                tags.append({
                    "tag_name": tag_name,
                    "tag_type": "auto",
                    "confidence_score": min(1.0, info.get("weight", 2) / 5),
                })
                break
    return tags
