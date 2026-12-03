from tools.article_study import condition_verdict_replay as replay


def test_only_matching_bundles_contribute_to_accuracy(monkeypatch):
    def verdict(claim, quotes, score, check):
        if len(quotes) == 1:
            return {"prediction": "support"}
        return {"prediction": "not_run", "reason": "citation_pair_too_long"}

    monkeypatch.setattr(replay, "classify", verdict)
    before = dict(quotes=["A"], changed=False, recovered=False, gold="support")
    expanded = dict(quotes=["A", "B"], changed=True, recovered=True, gold=None)
    arms = dict(original=before, neighbors=expanded, ranked=before, mixed=expanded)
    data = replay.evaluate([dict(claim="C", known_omission=True, arms=arms)], None)
    for result in data.values():
        changed = result["neighbors"]
        assert changed["transitions"]["expanded"] == {"support->not_run": 1}
        assert changed["transitions"]["recovered_position"] == {"support->not_run": 1}
        assert changed["references"]["before_matches_reference"] == 1
        assert changed["references"]["expanded_exact_reference"] == 0
        assert changed["references"]["after_exact_reference"] == 0
        assert changed["changed_verdict_reasons"]["citation_pair_too_long"] == 1
        assert result["ranked"]["transitions"]["identical"] == {"support->support": 1}


def test_recovered_score_means_exclude_the_article_that_passed(monkeypatch):
    def verdict(claim, quotes, score, check):
        passes = claim == "pass" and len(quotes) == 2
        return {
            "prediction": "support" if passes else "insufficient",
            "reasons": {
                "support": None if passes else "meaning_unconfirmed",
                "counter": "meaning_unconfirmed",
            },
        }

    def score(premise, claim):
        # Only the two unchanged verdicts belong in the model averages.
        assert claim != "pass"
        neutral = 0.5 if claim == "low" else 0.7
        return {
            m: {"neutral": neutral, "entailment": 0.2, "contradiction": 0.8 - neutral}
            for m in ("ko", "cross", "baseline")
        }

    monkeypatch.setattr(replay, "classify", verdict)
    items = [
        dict(
            claim=claim,
            known_omission=True,
            arms={
                "original": {"quotes": ["A"]},
                "neighbors": dict(
                    quotes=["A", "B"], changed=True, recovered=True, gold=None
                ),
            },
        )
        for claim in ("low", "high", "pass")
    ]
    report = replay.diagnose_recovered(items, score)
    assert report["diagnosed"] == 2
    assert report["recovered_transitions"]["insufficient->support"] == 1
    after = report["stages"]["after"]
    assert after["mean_scores"]["ko"]["neutral"] == 0.6
    assert after["gates"]["support"]["score_gate_pass"] == 0


def test_proposal_ablation_preserves_source_order_and_other_gaps(monkeypatch):
    def gaps(claim, premise):
        return (["proposal"] if "P" in premise else []) + (
            ["other"] if "X" in premise else []
        )

    def verdict(claim, quotes, score, check, *, gap_check=gaps):
        assert list(quotes) == [q for q in ("P", "B", "X") if q in quotes]
        blocked = gap_check(claim, " ".join(quotes))
        return {
            "prediction": "insufficient" if blocked else "support",
            "reasons": {"support": "claim_conditions_unconfirmed" if blocked else None},
        }

    monkeypatch.setattr(replay, "support_gaps", gaps)
    monkeypatch.setattr(replay, "classify", verdict)
    item = dict(
        known_omission=True,
        claim="claim",
        arms=dict(
            original=dict(quotes=["B"]),
            neighbors=dict(
                quotes=["P", "B", "X"],
                changed=True,
                recovered=True,
                source_kind=["reviewed_position", "original", "other_addition"],
            ),
        ),
    )
    counts = replay.proposal_ablation([item], None)["contrasts"]
    assert counts["original"]["proposal_present"] == 0
    assert counts["only_added_reviewed_position"]["without_proposal_support"] == 1
    assert counts["only_added_other_addition"]["proposal_present"] == 0
    assert counts["all"]["without_proposal_insufficient"] == 1


def test_missing_references_bound_the_paired_gain_without_inheriting_a_label():
    bounds = replay.correct_count_bounds
    assert bounds("support", "support", None, None, same_bundle=True) == (0, 0)
    assert bounds("support", "support", None, None, same_bundle=False) == (-1, 1)
    assert bounds(
        "insufficient", "support", "insufficient", None, same_bundle=False
    ) == (-1, 0)
    assert bounds("insufficient", "support", "support", None, same_bundle=False) == (
        0,
        1,
    )


def test_attribution_probe_keeps_speaker_and_words_bound_to_one_utterance():
    claim = '홍길동 "사업을 시작했다"'
    sentences = [
        '홍길동은 "사업을 검토했다"고 말했다.',
        '김철수는 "사업을 시작했다"고 말했다.',
    ]
    features = replay.attribution_features(claim, sentences)
    assert features["same_utterance"] and features["any_speaker_without_word_match"]
    assert not features["joined_speaker_without_word_match"]
    assert not features["sentence_confirms_speaker_and_utterance"]
    assert replay.attribution_features(claim, sentences[:1])[
        "joined_speaker_without_word_match"
    ]
