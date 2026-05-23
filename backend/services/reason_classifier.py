import json
import os
import re
from typing import Any

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

with open(os.path.join(DATA_DIR, "suspension_keywords.json"), "r", encoding="utf-8") as f:
    KW = json.load(f)

# Document types where the court did NOT approve the suspension
# If primary_reason exists, it may reflect applicant's argument, not court's ruling
NON_APPROVAL_TYPES = {
    "不予中止诉讼",
    "驳回中止申请",
}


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

    primary = _classify_primary(legal_bases, text)
    result["primary_reason"] = primary["name"]
    result["primary_reason_code"] = primary["code"]
    result["confidence_score"] += primary["confidence"] * 0.4

    if primary["code"] == "related_case":
        sub = _classify_related_case_type(text)
        result["related_case_type"] = sub["name"]
        result["confidence_score"] += sub["confidence"] * 0.2

    elif primary["code"] == "other_153":
        sub = _classify_other_reason(text)
        result["secondary_reason"] = sub["name"]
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


def _classify_primary(legal_bases: list[dict], text: str) -> dict:
    # Step 1: Check if any legal basis maps to 153 system with specific item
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

    # Step 2: Score all primary reasons by keyword match
    scores = {}
    for key, info in KW.get("primary_reasons", {}).items():
        if key == "7":
            continue
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, text):
                score += info.get("weight", 1)
        if score > 0:
            scores[key] = (info, score)

    if scores:
        best_key = max(scores, key=lambda k: scores[k][1])
        info = scores[best_key][0]
        conf = min(0.8, scores[best_key][1] / 15)
        return {"name": info["name"], "code": info["code"], "confidence": conf}

    # Step 3: Check if any legal basis is outside 153 system
    for lb in legal_bases:
        if lb.get("outside_153_basis_type"):
            return {
                "name": KW["primary_reasons"]["7"]["name"],
                "code": "outside_153",
                "confidence": 0.6,
            }

    # Step 4: Check general suspension-related keywords
    if re.search(r"中止|中止诉讼|暂停审理", text):
        return {
            "name": KW["primary_reasons"]["6"]["name"],
            "code": "other_153",
            "confidence": 0.3,
        }

    return {"name": None, "code": "unclassified", "confidence": 0.0}


def _classify_related_case_type(text: str) -> dict:
    scores = {}
    for name, info in KW.get("related_case_types", {}).items():
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, text):
                score += info.get("weight", 1)
        if score > 0:
            scores[name] = score

    if scores:
        best = max(scores, key=scores.get)
        conf = min(0.9, scores[best] / 12)
        return {"name": best, "confidence": conf}

    return {"name": "关联案件类型不明", "confidence": 0.1}


def _classify_other_reason(text: str) -> dict:
    scores = {}
    for name, info in KW.get("other_reasons", {}).items():
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, text):
                score += info.get("weight", 1)
        if score > 0:
            scores[name] = score

    if scores:
        best = max(scores, key=scores.get)
        conf = min(0.85, scores[best] / 10)
        return {"name": best, "confidence": conf}

    return {"name": "其他/无法归类", "confidence": 0.1}


def _classify_outside_153_type(legal_bases: list[dict], text: str) -> dict:
    for lb in legal_bases:
        if lb.get("outside_153_basis_type"):
            return {"name": lb["outside_153_basis_type"], "confidence": 0.8}

    scores = {}
    for name, info in KW.get("outside_153_types", {}).items():
        score = 0
        for kw in info.get("keywords", []):
            if re.search(kw, text):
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
