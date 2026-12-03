"""Record a private human adjudication without creating a reader approval."""

from html import escape
import argparse
import os
import time
import tempfile
from pathlib import Path

from clue.attribution import select_excerpts, display_excerpt
from clue.core import canonical, digest, read_json, rows, sentences


def exclusive(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8") as f:
        f.write(canonical(value) + "\n")
        f.flush()
        os.link(f.name, path)


def render_card(article, card, directory):
    body = article["body"]
    blocks = []
    for item in card["excerpts"]:
        fields = display_excerpt(body, item)
        if "화자" in fields:
            label = escape(fields["화자"]) + "의 발언"
            text = fields.get("발언") or fields["간접 보도 원문"]
            if "간접 보도 원문" in fields:
                label += "에 대한 간접 보도"
            context = fields["연속 원문"]
        else:
            label, text = "본문 서술", fields["본문 서술"]
            context = text
        reporting = (
            ("<p>원문의 전달 표현 · " + escape(fields["전달 표현"]) + "</p>")
            if "전달 표현" in fields
            else ""
        )
        if "발언 문장의 표기" in fields:
            reporting += (
                "<p>발언 문장의 표기 · " + escape(fields["발언 문장의 표기"]) + "</p>"
            )
        if "보도 또는 기록 출처" in fields:
            reporting += "<p>출처 · " + escape(fields["보도 또는 기록 출처"]) + "</p>"
        blocks.append(
            f"<section><h2>{label}</h2><blockquote>{escape(text)}</blockquote>{reporting}"
            f"<details><summary>원문에서 확인하기</summary><p>{escape(context)}</p></details></section>"
        )
    html = (
        "<!doctype html><html lang='ko'><meta charset='utf-8'><title>비공개 인용 검토</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>body{max-width:42rem;margin:2rem auto;padding:0 1rem;font:1rem/1.7 system-ui}"
        "blockquote{margin:0}section{margin:2rem 0}summary{cursor:pointer}p{white-space:pre-wrap}</style>"
        f"<main><p>비공개 검토 화면</p><h1>{escape(article['title'])}</h1><p>{escape(card['notice'])}</p>"
        + "".join(blocks)
        + "</main></html>"
    )
    path = directory / "preview.html"
    with tempfile.NamedTemporaryFile(
        dir=directory, mode="w", encoding="utf-8", delete=False
    ) as f:
        f.write(html)
    os.replace(f.name, path)
    return path


def review(article, record, directory, ask=input, show=print):
    binding = dict(
        case_id=article["case_id"],
        version=article["version"],
        article_hash=digest(article),
    )
    if (
        any(record.get(k) != v for k, v in binding.items())
        or not article["local_inference"]
    ):
        raise ValueError("source_or_rights_mismatch")
    card = record.get("card")
    if (
        record.get("status") != "needs_human_review"
        or record.get("public") is not False
        or not isinstance(card, dict)
        or card.get("version") != binding["version"]
        or card.get("title") != article["title"]
    ):
        raise ValueError("no_current_review_candidate")
    if "body_event" in card:
        raise ValueError("generated_summary_not_adopted")
    pool = sentences(article["body"])
    ids = card["representative_ids"]
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 2
        or any(type(i) is not int or not 1 <= i <= len(pool) for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("invalid_representative_ids")
    if not card.get("excerpts") or card["excerpts"] != select_excerpts(
        article["body"], pool, ids
    ):
        raise ValueError("attribution_or_review_version_mismatch")
    trace = record.get("trace", {})
    fields = [display_excerpt(article["body"], item) for item in card["excerpts"]]
    if trace.get("selection", {}).get("retained") != ids or trace.get(
        "witness_input_hash"
    ) != digest({"전체 본문": article["body"], "인용": fields}):
        raise ValueError("witness_input_changed")
    target = directory / digest(binding)
    target.mkdir(mode=0o700, exist_ok=True)
    blind = target / "blind.json"
    if (target / "decision.json").exists():
        raise FileExistsError("review_already_completed")
    resumed = blind.exists()
    start = time.monotonic()
    show(article["title"])
    for s in pool:
        show(f"[{s['id']}] {s['text']}")
    if not resumed:
        first = ask("원문 선판정 [별개/연결/불명] ").strip()
        if first not in {"별개", "연결", "불명"}:
            raise ValueError("invalid_blind_decision")
        exclusive(
            blind,
            dict(
                **binding, decision=first, locked_at=time.time(), card_hash=digest(card)
            ),
        )
    elif read_json(blind).get("card_hash") != digest(card):
        raise ValueError("review_candidate_changed")
    show("본문에서 다루는 내용 · 원문 인용")
    for item in card["excerpts"]:
        for label, text in display_excerpt(article["body"], item).items():
            show(f"{label} · {text}")
    show(f"원문 펼침 화면 · {render_card(article, card, target)}")
    show(card["notice"])
    source = ask(
        "제공처 기록에서 제목·본문 짝과 전문 버전을 확인했습니까? [확인/미확인] "
    ).strip()
    if source not in {"확인", "미확인"}:
        raise ValueError("source_check_required")
    first = read_json(blind)["decision"]
    relation = ask("AI 자료 열람 후 최종 사건 관계 [별개/연결/불명] ").strip()
    quote = ask(
        "대표 인용이 문구와 본문 중심 사건을 뒷받침합니까? [적합/부적합/불명] "
    ).strip()
    if relation not in {"별개", "연결", "불명"} or quote not in {
        "적합",
        "부적합",
        "불명",
    }:
        raise ValueError("review_incomplete")
    changed = ask("선판정에서 변경한 원문 근거 ").strip() if first != relation else None
    why = ask("최종 판단 근거 또는 보류 사유 ").strip()
    if not why or (first != relation and not changed):
        raise ValueError("review_incomplete")
    decision = (
        "수용" if (source, relation, quote) == ("확인", "별개", "적합") else "보류"
    )
    exclusive(
        target / "decision.json",
        dict(
            **binding,
            card_hash=digest(card),
            decision=decision,
            final_relation=relation,
            representative_quote=quote,
            changed_reason=changed,
            reason=why,
            source_checked=source == "확인",
            review_seconds=None if resumed else time.monotonic() - start,
            public=False,
        ),
    )
    return target


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "results", "case", "out"):
        p.add_argument("--" + key, required=True)
    args = p.parse_args()

    def one(path):
        matched = [r for r in rows(path) if r["case_id"] == args.case]
        if len(matched) != 1:
            raise ValueError("case_not_unique")
        return matched[0]

    dest = Path(args.out)
    dest.mkdir(mode=0o700, exist_ok=True)
    print(review(one(args.input), one(args.results), dest))
