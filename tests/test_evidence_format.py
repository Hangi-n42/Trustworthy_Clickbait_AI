import pytest

from clue.core import REASONS, canonical
from clue.evidence_format import EvidenceFormatDecoder, XGRAMMAR_VERSION, evidence_grammar
from clue.models import linked_candidate


@pytest.mark.parametrize("parts,sentences,grouped", [(0, 5, True), (True, 5, True), (1, 0, True), (1, True, True), (2, 5, False)])
def test_rejects_impossible_request_shape(parts, sentences, grouped):
    with pytest.raises(ValueError, match="invalid_format"):
        evidence_grammar(parts, sentences, grouped=grouped)


@pytest.fixture(scope="module")
def grammar_engine():
    # Optional in test-only installations. These tests compile an ASCII tokenizer, never a model.
    xgr = pytest.importorskip("xgrammar")
    from importlib.metadata import version

    assert version("xgrammar") == XGRAMMAR_VERSION
    info = xgr.TokenizerInfo([chr(n) for n in range(128)] + ["<eos>"], stop_token_ids=[128])
    return xgr, xgr.GrammarCompiler(info)


def accepts(engine, grammar, text):
    xgr, compiler = engine
    matcher = xgr.GrammarMatcher(compiler.compile_grammar(grammar), terminate_without_stop_token=True)
    return matcher.accept_string(text) and matcher.is_terminated()


def test_exactly_one_answer_with_each_declared_part(grammar_engine):
    grammar = evidence_grammar(2, 12, grouped=True)
    first = {"counter": [], "part": 1, "support": [1, 11, 12]}
    second = {"counter": [2], "part": 2, "support": []}
    for reason in REASONS:
        valid = {"reason": reason, "links": [first, second]}
        assert accepts(grammar_engine, grammar, canonical(valid))
    for rows in ([first], [first, first], [second, first], [first, second, second],
                 [dict(first, support=[13]), second], [dict(first, support=[0]), second]):
        assert not accepts(grammar_engine, grammar, canonical(dict(reason="scope", links=rows)))
    valid = canonical(dict(reason="scope", links=[first, second]))
    for invalid in (valid[:-1], valid + valid, valid.replace('"scope"', '"support"'),
                    canonical({"links": [first, second]})):
        assert not accepts(grammar_engine, grammar, invalid)


def test_missing_claim_contract_can_abstain(grammar_engine):
    grammar = evidence_grammar(1, 12, grouped=False)
    assert accepts(grammar_engine, grammar, canonical(dict(reason="condition", support=[], counter=[])))
    assert accepts(grammar_engine, grammar, canonical(dict(reason="scope", support=[12], counter=[1])))
    assert not accepts(grammar_engine, grammar, canonical(dict(reason="scope", links=[])))


def test_grammar_does_not_silently_drop_surplus_or_conflicting_nominations(grammar_engine):
    article = {"title": "제목", "body": "\n".join(f"문장 {n}." for n in range(12))}
    parts = [{"claim": article["title"]}]
    grammar = evidence_grammar(1, 12, grouped=True)
    for ids, counter, expected_error in (([1, 2, 3], [], None), ([1, 1], [], "claim_links_sentence_ids"),
                                         ([1], [1], "claim_links_role_conflict")):
        value = {"reason": "context", "links": [{"part": 1, "support": ids, "counter": counter}]}
        assert accepts(grammar_engine, grammar, canonical(value))
        if expected_error:
            with pytest.raises(ValueError, match=expected_error):
                linked_candidate(article, parts, value, nomination_limit=32)
        else:
            assert linked_candidate(article, parts, value, nomination_limit=32)["support"] == [1, 2, 3]


def test_matcher_state_is_per_generation(grammar_engine):
    xgr, compiler = grammar_engine
    from xgrammar.contrib.hf import LogitsProcessor

    decoder = EvidenceFormatDecoder.__new__(EvidenceFormatDecoder)
    decoder.compiler, decoder.processor = compiler, LogitsProcessor
    first = decoder.generation_kwargs(1, 3, grouped=True)["logits_processor"][0]
    second = decoder.generation_kwargs(1, 3, grouped=True)["logits_processor"][0]
    assert first is not second
    assert isinstance(first.compiled_grammars[0], xgr.CompiledGrammar)

def test_compilerless_host_uses_the_same_token_mask(grammar_engine, monkeypatch):
    import torch
    from clue.models import _CpuGrammarMask, _cuda_mask_needs_host
    from xgrammar.contrib.hf import LogitsProcessor

    monkeypatch.delenv("CC", raising=False)
    monkeypatch.setattr("clue.models.shutil.which", lambda name: None)
    assert _cuda_mask_needs_host()
    monkeypatch.setenv("CC", "/custom/cc")
    monkeypatch.setattr("clue.models.shutil.which", lambda name: name if name == "/custom/cc" else None)
    assert not _cuda_mask_needs_host()

    _, compiler = grammar_engine
    grammar = compiler.compile_grammar('root ::= "yes"')
    native = LogitsProcessor(grammar)
    portable = _CpuGrammarMask(LogitsProcessor(grammar))
    ids = [128]
    for token in [ord("y"), ord("e"), ord("s"), 128]:
        prefix = torch.tensor([ids])
        scores = torch.arange(129, dtype=torch.float32).unsqueeze(0)
        expected = native(prefix, scores.clone())
        actual = portable(prefix, scores.half())
        assert actual.dtype == torch.float16
        assert torch.equal(actual.float(), expected)
        assert actual.argmax(dim=-1).item() == token
        ids.append(token)
