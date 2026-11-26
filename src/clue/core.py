"""Versioned input, extractive evidence and release-safe reader states."""

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

VERSION = "3.3"
AX_REV = "ba21c20ea1b31ded1ec3e2fb432335077dc4be98"
NLI_REV = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
REASONS = {
    "certainty": "제목 표현의 확실성을 본문과 함께 확인하세요.",
    "condition": "제목의 적용 조건을 본문과 함께 확인하세요.",
    "scope": "제목 표현의 범위를 본문과 함께 확인하세요.",
    "context": "제목과 함께 읽을 본문 근거입니다.",
}
NOTICE = "AI 분석은 기사 사실성이나 투자 안전을 보증하지 않습니다. 표시가 없는 기사에도 이 한계가 적용됩니다."


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def text_hash(text):
    return hashlib.sha256(
        " ".join(unicodedata.normalize("NFC", text).split()).encode()
    ).hexdigest()


def strict_json(s):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("duplicate_json_key")
            obj[k] = v
        return obj

    def nonfinite(_):
        raise ValueError("nonfinite_number")

    return json.loads(s, object_pairs_hook=unique, parse_constant=nonfinite)


def read_json(path):
    return strict_json(Path(path).read_text(encoding="utf-8"))


def rows(path):
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield strict_json(line)


def write_json(path, obj):
    Path(path).write_text(canonical(obj) + "\n", encoding="utf-8")


def validate_article(a):
    keys = {"case_id", "version", "title", "body", "local_inference", "quotation"}
    if not isinstance(a, dict) or set(a) != keys:
        raise ValueError("unexpected_article_schema")
    for field in ("case_id", "version", "title"):
        if not isinstance(a[field], str) or not a[field].strip():
            raise ValueError("missing_" + field)
    if not isinstance(a["body"], str):
        raise ValueError("invalid_body_type")
    for field in ("local_inference", "quotation"):
        if type(a[field]) is not bool:
            raise ValueError("invalid_rights")
    return a


def sentences(body):
    # Offsets are Unicode string offsets into the exact article version.
    pattern = r'.+?(?:[.!?…。！？]+["”’)\]]*(?=\s|$)|(?=\r?\n)|$)'
    out = []
    for m in re.finditer(pattern, body):
        piece = m.group()
        if piece.strip():
            left = m.start() + len(piece) - len(piece.lstrip())
            quote = piece.strip()
            out.append(
                {
                    "id": len(out) + 1,
                    "start": left,
                    "end": left + len(quote),
                    "text": quote,
                }
            )
    return out


def validate_candidate(a, candidate):
    if not isinstance(candidate, dict) or set(candidate) != {
        "claim",
        "reason",
        "support",
        "counter",
    }:
        raise ValueError("candidate_schema")
    claim = candidate["claim"]
    if not isinstance(claim, str) or claim.strip() != a["title"].strip():
        raise ValueError("claim_not_full_title")
    if not isinstance(candidate["reason"], str) or candidate["reason"] not in REASONS:
        raise ValueError("unknown_reason")
    pool = sentences(a["body"])
    quotes = []
    seen = set()
    for key in ("support", "counter"):
        ids = candidate[key]
        if not isinstance(ids, list) or len(ids) > 2:
            raise ValueError("invalid_sentence_list")
        for n in ids:
            if type(n) is not int or not 1 <= n <= len(pool) or n in seen:
                raise ValueError("invalid_sentence_reference")
            seen.add(n)
            quotes.append(dict(pool[n - 1], kind=key))
    if not quotes:
        raise ValueError("no_evidence")
    return quotes


EVIDENCE_VERSION = "v33-extractive-3"


def title_parts(title):
    # Keep source offsets. Split only explicit clause boundaries. Other constructions
    # remain one claim so a reformulated clause can never be attributed to the title.
    cuts = list(
        re.finditer(
            r"(?:…+|\.{3,}|\s+[|／]\s+|\s+(?:그러나|반면|하지만|그리고)\s+)", title
        )
    )
    parts = []
    start = 0
    for end, next_start in [
        *((m.start(), m.end()) for m in cuts),
        (len(title), len(title)),
    ]:
        fragment = title[start:end]
        if fragment.strip():
            left = start + len(fragment) - len(fragment.lstrip())
            value = fragment.strip()
            parts.append({"start": left, "end": left + len(value), "claim": value})
        start = next_start
    return parts


def material_terms(text):
    numbers = set(
        re.findall(
            r"(?<![0-9])[0-9]+(?:[,.][0-9]+)*(?:%|조원|억원|만원|원|배|명|년|개월|일|건)?",
            text,
        )
    )
    names = set(
        re.findall(
            r"([가-힣A-Za-z0-9]{2,}(?:전자|은행|증권|제약|전력|보험|그룹))(?=[은는이가을를의와과에\s,·.]|$)",
            text,
        )
    )
    return numbers, names


def checked_preview(a, candidate, relations, part_relations=None):
    quotes = validate_candidate(a, candidate)
    if len(relations) != len(quotes):
        raise ValueError("missing_nli")
    for q, rel in zip(quotes, relations):
        expected = "entailment" if q["kind"] == "support" else "contradiction"
        if (
            set(rel) != {"entailment", "neutral", "contradiction"}
            or not all(
                type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1
                for v in rel.values()
            )
            or not math.isclose(sum(rel.values()), 1, abs_tol=1e-4)
        ):
            raise ValueError("invalid_nli_probabilities")
        if rel[expected] <= max(v for k, v in rel.items() if k != expected):
            raise ValueError("citation_relation_unconfirmed")
        if a["body"][q["start"] : q["end"]] != q["text"]:
            raise ValueError("citation_version_mismatch")
    parts = title_parts(a["title"])
    if len(parts) > 1:
        if not isinstance(part_relations, list) or len(part_relations) != len(parts):
            raise ValueError("compound_claims_unchecked")
        for part, relset in zip(parts, part_relations):
            if part["claim"] != a["title"][part["start"] : part["end"]] or len(
                relset
            ) != len(quotes):
                raise ValueError("compound_claim_alignment")
            found = False
            for q, values in zip(quotes, relset):
                typ = "entailment" if q["kind"] == "support" else "contradiction"
                if (
                    isinstance(values, dict)
                    and set(values) == {"entailment", "neutral", "contradiction"}
                    and all(
                        type(v) in (int, float) and 0 <= v <= 1 for v in values.values()
                    )
                    and math.isclose(sum(values.values()), 1, abs_tol=1e-4)
                    and values[typ] > max(v for k, v in values.items() if k != typ)
                ):
                    found = True
            if not found:
                raise ValueError("unsupported_title_clause")
    support = [q["text"] for q in quotes if q["kind"] == "support"]
    if support:
        # For a full-title entailment the union of support quotes must identify its
        # stated figures and recognizable organizations. Unknown aliases abstain.
        required = material_terms(a["title"])
        found = material_terms(" ".join(support))
        if any(need - have for need, have in zip(required, found)):
            raise ValueError("unsupported_title_value_or_entity")
    # All variable names, prices and numbers in the public explanation come
    # directly from the verified verbatim title and quotes.
    return {
        "claim": a["title"],
        "reason": REASONS[candidate["reason"]],
        "quotes": quotes,
        "notice": NOTICE,
    }
