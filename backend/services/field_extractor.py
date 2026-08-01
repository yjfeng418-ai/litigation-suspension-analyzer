import json
import os
import re
from datetime import datetime
from typing import Any

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

with open(os.path.join(DATA_DIR, "court_regions.json"), "r", encoding="utf-8") as f:
    COURT_REGIONS = json.load(f)

with open(os.path.join(DATA_DIR, "law_article_map.json"), "r", encoding="utf-8") as f:
    LAW_ARTICLE_MAP = json.load(f)


def extract_all_fields(text: str, file_name: str = "") -> dict[str, Any]:
    conf = {"high": 0, "medium": 0, "low": 0}

    def score(level: str):
        conf[level] = conf.get(level, 0) + 1

    result = {
        "court_name": None,
        "court_region": None,
        "court_level": None,
        "decision_date": None,
        "decision_year": None,
        "case_number": None,
        "document_title": None,
        "document_type": None,
        "cause_of_action": None,
        "procedure_stage": None,
        "plaintiff_or_applicant": None,
        "defendant_or_respondent": None,
        "decision_result": None,
        "is_suspension_related": True,
        "legal_basis": [],
        "recognition_status": "pending_review",
        "confidence_score": 0.0,
    }

    if not text or not text.strip():
        result["recognition_status"] = "failed"
        return result

    result["court_name"] = _extract_court_name(text)
    score("high" if result["court_name"] else "low")
    if result["court_name"]:
        region, level = _resolve_court_region_level(result["court_name"])
        result["court_region"] = region
        result["court_level"] = level
        score("high" if region else "medium")
        score("high" if level else "medium")

    result["document_title"] = _extract_document_title(text)
    score("medium" if result["document_title"] else "low")

    result["case_number"] = _extract_case_number(text)
    score("high" if result["case_number"] else "low")

    # Extract year from case number as primary source (case filing year is the
    # standard year for Chinese legal statistics). Fall back to decision date year.
    case_number_year = _extract_year_from_case_number(result["case_number"]) if result["case_number"] else None

    result["document_type"] = _extract_document_type(text)
    result["decision_result"] = result["document_type"]
    score("high" if result["document_type"] != "其他/无法识别" else "low")

    date = _extract_decision_date(text)
    if case_number_year:
        result["decision_year"] = case_number_year
        result["decision_date"] = date.date() if date else None
        score("high")
    elif date:
        result["decision_date"] = date.date()
        result["decision_year"] = date.year
        score("high")
    else:
        score("low")

    result["cause_of_action"] = _extract_cause_of_action(text)
    score("medium" if result["cause_of_action"] else "low")

    result["procedure_stage"] = _extract_procedure_stage(text)
    score("medium" if result["procedure_stage"] else "low")

    plaintiffs, defendants = _extract_parties(text)
    result["plaintiff_or_applicant"] = plaintiffs
    result["defendant_or_respondent"] = defendants
    score("medium" if plaintiffs or defendants else "low")

    result["application_subject"] = _extract_application_subject(text)
    score("medium" if result["application_subject"] and result["application_subject"] != "其他/不明" else "low")

    result["legal_basis"] = _extract_legal_basis(text)
    score("high" if result["legal_basis"] else "low")

    from services.reason_classifier import classify_reason
    reason = classify_reason(text, result["legal_basis"], result.get("document_type", ""))
    result["suspension_reason"] = reason

    total = conf["high"] + conf["medium"] + conf["low"]
    result["confidence_score"] = round((conf["high"] * 1.0 + conf["medium"] * 0.5) / max(total, 1), 2)
    return result


def _extract_court_name(text: str) -> str | None:
    # Only search in the document header area (first 600 chars).
    # The real court name is always near the top of the document;
    # "最高人民法院" references in legal citations appear much later.
    header = text[:600]

    patterns = [
        r"([^\n，。；]{2,20}中级人民法院)",
        r"([^\n，。；]{2,20}人民法院)",
        r"([^\n，。；]{0,6}高级人民法院)",
        r"(\S{2,20}知识产权法院)",
        r"(\S{2,20}互联网法院)",
        r"(\S{2,20}金融法院)",
        r"(\S{2,20}海事法院)",
        r"(最高人民法院)",
    ]
    for pat in patterns:
        m = re.search(pat, header)
        if m:
            name = m.group(1).strip()
            if len(name) >= 4 and ("法院" in name):
                return _normalize_court_name(name)
    return None


