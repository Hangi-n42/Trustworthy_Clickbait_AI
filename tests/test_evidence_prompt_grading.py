from tools.article_study.grade_evidence_prompts import score


ARTICLE = {"title": "계약을 체결했다", "body": "계약을 체결하지 않았다. 설명회가 열렸다. 안내문을 배포했다."}


def test_initial_wrong_role_remains_visible_after_verified_counter():
    ref = {"kind": "counter", "alternatives": [[{"support": [], "counter": [1]}]]}
    result = {
        "generation": {"raw": '{"reason":"context","links":[{"part":1,"support":[1,2,3],"counter":[]}]}'},
        "preview": {"coverage": [{"support": [], "counter": [1]}]},
    }
    measured = score(result, ARTICLE, ref)
    assert measured["counter_as_support"] and measured["over_article"] and measured["over_part"]
    assert not measured["correct_counter"] and measured["verified_correct"]
    assert not measured["verified_incorrect_counter"]


def test_malformed_or_missing_first_links_do_not_score_as_correct_abstention():
    ref = {"kind": "hold", "alternatives": [[{"support": [], "counter": []}]]}
    for text in ("broken", '{"reason":"context","links":[]}'):
        measured = score({"generation": {"raw": text}}, ARTICLE, ref)
        assert measured["format_failure"] or measured["missing_part"]
        assert not measured["empty"] and not measured["exact"]
