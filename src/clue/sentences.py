"""Resolve one-based sentence numbers against a validated development article."""

import re
from itertools import chain

from .contracts import validate_input

# Development splitter v1: paragraph/line ends and terminal punctuation with
# optional closing quotes. A decimal point followed by a digit is not a break.
BOUNDARY = re.compile(r"""[.!?…。！？]+["'’”»）)\]〉》」』]*(?=\s|$)|[\r\n]+""")


def resolve_sentence(article, sentence_id):
    checked = validate_input(article)
    if not checked["ok"]:
        raise ValueError(", ".join(checked["errors"]))
    if article["rights"].get("quotation") is not True:
        raise ValueError("quotation_not_permitted")
    if type(sentence_id) is not int or sentence_id < 1:
        raise ValueError("unknown_sentence_id")

    body = article["body"]
    number = 0
    for segment in article["segments"]:
        start, end = segment["start"], segment["end"]
        boundaries = (match.end() for match in BOUNDARY.finditer(body, start, end))
        # The last sentence may have no terminal punctuation.
        for stop in chain(boundaries, (end,)):
            raw = body[start:stop]
            quote = raw.strip()
            if quote:
                number += 1
                if number == sentence_id:
                    left = start + len(raw) - len(raw.lstrip())
                    return {
                        "case_id": article["case_id"],
                        "body_version": article["body_version"],
                        "sentence_id": number,
                        "segment_id": segment["id"],
                        "start": left,
                        "end": left + len(quote),
                        "quote": quote,
                    }
            start = stop
    raise ValueError("unknown_sentence_id")