def _normalize_court_name(name: str) -> str:
    name = re.sub(r"^.*?[，。；\n]", "", name)
    name = name.strip()
    stop_words = ["审判长", "审判员", "代理审判员", "人民陪审员", "书记员", "法官助理"]
    for w in stop_words:
        if w in name:
            name = name[: name.index(w)]
    return name.strip()


def _resolve_court_region_level(court_name: str) -> tuple[str | None, str | None]:
    by_kw = COURT_REGIONS.get("by_keyword", {})
    for keyword, info in by_kw.items():
        if keyword in court_name:
            return info["region"], info["level"]

    level = None
    if "高级人民法院" in court_name:
        level = "高级"
    elif "中级人民法院" in court_name or "海事法院" in court_name or "知识产权法院" in court_name or "互联网法院" in court_name or "金融法院" in court_name:
        level = "中级"
    elif "人民法院" in court_name:
        level = "基层"

    by_province = COURT_REGIONS.get("by_province", {})
    for province, info in by_province.items():
        if not info["region"]:
            continue
        keywords = info.get("level_keywords", [])
        for kw in keywords:
            if kw and kw in court_name:
                return info["region"], level

        if province in court_name and province not in ("海事", "知识产权", "互联网", "金融", "铁路运输", "解放军", "军事"):
            return info["region"], level

    aliases = COURT_REGIONS.get("region_aliases", {})
    for alias, full in aliases.items():
        if alias in court_name:
            return full, level

    return None, level


def _extract_case_number(text: str) -> str | None:
    # (2024)京0105民初12345号
    m = re.search(r"[(（［\[]\s*(\d{4})\s*[)）］\]]\s*([^，。；\n]{3,30}?[号字])", text)
    if m:
        return f"({m.group(1)}){m.group(2).strip()}"
    # 案号：XXX
    m = re.search(r"案\s*号[：:]\s*(.{5,40})", text)
    if m:
        return m.group(1).strip()
    return None


def _extract_year_from_case_number(case_number: str) -> int | None:
    """Extract the 4-digit filing year from a case number like (2024)京0105民初12345号."""
    if not case_number:
        return None
    m = re.search(r"[\[（(［]\s*(\d{4})\s*[\]）)］]", case_number)
    if m:
        y = int(m.group(1))
        current_year = datetime.now().year
        if 1990 <= y <= current_year:
            return y
    # Fallback: first 4-digit number in the string
    m = re.search(r"(\d{4})", case_number)
    if m:
        y = int(m.group(1))
        current_year = datetime.now().year
        if 1990 <= y <= current_year:
            return y
    return None


def _extract_document_title(text: str) -> str | None:
    lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
    for line in lines[:5]:
        if re.search(r"(?:裁定书|判决书|决定书|通知书|调解书)", line):
            return line[:100]
        if "人民法院" in line and len(line) < 30:
            continue
        if line and len(line) <= 100 and not re.match(r"^[一-鿿]{2,30}(?:高级|中级|基层)?人民法院$", line):
            if any(kw in line for kw in ["民事", "刑事", "行政", "裁定", "判决", "决定", "通知", "调解"]):
                return line[:100]
    return None


def _extract_document_type(text: str) -> str:
    # Search in the ruling conclusion region — from near the LAST
    # "裁定如下/判决如下" to end of text.  This avoids matching
    # party arguments or procedural history in the document body.
    search_text = text
    ruling_matches = list(re.finditer(r"(?:裁定如下|判决如下)", text))
    if ruling_matches:
        last_ruling = ruling_matches[-1]
        start = max(0, last_ruling.start() - 300)
        end = min(len(text), last_ruling.end() + 300)
        search_text = text[start:end]

    types_check = [
        ("不予中止诉讼", ["不予中止", "不准中止"]),
        ("驳回中止申请", ["驳回.{0,30}中止", "中止.{0,30}申请.{0,10}驳回"]),
        ("裁定中止诉讼", ["中止.{0,10}诉讼", "诉讼.{0,10}中止", "裁定.{0,10}中止"]),
        ("执行中止", ["执行.{0,10}中止", "中止执行"]),
        ("仲裁程序中止", ["仲裁.{0,10}中止"]),
        ("恢复审理", ["恢复审理", "恢复诉讼"]),
    ]

    for type_name, keywords in types_check:
        for kw in keywords:
            if re.search(kw, search_text, re.DOTALL):
                return type_name

    return "其他/无法识别"


