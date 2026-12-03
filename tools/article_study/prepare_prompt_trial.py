"""Freeze the #79 nonsealed first versions and authored selector challenges, without labels in the model input."""

import argparse
import hashlib
from pathlib import Path

from clue.citation import parts_of
from clue.core import canonical, digest, read_json, rows, sentences, text_hash, validate_article, write_json


def link(support=(), counter=()):
    return {"support": list(support), "counter": list(counter)}


def contrasts():
    # Each family rotates the source position. These fictional texts are evaluation fixtures.
    events = (
        ("가상미로항공", "엔진 정비 계약을", "갱신했다", "갱신하지 않았다"),
        ("가상보리식품", "곡물 구매 계약을", "연장했다", "연장하지 않았다"),
        ("가상유리해운", "선박 용선 계약을", "해지했다", "해지하지 않았다"),
        ("가상푸른화학", "원료 공급 계약을", "변경했다", "변경하지 않았다"),
    )
    for j, (firm, obj, yes, no) in enumerate(events):
        subj = firm + ("은" if (ord(firm[-1]) - 0xAC00) % 28 else "는")
        heading = f"{subj} 올해 {obj} {yes}"
        denied = f"{subj} 올해 {obj} {no}"
        unrelated = f"{subj} 연락처를 안내했다."
        second = "가상누리상사가 해외 지점을 폐쇄했다"
        parts = (
            # kind, title, original sentences, acceptable complete sets of claim links
            ("repeat", heading, [heading + ".", unrelated, heading + ".", "안내문도 배포됐다."],
             [[link([1])], [link([3])]]),
            ("denial", heading, [unrelated, denied + ".", "가상여백상사의 창구는 문을 열었다."],
             [[link(counter=[2])]]),
            ("negative_title", denied, [unrelated, denied + "."], [[link([2])]]),
            ("other_actor", heading, [f"가상여백상사는 올해 {obj} {no}.", unrelated], [[link()]]),
            ("other_time", heading, [f"{subj} 지난해 {obj} {no}.", unrelated], [[link()]]),
            ("undecided", heading, [f"{subj} 올해 {obj} 어떻게 처리할지 검토 중이다.", unrelated], [[link()]]),
            ("needed_pair", f"{subj} 올해 발표한 계약의 효력은 감독기관 승인에 달렸다",
             [f"{subj} 올해 {obj} 발표했다.", unrelated, "이 계약은 감독기관이 승인해야만 효력이 생긴다."],
             [[link([1, 3])]]),
            ("mixed", heading + " 그리고 " + second, [heading + ".", unrelated, "가상누리상사는 해외 지점을 폐쇄하지 않았다."],
             [[link([1]), link(counter=[3])]]),
        )
        for kind, title, source, alternatives in parts:
            shift = j % len(source)
            body = "\n".join(source[shift:] + source[:shift])
            cid = f"FP-{j + 1}-{kind}"
            a = dict(case_id=cid, title=title, body=body, version=digest([cid, title, body]),
                     local_inference=True, quotation=True)
            assert len(sentences(body)) == len(source)
            for alternative in alternatives:
                assert len(alternative) == len(parts_of(title))
                for edge in alternative:
                    for role, ids in edge.items():
                        edge[role] = sorted((n - 1 - shift) % len(source) + 1 for n in ids)
            yield a, {"cohort": "challenge", "kind": kind, "alternatives": alternatives}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    published = Path(__file__).resolve().parents[2] / "docs/final_round/evidence/article_lifecycle_100.json"
    if hashlib.sha256(args.historical.read_bytes()).hexdigest() != read_json(published)["input_sha256"]:
        raise ValueError("historical_input_digest_mismatch")
    cases = []
    for row in rows(args.historical):
        article = validate_article(row["articles"][0])
        if row["cohort"] == "real":
            assert not article["quotation"] and row["group"] == text_hash(article["body"])
            ref = {"cohort": "real", "kind": "selection", "alternatives": None}
        else:
            decision = row["decisions"][0]
            if decision == "counter":
                n = row["counter_ids"][0]
                expected = link(counter=[n])
            elif decision == "none":
                assert sentences(article["body"])[0]["text"] == article["title"] + "."
                expected = link([1])
            else:
                assert decision == "hold"
                expected = link()
            ref = {"cohort": "control", "kind": decision, "alternatives": [[expected]]}
        cases.append((article, ref))
    cases.extend(contrasts())
    cases.sort(key=lambda row: digest(row[0]["case_id"]))
    assert len({a["case_id"] for a, _ in cases}) == len(cases) == 232
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (args.out / "articles.jsonl").open("x") as dest:
        for a, _ in cases:
            dest.write(canonical(a) + "\n")
    write_json(args.out / "reference.json", {
        a["case_id"]: dict(r, article_hash=digest(a)) for a, r in cases
    })


if __name__ == "__main__":
    main()
