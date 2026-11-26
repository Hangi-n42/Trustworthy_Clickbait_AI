import json

import pytest

from clue.response_schemas import audit_schema


def test_audit_grammar_requires_evidence_for_decisive_judgments():
    xgrammar = pytest.importorskip("xgrammar")
    grammar = xgrammar.GrammarCompiler(xgrammar.TokenizerInfo([b"a"])).compile_json_schema(
        json.dumps(audit_schema(("conditions",), ("title", "p1")))
    )

    def accepts(status, locations):
        matcher = xgrammar.GrammarMatcher(grammar)
        raw = json.dumps({"conditions": {
            "status": status, "locations": locations, "reason": "Checked source scope.",
        }})
        return matcher.accept_string(raw) and matcher.is_completed()

    assert accepts("match", ["p1"])
    assert accepts("mismatch", ["p1"])
    assert accepts("unknown", [])
    assert not accepts("match", [])
    assert not accepts("mismatch", [])
    assert not accepts("match", ["draft"])
