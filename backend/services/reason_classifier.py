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
            # Strip party-info lines (法定代表人/委托代理人/住所地 etc.)
            # that bleed into the captured paragraph from the document header.
            clean_lines = []
            for line in para.split('\n'):
                line_s = line.strip()
                if not line_s:
                    continue
                # Skip pure party-info / header lines
                if re.match(r'^.{0,8}(?:原告|被告|第三人|申请人|被申请人|'
                            r'上诉人|被上诉人|再审申请人|异议人)'
                            r'[：:．.\s]', line_s):
                    continue
                if re.match(r'^(?:法定代表人|委托诉讼代理人|委托代理人|'
                            r'负责人|统一社会信用代码|住所地|住址|执行董事|'
                            r'董事长|总经理|经理)[：:\s]', line_s):
                    continue
                clean_lines.append(line_s)
            if clean_lines:
                parts.append('\n'.join(clean_lines))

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

            # Upgrade to force_majeure (item 4) when suspension context
            # shows clear force majeure / epidemic / natural disaster signals.
            # ONLY when the drilldown is "其他" (unspecific) — never override
            # a concrete drilldown like 证券纠纷代表人诉讼/破产/仲裁 etc.
            if sub["name"] == "其他":
                scoped = _extract_suspension_context(text)
                fm_search = scoped if scoped else text
                fm_kws = [
                    r"疫情", r"新冠", r"防疫", r"隔离", r"封控",
                    r"不可抗力", r"自然灾害", r"地震", r"洪水", r"台风",
                    r"突发公共卫生", r"客观原因.{0,10}不能参加诉讼",
                    r"不可抗拒",
                ]
                for kw in fm_kws:
                    if re.search(kw, fm_search):
                        fm_reason = KW["primary_reasons"]["4"]
                        result["primary_reason"] = fm_reason["name"]
                        result["primary_reason_code"] = fm_reason["code"]
                        result["confidence_score"] = 0.55
                        result["secondary_reason"] = None
                        break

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
    "关联仲裁案件": "仲裁", "仲裁案件": "仲裁", "仲裁程序": "仲裁", "仲裁": "仲裁",
    "仲裁裁决": "仲裁", "仲裁结果": "仲裁", "仲裁先决": "仲裁", "民商事仲裁": "仲裁",
    "关联案件类型不明": "无法识别", "无法识别": "无法识别",
}

