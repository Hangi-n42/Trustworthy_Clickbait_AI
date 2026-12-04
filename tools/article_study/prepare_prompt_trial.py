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


def confirmation_cases():
    # Distinct investment events; freeze the authored references before A100 inference.
    examples = (
        ("direct", "가상은솔운용이 분배금 지급일을 공지했다",
         ["가상은솔운용은 투자자에게 분배금 지급일을 알렸다.", "설명회 자료는 별도로 배포한다."], [[link([1])]]),
        ("denial", "가상다온제련이 이번 이사회에서 유상증자를 의결했다",
         ["안건 심의는 오전에 시작됐다.", "가상다온제련 이사회는 이번 회의에서 유상증자안을 부결했다."], [[link(counter=[2])]]),
        ("other_actor", "가상바른전력이 올해 전력망 인수를 완료했다",
         ["가상고운전력은 올해 전력망을 인수하지 않았다.", "가상바른전력은 설명회 장소를 공지했다."], [[link()]]),
        ("other_time", "가상해람자산이 이번 분기에 물류센터를 매각했다",
         ["가상해람자산은 지난 분기에 물류센터를 매각하지 않았다.", "이번 분기 보고서 양식이 변경됐다."], [[link()]]),
        ("undecided", "가상오름보험이 해외 채권 편입을 완료했다",
         ["가상오름보험은 해외 채권 편입 가능성을 검토 중이라고 전했다."], [[link()]]),
        ("negative_title", "가상가람광업이 올해 신규 광구를 취득하지 않았다",
         ["올해 가상가람광업의 신규 광구 취득은 없었다.", "현장 점검 일정이 공개됐다."], [[link([1])]]),
        ("needed_pair", "가상하늬산업의 공장 매각 계약은 채권단 동의를 받아야 효력이 생긴다",
         ["가상하늬산업이 공장 매각 계약을 맺었다.", "대상 공장은 항구와 인접해 있다.",
          "이 계약은 채권단이 동의해야만 효력이 생긴다."], [[link([1, 3])]]),
        ("repeat", "가상솔빛리츠가 오피스 빌딩을 매입했다",
         ["가상솔빛리츠가 오피스 빌딩을 매입했다.", "가상솔빛리츠가 오피스 빌딩을 매입했다.",
          "일대에 버스 노선이 신설된다."], [[link([1])], [link([2])]]),
        ("mixed", "가상여름유통이 자사주를 소각했다 그리고 가상겨울운수가 배당안을 가결했다",
         ["가상겨울운수는 해당 회의에서 배당안을 부결했다.", "가상여름유통은 자사주를 소각했다."],
         [[link([2]), link(counter=[1])]]),
        ("attribution", "가상온새연구소가 내년 구리 수요 증가를 전망했다",
         ["가상온새연구소는 내년 구리 수요가 늘어날 것으로 전망했다.", "거래소가 휴장일을 안내했다."], [[link([1])]]),
        ("condition", "가상잔물결은행은 신규 법인 고객에게만 송금료를 면제한다",
         ["가상잔물결은행은 신규 법인 고객에게만 송금료를 면제한다고 밝혔다."], [[link([1])]]),
        ("needed_pair", "가상흰돌건설의 철도 공사 수주는 발주처의 보증서 접수가 전제다",
         ["가상흰돌건설이 철도 공사 수주 소식을 전했다.", "이 수주는 발주처가 보증서를 접수해야 효력이 생긴다."],
         [[link([1, 2])]]),
        ("other_event", "가상단비소재가 이번 달 연구동을 매각했다",
         ["가상단비소재는 이번 달에 창고를 매각하지 않았다.", "연구동의 우편번호가 변경됐다."], [[link()]]),
        ("denial", "가상파란금속이 이번 주 상장을 철회했다",
         ["가상파란금속은 이번 주 상장을 철회했다는 보도를 공식 부인했다."], [[link(counter=[1])]]),
        ("negative_title", "가상한울철도가 새 노선의 운임을 인상하지 않았다",
         ["가상한울철도는 새 노선의 운임을 종전 수준으로 동결했다."], [[link([1])]]),
        ("other_speaker", "가상잎새유리는 자사 영업이익이 늘 것으로 전망했다",
         ["가상봄샘증권 연구원은 가상잎새유리의 영업이익이 늘 것으로 전망했다."], [[link()]]),
    )
    for number, (kind, title, source, alternatives) in enumerate(examples, 1):
        cid = f"FC-{number:02d}"
        body = "\n".join(source)
        assert len(sentences(body)) == len(source)
        assert all(len(a) == len(parts_of(title)) for a in alternatives)
        assert all(1 <= i <= len(source) for a in alternatives for row in a for ids in row.values() for i in ids)
        article = dict(case_id=cid, title=title, body=body, version=digest([cid, title, body]),
                       local_inference=True, quotation=True)
        yield article, {"cohort": "confirmation", "kind": kind, "alternatives": alternatives}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--follow-up", action="store_true", help="Add the 16 frozen confirmation inputs.")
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
    if args.follow_up:
        cases.extend(confirmation_cases())
    cases.sort(key=lambda row: digest(row[0]["case_id"]))
    assert len({a["case_id"] for a, _ in cases}) == len(cases) == (248 if args.follow_up else 232)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (args.out / "articles.jsonl").open("x") as dest:
        for a, _ in cases:
            dest.write(canonical(a) + "\n")
    write_json(args.out / "reference.json", {
        a["case_id"]: dict(r, article_hash=digest(a)) for a, r in cases
    })


if __name__ == "__main__":
    main()