_LEGAL_CONTEXT_PATTERNS = [
    r"(?:民事诉讼法|刑事诉讼法|行政诉讼法|企业破产法|仲裁法|刑法|民法|宪法)",
    r"第\s*[\d一二三四五六七八九十百零〇]+\s*条",
    r"(?:修正|施行|公布|制定|修订|通过|发布)",
    r"中华人民共和国",
]


def _near_legal_context(match_start: int, text: str, window: int = 80) -> bool:
    """Check if a date match is near legal reference text (law name, article, etc.)."""
    ctx_start = max(0, match_start - window)
    ctx_end = min(len(text), match_start + window)
    ctx = text[ctx_start:ctx_end]
    for pat in _LEGAL_CONTEXT_PATTERNS:
        if re.search(pat, ctx):
            return True
    return False


def _extract_decision_date(text: str) -> datetime | None:
    current_year = datetime.now().year
    MIN_YEAR = 1990

    patterns = [
        (r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", "arabic"),
        (r"(\d{4})\s*[-/\.]\s*(\d{1,2})\s*[-/\.]\s*(\d{1,2})", "arabic"),
        (r"([零〇O一二三四五六七八九]{2,4})\s*年\s*([一二三四五六七八九十廿卅]{1,3})\s*月\s*([一二三四五六七八九十廿卅]{1,3})\s*日", "chinese"),
    ]

    # Priority 1: dates near the end of the document (signature area)
    # Prefer Chinese dates (二〇二三年) over Arabic (2022年) — ruling dates use Chinese format
    tail = text[-600:] if len(text) > 600 else text
    if "审判" in tail or "书记" in tail:
        tail_matches = []
        for pat, style in patterns:
            for m in re.finditer(pat, tail):
                y, m_val, d = _try_parse_date(m, style)
                if y and MIN_YEAR <= y <= current_year and 1 <= m_val <= 12 and 1 <= d <= 31:
                    # Chinese format = much higher score (near the document end = more likely the ruling date)
                    score = m.start() + (1000 if style == "chinese" else 0)
                    tail_matches.append((score, y, m_val, d))
        if tail_matches:
            tail_matches.sort(key=lambda x: x[0], reverse=True)
            _, y, m_val, d = tail_matches[0]
            return datetime(y, m_val, d)

    # Priority 2: dates near explicit date-context keywords
    context_keywords = [r"裁定日期", r"作出日期", r"裁判日期", r"日期"]
    for kw in context_keywords:
        m_ctx = re.search(kw, text)
        if m_ctx:
            ctx_start = max(0, m_ctx.start() - 100)
            ctx_end = min(len(text), m_ctx.end() + 100)
            ctx = text[ctx_start:ctx_end]
            for pat, style in patterns:
                for m in re.finditer(pat, ctx):
                    y, m_val, d = _try_parse_date(m, style)
                    if y and MIN_YEAR <= y <= current_year and 1 <= m_val <= 12 and 1 <= d <= 31:
                        return datetime(y, m_val, d)

    # Priority 3: full text scan with legal-context exclusion
    candidates = []
    for pat, style in patterns:
        for m in re.finditer(pat, text):
            y, m_val, d = _try_parse_date(m, style)
            if not y:
                continue
            if not (MIN_YEAR <= y <= current_year and 1 <= m_val <= 12 and 1 <= d <= 31):
                continue
            near_legal = _near_legal_context(m.start(), text)
            # Prefer dates later in the document; penalize legal-context proximity
            score = m.start() - (1000 if near_legal else 0)
            candidates.append((score, y, m_val, d))

    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        _, y, m_val, d = candidates[0]
        return datetime(y, m_val, d)

    return None


def _try_parse_date(m, style: str) -> tuple[int | None, int, int]:
    """Parse a regex match into (year, month, day). Returns (None,0,0) on failure."""
    try:
        groups = m.groups()
        if style == "arabic":
            return int(groups[0]), int(groups[1]), int(groups[2])
        else:
            y = _cn_year_to_int(groups[0])
            m_val = _cn_num_to_int(groups[1])
            d = _cn_num_to_int(groups[2])
            return y, m_val, d
    except (ValueError, IndexError, TypeError):
        return None, 0, 0


_CHINESE_NUMS = {
    "零": 0, "〇": 0, "O": 0,
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
    "十": 10, "廿": 20, "卅": 30,
    "百": 100, "千": 1000,
}


def _cn_num_to_int(s: str) -> int:
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    s = s.strip()
    if s in _CHINESE_NUMS:
        return _CHINESE_NUMS[s]

    result = 0
    section = 0
    for ch in s:
        if ch in _CHINESE_NUMS:
            val = _CHINESE_NUMS[ch]
            if val >= 10:
                if section == 0:
                    section = 1
                result += section * val
                section = 0
            else:
                section = val
        else:
            return 0
    result += section
    return result


def _cn_year_to_int(s: str) -> int:
    """Convert Chinese year like '二〇二四' or '二零二四' to 2024."""
    if s.isdigit():
        return int(s)
    result = 0
    for ch in s:
        if ch in _CHINESE_NUMS:
            val = _CHINESE_NUMS[ch]
            if val < 10:
                result = result * 10 + val
            else:
                return 0
        else:
            return 0
    return result


def _extract_cause_of_action(text: str) -> str | None:
    m = re.search(r"案\s*由[：:]\s*(.{2,80}?)(?:\n|。|，)", text[:1000])
    if m:
        return m.group(1).strip()
    m = re.search(r"((?:[^\n，。；]{2,20}(?:纠纷|争议|侵权|合同|权属|确认)))", text[:800])
    if m:
        return m.group(1).strip()
    return None


def _extract_procedure_stage(text: str) -> str | None:
    text_300 = text[:600]
    checks = [
        ("二审", ["二审", "二审程序", "上诉", "上诉人", "被上诉人", "二审法院"]),
        ("再审", ["再审", "审判监督程序", "再审申请人", "抗诉"]),
        ("执行", ["执行程序", "执行案件", "执行法院", "执行异议"]),
        ("仲裁", ["仲裁程序", "仲裁庭", "仲裁委员会"]),
        ("一审", ["一审", "一审程序", "一审法院"]),
    ]
    for stage, keywords in checks:
        for kw in keywords:
            if kw in text_300:
                return stage
    return None


def _clean_party_name(raw: str) -> str:
    """Remove prefixes like （原审原告）, 原审被告, etc."""
    raw = raw.strip().lstrip("：:").strip()
    raw = re.sub(r"^[（(][^）)]*[）)]\s*", "", raw)
    raw = re.sub(r"^(?:原审|一审|二审|再审|申请)?(?:原告|被告|申请人|被申请人|上诉人|被上诉人|申请执行人|被执行人)\s*", "", raw)
    raw = raw.strip().lstrip("：:").strip()
    return raw


def _extract_parties(text: str) -> tuple[str | None, str | None]:
    plaintiff = None
    defendant = None

    # Try to find plaintiff — handle patterns like "原告：张三", "（原审原告）：张三", "上诉人（原审原告）：张三"
    m = re.search(r"(?:原告|申请人|上诉人|再审申请人|申请执行人)\s*[）)]?\s*[：:]\s*([^\n，。；]{2,50})", text[:1500])
    if m:
        plaintiff = _clean_party_name(m.group(1))

    m = re.search(r"(?:被告|被申请人|被上诉人|被申请执行人|被执行人)\s*[）)]?\s*[：:]\s*([^\n，。；]{2,50})", text[:1500])
    if m:
        defendant = _clean_party_name(m.group(1))

    return plaintiff, defendant


def _extract_application_subject(text: str) -> str:
    """Identify who applied for suspension, using flexible context matching."""

    # 1. Find candidate sentences that contain suspension-related semantics
    suspension_clues = [
        r"中止", r"中止诉讼", r"中止审理", r"暂停审理", r"暂缓审理",
        r"待另有?案", r"待相关案件", r"待刑事", r"待鉴定", r"待破产",
        r"待\S{0,4}程序", r"恢复审理", r"依职权",
    ]
    clauses = re.split(r"[。；\n]", text)
    candidates = []
    for clause in clauses:
        for clue in suspension_clues:
            if re.search(clue, clause):
                candidates.append(clause)
                break

    scope = "\n".join(candidates)
    if not scope:
        scope = text  # single-sentence or very short document

    # Exclusion patterns — not suspension applications
    exclusions = [
        r"追加.{0,6}被执行人", r"变更.{0,6}被执行人",
        r"撤销.{0,4}裁定", r"财产保全", r"驳回.{0,4}诉讼请求",
        r"继续审理", r"依法判决", r"诉讼请求",
    ]

    # 2. Check if a clause contains subject + action + suspension semantics
    def _has_subject(clause: str, group: str) -> bool:
        if group == "双方":
            return bool(re.search(r"双方|双方当事人|原被告双方|各方当事人|一致同意|共同申请", clause))
        if group == "第三人":
            return bool(re.search(r"第三人", clause))
        if group == "原告":
            return bool(re.search(r"原告|申请人|上诉人|再审申请人|申请执行人|执行申请人", clause))
        if group == "被告":
            return bool(re.search(r"被告|被申请人|被上诉人|被执行人", clause))
        return False

    def _has_suspension(clause: str) -> bool:
        return bool(re.search(
            r"中止|中止审理|中止诉讼|暂停审理|暂缓审理|待另有?案|待刑事"
            r"|待鉴定|待破产|待.{0,4}程序|暂不审理|应待.{0,10}后",
            clause))

    def _has_request(clause: str) -> bool:
        return bool(re.search(
            r"申请|请求|提出.{0,10}(?:中止|暂停|暂缓)|主张.{0,10}(?:中止|暂停|暂缓)"
            r"|要求.{0,10}(?:中止|暂停|暂缓)"
            r"|认为.{0,20}(?:应当|应|该)(?:中止|暂停|暂缓|待)"
            r"|应待.{0,10}(?:审|处理|结案)"
            r"|同意|协商一致|达成一致|一致同意",
            clause))

    def _is_excluded(clause: str) -> bool:
        for pat in exclusions:
            if re.search(pat, clause):
                return True
        return False

    def _qualifies(clause: str, group: str) -> bool:
        return _has_subject(clause, group) and _has_suspension(clause) and _has_request(clause) and not _is_excluded(clause)

    # Priority 1: 双方共同申请
    for c in candidates:
        if _qualifies(c, "双方"):
            return "双方共同申请"

    # Priority 2: 第三人
    for c in candidates:
        if _qualifies(c, "第三人"):
            return "第三人"

    # Priority 3: 原告/申请人
    for c in candidates:
        if _qualifies(c, "原告"):
            return "原告/申请人"

    # Priority 3 (same tier): 被告/被申请人
    for c in candidates:
        if _qualifies(c, "被告"):
            return "被告/被申请人"

    # Priority 4: 法院依职权 — only explicit 依职权 wording
    for c in candidates:
        if re.search(r"本院.{0,3}依职权|法院依职权|依职权.{0,5}中止|依职权.{0,5}裁定", c):
            return "法院依职权"

    return "其他/不明"


def _is_complete_law_basis(law_name: str, article: str, lb_type: str) -> bool:
    """A legal basis is complete if it has a non-empty law name, article number, and valid type."""
    return bool(
        law_name and law_name.strip()
        and article and article.strip()
        and lb_type in ("law", "judicial_interpretation", "regulation")
    )


def _classify_law_type(law_name: str) -> str:
    if not law_name:
        return "unknown"
    if "最高人民法院" in law_name or "最高法" in law_name:
        return "judicial_interpretation"
    if "国务院" in law_name or "部" in law_name or "条例" in law_name:
        return "regulation"
    if any(w in law_name for w in ["法", "法典", "诉讼法", "破产法", "仲裁法", "民法典"]):
        return "law"
    return "unknown"


def _scan_continuations(text: str, start_pos: int, law_name: str,
                        is_ji: bool, seen: set) -> list[dict]:
    """Scan for additional articles connected by 、/，/；/和/及 after a matched law name."""
    results = []
    ctx = text[start_pos:start_pos + 300]
    # Continuation pattern: delimiter + article + optional paragraph + optional item
    cont_pat = re.compile(
        r"\s*[、，；和及]\s*(?:第\s*([\d一二三四五六七八九十百零〇]+)\s*条)?"
        r"(?:\s*(?:第\s*[（(]?([\d一二三四五六七八九十]+)[）)]?\s*[款项]))*"
    )
    for m in cont_pat.finditer(ctx):
        article = _parse_article_number(m.group(1) or "")
        item = _parse_article_number(m.group(2) or "") if m.group(2) else None
        key = f"{law_name}:{article}:{item}"
        if article and key not in seen:
            # Check we haven't crossed into a new law: look for another 《 in between
            between = text[start_pos:start_pos + m.start()]
            if '《' in between:
                # A new law name appeared — stop scanning
                break
            seen.add(key)
            seen.add(f":{article}:{item}")
            lb_type = "judicial_interpretation" if is_ji else _classify_law_type(law_name)
            is_complete = _is_complete_law_basis(law_name, article, lb_type)
            basis = {
                "original_law_name": law_name,
                "original_article_number": article,
                "original_item_number": item,
                "original_legal_text": m.group(0).strip(),
                "legal_basis_type": lb_type,
                "is_complete": is_complete,
            }
            basis.update(_normalize_article(law_name, article, item or ""))
            results.append(basis)
        elif not article:
            # No more articles in the continuation chain
            break
    return results


def _find_judgment_basis_region(text: str) -> str:
    """Extract the final judgment basis section where court cites applicable laws.
    Anchors on the LAST '裁定如下/判决如下' to avoid first-instance quoted rulings."""
    if not text:
        return ""

    # Find the LAST occurrence of 裁定如下/判决如下
    last_ruling = -1
    ruling_match = None
    for m in re.finditer(r"(?:裁定如下|判决如下)", text):
        last_ruling = m.start()
        ruling_match = m

    if ruling_match is None:
        # No ruling found — fall back to single-sentence extraction
        for kw in ["依照", "依据", "根据"]:
            idx = text.rfind(kw)
            if idx >= 0:
                end_idx = text.find("。", idx)
                if end_idx < 0:
                    end_idx = len(text)
                snippet = text[idx:end_idx]
                if "之规定" in snippet:
                    return snippet
        return ""

    # Search backward from the last ruling to find nearest keyword.
    # Use regex to tolerate OCR/PDF whitespace (e.g. "依\n照").
    # Priority: 依\s*照 > 依\s*据 > 根\s*据
    before_ruling = text[:last_ruling]
    kw_patterns = [
        (r"依\s*照", "依照"),
        (r"依\s*据", "依据"),
        (r"根\s*据", "根据"),
    ]
    for pat, _name in kw_patterns:
        last_match = None
        for m in re.finditer(pat, before_ruling):
            last_match = m
        if last_match:
            return text[last_match.start():ruling_match.end()]

    # Fallback: 综上/据此/为此 before last ruling
    for phrase in ["综上", "据此", "为此"]:
        idx = before_ruling.rfind(phrase)
        if idx >= 0:
            return text[idx:ruling_match.end()]

    return ""


def _extract_legal_basis(text: str) -> list[dict]:
    results = []
    seen = set()

    # Restrict to judgment basis region
    search_text = _find_judgment_basis_region(text)
    if not search_text:
        return results  # No clear judgment basis — return empty, do not fallback to full text

    # Normalize OCR spaces within Chinese numeral sequences (e.g. "第一百五十 三条" → "第一百五十三条")
    search_text = re.sub(
        r'(?<=[一二三四五六七八九十百零〇\d])\s+(?=[一二三四五六七八九十百零〇\d])',
        '', search_text
    )

    # Extract judicial interpretation names from search region
    ji_names = set()
    ji_src = search_text.replace('\n', ' ').replace('\r', ' ')
    ji_endings = r"(?:的解释|的规定|批复|决定|意见|通知|会议纪要|工作座谈会纪要)"
    for m in re.finditer(r"《(最高人民法院关于[^》]{4,200}?" + ji_endings + r")》", ji_src):
        name = m.group(1).strip()
        if len(name) >= 10:
            ji_names.add(name)
    for m in re.finditer(r"(最高人民法院关于[^，。；]{4,200}?" + ji_endings + r")", ji_src):
        name = m.group(1).strip()
        if len(name) >= 10:
            ji_names.add(name)

    # Pattern 1: "依照/依据/根据...《法律》第X条"
    law_contexts = [
        r"(?:依照|依据|根据|综上.*?依照|综上.*?依据)[^。；\n]{0,150}?(?:《([^》]+)》)?\s*(?:第\s*([\d一二三四五六七八九十百零〇]+)\s*条)?(?:\s*(?:第\s*[（(]?([\d一二三四五六七八九十]+)[）)]?\s*[款项]))*",
    ]
    for pat in law_contexts:
        for m in re.finditer(pat, search_text):
            law_name = m.group(1) or ""
            article = _parse_article_number(m.group(2) or "")
            item = _parse_article_number(m.group(3) or "") if m.group(3) else None
            key = f"{law_name}:{article}:{item}"
            if article and key not in seen:
                seen.add(key)
                # Try to match law name with nearby 最高人民法院 reference
                resolved_name = law_name.strip()
                if not resolved_name:
                    for ji in ji_names:
                        if ji in search_text[max(0, m.start()-200):m.end()+50]:
                            resolved_name = ji
                            break
                is_complete = _is_complete_law_basis(resolved_name, article, _classify_law_type(resolved_name))
                basis = {
                    "original_law_name": resolved_name or "",
                    "original_article_number": article,
                    "original_item_number": item,
                    "original_legal_text": m.group(0).strip(),
                    "legal_basis_type": _classify_law_type(resolved_name),
                    "is_complete": is_complete,
                }
                basis.update(_normalize_article(resolved_name, article, item or ""))
                results.append(basis)

                # Scan for continuation articles: same law, connected by 、/，/；/和/及
                if resolved_name:
                    cont_results = _scan_continuations(search_text, m.end(), resolved_name,
                                                       resolved_name in ji_names, seen)
                    results.extend(cont_results)

    # Pattern 2: Standalone "第X条" — prefer direct 《》 match, fall back to nearby ji_name
    region_pat = r"(?:《([^》]+)》)?\s*第\s*([\d一二三四五六七八九十百零〇]+)\s*条(?:\s*(?:第\s*[（(]?([\d一二三四五六七八九十]+)[）)]?\s*[款项]))*"
    for m in re.finditer(region_pat, search_text):
        law_name = m.group(1) or ""
        article = _parse_article_number(m.group(2))
        item = _parse_article_number(m.group(3) or "") if m.group(3) else None
        key = f"{law_name}:{article}:{item}"
        if article and key not in seen:
            seen.add(key)
            resolved_name = law_name.strip()
            # Only link to ji_name if no direct 《》 match AND the ji is very close (within 80 chars)
            if not resolved_name:
                for ji in ji_names:
                    ctx = search_text[max(0, m.start()-80):m.end()+30]
                    if ji in ctx:
                        resolved_name = ji
                        break
            is_complete = _is_complete_law_basis(resolved_name, article, _classify_law_type(resolved_name))
            basis = {
                "original_law_name": resolved_name or "",
                "original_article_number": article,
                "original_item_number": item,
                "original_legal_text": m.group(0).strip(),
                "legal_basis_type": _classify_law_type(resolved_name),
                "is_complete": is_complete,
            }
            basis.update(_normalize_article(resolved_name, article, item or ""))
            results.append(basis)

            if resolved_name:
                cont_results = _scan_continuations(search_text, m.end(), resolved_name,
                                                   resolved_name in ji_names, seen)
                results.extend(cont_results)

    return results


def _parse_article_number(raw: str) -> str:
    if not raw:
        return ""
    raw = raw.strip()
    if raw.isdigit():
        return raw
    try:
        return str(_cn_num_to_int(raw))
    except (ValueError, TypeError):
        return raw


def _normalize_article(law_name: str, article: str, item: str) -> dict:
    is_153 = False
    outside_type = None
    current_art = article
    current_item = item
    law_version = ""

    article_map = LAW_ARTICLE_MAP.get("article_to_current_153", {})
    if article in article_map:
        info = article_map[article]
        is_153 = info.get("is_153_equivalent", False)
        current_art = "153"
        law_version = info.get("law", "")
        if item:
            current_item = item
    elif "民事诉讼法" in law_name or not law_name:
        if article == "153":
            is_153 = True
            current_art = "153"
        else:
            outside_type = "民诉法其他条文"
    else:
        outside_type_map = {
            "企业破产法": "企业破产法",
            "仲裁法": "仲裁法",
            "行政诉讼法": "行政诉讼法",
            "刑事诉讼法": "刑事诉讼法",
        }
        outside_type = outside_type_map.get(law_name, "其他法律/不明")

    return {
        "is_within_153_system": is_153,
        "outside_153_basis_type": outside_type,
        "normalized_law_category": "民诉法诉讼中止一般条款" if is_153 else ("153条体系之外" if outside_type else ""),
        "current_equivalent_article": current_art,
        "current_equivalent_item": current_item or None,
        "law_version": law_version,
    }