_ITEM6_NORMALIZE = {
    "管辖/管辖尚未确定": "管辖尚未确定", "管辖": "管辖尚未确定", "管辖尚未确定": "管辖尚未确定",
    "涉外案件": "涉外案件", "涉外": "涉外案件",
    "关联破产程序": "破产", "破产程序": "破产", "破产": "破产",
    "关联仲裁案件": "仲裁司法审查", "仲裁程序": "仲裁司法审查", "仲裁": "仲裁司法审查",
    "重新仲裁": "仲裁司法审查", "撤销仲裁裁决": "仲裁司法审查", "撤裁程序": "仲裁司法审查",
    "仲裁司法审查": "仲裁司法审查",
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


# ───── Case number patterns for related-case type detection ─────
# These patterns match standard Chinese court case numbers within scope only.
#   (2025)鲁0303民初13062号
#   (2019)最高法民终2046号
#   刑初/刑终/刑再/刑申/刑抗 → 刑事诉讼
#   行初/行终/行再/行申/行赔/行审 → 行政先决
#   民初/民终/民再/民申/民辖/民特/民督/民撤/民抗 → 民事案件
_CIVIL_CASE_PAT = re.compile(
    r"[（(]\d{4}[）)].{0,10}(?:民事|民初|民终|民再|民申|民辖|民特|民督|民撤|民抗)"
)
_CRIMINAL_CASE_PAT = re.compile(
    r"[（(]\d{4}[）)].{0,10}(?:刑事|刑初|刑终|刑再|刑申|刑抗)"
)
_ADMIN_CASE_PAT = re.compile(
    r"[（(]\d{4}[）)].{0,10}(?:行政|行初|行终|行再|行申|行赔|行审)"
)

# Keywords that are common in civil case references (not 民事诉讼法)
_CIVIL_CASE_KWS = [
    r"另案民事诉讼", r"另一.{0,3}民事案件", r"民事案件.{0,5}尚未审结",
    r"另一种民事诉讼", r"民事另案", r"另案.{0,5}民事",
    r"民初", r"民终", r"民再", r"民申",
]

# Keywords for criminal context in scope
_CRIMINAL_KWS = [
    r"刑事案件", r"刑事诉讼", r"刑事侦查", r"刑事立案",
    r"公安机关", r"公安局", r"刑警队", r"派出所",
    r"报案", r"受案回执", r"立案侦查",
    r"涉嫌犯罪", r"被诈骗", r"诈骗", r"犯罪嫌疑人",
    r"检察院", r"人民检察院", r"公诉",
    r"刑事判决", r"刑事裁定", r"刑事诉讼法",
    r"刑初", r"刑终", r"刑再",
]

# Keywords for administrative context in scope
_ADMIN_KWS = [
    r"行政案件", r"行政诉讼", r"行政机关", r"行政处理", r"行政复议",
    r"行政程序", r"行政决定", r"行政处罚", r"行政裁决",
    r"反垄断执法", r"反垄断调查",
    r"行初", r"行终", r"行再",
]


def _extract_related_case_scope(text: str) -> str:
    """Extract text portions relevant to related-case type classification.

    Uses sentence/paragraph-based approach instead of fixed-width regex,
    because real judgment documents inject long case numbers, party names,
    and court names between the key terms.

    Strategy:
      1. Split into sentences (by 。；\n) and scan for related-case indicators.
      2. Collect indicator-bearing sentences + their immediate neighbours.
      3. Fallback: search near 153-1-5 / 150-1-5 article references.

    Does NOT fall back to full text.
    """
    if not text:
        return ""

    # ── Pass 1: Sentence-level scan ──
    # Break text into sentence units
    sentences = re.split(r'(?<=[。；\n])', text)
    sentences = [s.strip() for s in sentences if s.strip() and len(s.strip()) >= 6]

    # Related-case indicator words
    indicator_kws = [
        r"以.{0,20}(?:审理|处理|裁判|判决|侦查|调查|诉讼|程序).{0,10}"
        r"(?:结果|结论|报告|决定|裁决).{0,5}为.{0,3}(?:依据|前提|条件)",
        r"以.{0,5}(?:审理结果|裁判结果|处理结果|调查结果|侦查结论).{0,5}"
        r"(?:为依据|为前提)",
        r"(?:审理结果|裁判结果|处理结果|调查结果).{0,5}(?:为依据|为前提)",
        r"(?:以|根据|依据|待|等待|需待|须以).{0,20}"
        r"(?:另案|另一案|该案|相关案件|刑事案件|民事案件|行政案件).{0,20}"
        r"(?:审理|处理|判决|裁判|程序|审结|结案|调查|侦查)",
        r"(?:尚未|未|待).{0,10}(?:审结|结案|终结|处理完毕|审理终结)",
        r"(?:另案|另一案|该案|相关案件).{0,20}(?:尚未|未|待|等待).{0,5}(?:审结|结案|审理)",
        r"(?:另案|另一案).{0,5}(?:审理|诉讼|处理|程序)",
        r"本案.{0,20}必须.{0,10}以.{0,10}(?:审理|处理).{0,10}结果",
        r"本案.{0,15}以.{0,5}为(?:依据|前提)",
        r"本案.{0,15}(?:依据|前提).{0,5}是",
        r"第.{0,3}150条.{0,10}第.{0,2}[五5]项",
        r"第.{0,3}153条.{0,10}第.{0,2}[五5]项",
        r"第一百五十条.{0,10}第.{0,2}[五5]项",
        r"第一百五十三条.{0,10}第.{0,2}[五5]项",
        r"第一款第五项",
        r"基本案件事实必须以",
        r"本案必须以",
        r"需(?:以|待|等待|根据).{0,30}结果",
        r"(?:立案|受案|报案|侦查|涉嫌).{0,5}(?:侦查|调查)",
        r"(?:仲裁|仲裁案件|仲裁程序|仲裁庭|仲裁委).{0,30}(?:审理|处理|程序|案件|结果)",
    ]

    indicator_indices: set[int] = set()
    for i, sent in enumerate(sentences):
        # Skip headers, case info, signatures
        if re.match(r'^[\s　]*(?:[A-Za-z0-9\-〔〕(（]'
                    r'|书记员|审判员|审判长|人民陪审员|本件|扫一)', sent):
            continue
        if re.match(r'^.{0,10}(?:人民法院|中级|高级|最高|基层)', sent):
            continue
        for kw in indicator_kws:
            if re.search(kw, sent):
                indicator_indices.add(i)
                break

    if indicator_indices:
        # Collect indicator sentences + 1 neighbour on each side
        collected: list[int] = set()
        for idx in indicator_indices:
            for delta in (-1, 0, 1):
                nb = idx + delta
                if 0 <= nb < len(sentences):
                    collected.add(nb)
        parts = [sentences[i] for i in sorted(collected)]
        scope = '\n'.join(parts)
        if len(scope) >= 20:
            return scope

    # ── Pass 2: Article-153 / article-150 direct reference ──
    # Some documents cite the article but don't use the standard phrasing.
    art_refs = list(re.finditer(
        r'第.{0,3}(?:150|153)条.{0,10}第.{0,2}[五5]项'
        r'|第一百五十条.{0,10}第.{0,2}[五5]项'
        r'|第一百五十三条.{0,10}第.{0,2}[五5]项'
        r'|第一款第五项',
        text
    ))
    if art_refs:
        parts = []
        for m in art_refs[:3]:
            start = max(0, m.start() - 200)
            end = min(len(text), m.end() + 200)
            parts.append(text[start:end])
        return '\n'.join(parts)

    # ── Pass 3: Broad indicator sentence search ──
    # Last resort within scope: sentences containing "中止" + "案" nearby
    for sent in sentences:
        if re.search(r'中止.{0,10}(?:事由|理由|原因)', sent):
            return sent
    for sent in sentences:
        if re.search(r'中止.{0,20}案', sent):
            return sent

    return ""


def _classify_related_case_type(legal_bases: list[dict], text: str) -> dict:
    """Classify the TYPE of related case for item-5 drilldown.

    Allowed outputs (normalized via _ITEM5_NORMALIZE):
      - 民事案件
      - 刑事诉讼
      - 行政先决
      - 无法识别

    Priority (within scope only, NOT full text):
      1. Article map (suspension_article_map.json) — structural
      2. Criminal keywords OR criminal case number (刑初/刑终/刑再/刑申/刑抗)
      3. Administrative keywords OR admin case number (行初/行终/行再/行申/行赔/行审)
      4. Arbitration keywords (仲裁案件 / 仲裁程序 / 仲裁庭) in scope
      5. Civil case number (民初/民终/民再/民申/民辖/民特/民督/民撤/民抗)
         OR explicit civil case reference keywords
      6. 无法识别
    """
    # Priority 1: Check article map first (structural, always active)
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

    # ── Priority 2: Criminal ──
    # Criminal keywords in scope
    for kw in _CRIMINAL_KWS:
        if re.search(kw, scope):
            return {"name": "关联刑事诉讼", "confidence": 0.85}
    # Criminal case number in scope
    if _CRIMINAL_CASE_PAT.search(scope):
        return {"name": "关联刑事诉讼", "confidence": 0.82}

    # ── Priority 3: Administrative ──
    for kw in _ADMIN_KWS:
        if re.search(kw, scope):
            return {"name": "关联行政诉讼", "confidence": 0.8}
    if _ADMIN_CASE_PAT.search(scope):
        return {"name": "关联行政诉讼", "confidence": 0.77}

    # ── Priority 4: Arbitration ──
    # "仲裁案件 / 仲裁程序 / 仲裁庭" in the suspension reason scope
    # indicates the associated case is an arbitration proceeding.
    for kw in [r"仲裁案件", r"仲裁程序", r"仲裁庭", r"仲裁委", r"商事仲裁"]:
        if re.search(kw, scope):
            return {"name": "关联仲裁案件", "confidence": 0.75}

    # ── Priority 5: Civil ──
    # Civil case number in scope (primary signal)
    if _CIVIL_CASE_PAT.search(scope):
        return {"name": "关联民事诉讼", "confidence": 0.75}
    # Explicit civil case keywords in scope
    for kw in _CIVIL_CASE_KWS:
        if re.search(kw, scope):
            return {"name": "关联民事诉讼", "confidence": 0.72}

    # ── Priority 6: 无法识别 ──
    # Bankruptcy, enforcement, arbitration are NOT valid item-5 drilldown values
    # (they're handled under item-6).  If we can't determine the type, don't guess.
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

    # Priority 2: Keyword-based specific type detection in suspension context.
    # These match factual patterns within item-6 that should be surfaced
    # as distinct drilldown labels even when the judge cited bare 153-1-6.
    scoped = _extract_suspension_context(text)
    search_text = scoped if scoped else text

    # 2a: 证券纠纷代表人诉讼
    if re.search(r"证券.{0,10}(?:纠纷|欺诈|虚假|内幕)", search_text) \
       or re.search(r"代表人诉讼", search_text):
        return {"name": "证券纠纷代表人诉讼", "confidence": 0.78}

    # 2b: 管辖权尚未确定
    if re.search(r"管辖权异议|管辖争议|管辖待定|指定管辖|移送管辖"
                 r"|报请.{0,10}指定管辖|管辖.{0,5}尚未确定", search_text):
        return {"name": "管辖尚未确定", "confidence": 0.78}

    # Priority 3: If item-6 was matched but no specific mapping, mark as 其他
    # (structural — based on legal basis data)
    for lb in legal_bases:
        if lb.get("is_within_153_system") and lb.get("current_equivalent_item") == "6":
            return {"name": "其他", "confidence": 0.6}

    # Priority 4: Keyword-based extraction — SCOPED to suspension context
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
