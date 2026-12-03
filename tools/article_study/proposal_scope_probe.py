"""Check the scope of the proposal trigger in the frozen, reviewed-position replay."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import re

from clue.citation import STANCE, V7_1_R9, support_gaps
from tools.article_study.condition_verdict_replay import prepare


def cue_types(tokens, text):
    types = []
    for hit in re.finditer(STANCE["proposal"], text):
        span = [
            (i, t)
            for i, t in enumerate(tokens)
            if t.start < hit.end() and t.start + t.len > hit.start()
        ]
        if not span:
            raise ValueError("unmapped_trigger")
        i, first = span[0]
        last = span[-1][1]
        counted = (
            [(t.form, t.tag) for _, t in span] == [("건", "NNB"), ("의", "JKG")]
            and i > 0
            and tokens[i - 1].tag == "SN"
            and first.start == hit.start()
            and last.start + last.len == hit.end()
        )
        types.append("count_and_particle" if counted else "other_match")
    return types


def compare_event(title, quote):
    """Look for an explicitly named participant, quantity, object and completed action."""
    headline_words = [t.form for t in title]
    subject_end = next((i for i, t in enumerate(quote) if t.tag in {"JX", "JKS"}), 0)
    named_subjects = {t.form for t in quote[:subject_end] if t.tag == "NNP"}

    def amounts(tokens):
        return {
            (a.form, b.form)
            for a, b in zip(tokens, tokens[1:])
            if a.tag == "SN" and b.tag == "NNB"
        }

    # A two-noun object immediately before the accusative particle and the
    # same title-final action, inflected as an affirmative past assertion.
    nominals = set(zip(headline_words, headline_words[1:]))
    bound_object = False
    completed = False
    for i, token in enumerate(quote):
        if i < 3 or token.form != headline_words[-1] or quote[i - 1].tag != "JKO":
            continue
        ending = [(t.tag, t.form) for t in quote[i + 1 :] if t.tag != "SF"]
        if ending == [("XSV", "하"), ("EP", "었"), ("EF", "다")]:
            completed = True
            bound_object |= (
                all(t.tag.startswith("NN") for t in quote[i - 3 : i - 1])
                and (quote[i - 3].form, quote[i - 2].form) in nominals
            )
    return dict(
        shared_named_subject=bool(
            named_subjects & {t.form for t in title if t.tag == "NNP"}
        ),
        shared_number_and_count_unit=bool(amounts(title) & amounts(quote)),
        title_action_as_completed_predicate=completed,
        title_object_attached_to_that_predicate=bound_object,
    )


def probe(items, kiwi):
    matches = []
    for item in items:
        arm = item["arms"]["neighbors"]
        if not (item["known_omission"] and arm["changed"] and arm["recovered"]):
            continue
        for quote, kind in zip(arm["quotes"], arm["source_kind"], strict=True):
            if kind == "reviewed_position" and "proposal" in support_gaps(
                item["claim"], quote, version=V7_1_R9
            ):
                matches.append((item["claim"], quote, arm["quotes"]))
    if len(matches) != 1:
        raise ValueError("expected_single_reviewed_proposal_source")
    claim, quote, expanded = matches[0]
    tokens = kiwi.tokenize(quote)
    cues = cue_types(tokens, quote)
    return dict(
        analyzed_articles=len(matches),
        matched_spans_in_expanded_bundle=sum(
            len(re.findall(STANCE["proposal"], s)) for s in expanded
        ),
        counted_unit_plus_particle=cues.count("count_and_particle"),
        other_rule_matches_in_reviewed_sentence=cues.count("other_match"),
        event=compare_event(kiwi.tokenize(claim), tokens),
    )


if __name__ == "__main__":
    from kiwipiepy import Kiwi

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", required=True, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            dict(
                kiwipiepy=version("kiwipiepy"),
                **probe(prepare(args.outputs), Kiwi(num_workers=1)),
            ),
            indent=2,
        )
    )
