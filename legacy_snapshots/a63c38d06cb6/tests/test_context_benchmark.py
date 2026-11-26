import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def bench():
    spec = importlib.util.spec_from_file_location('benchmark', Path(__file__).parents[1] / 'tools/benchmark_context.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_preserves_requests_and_schemas(bench):
    calls = []
    def generate(*args, **kwargs):
        calls.append((args, kwargs))
        return 'response'
    session = {}
    adapter = bench.generation_adapter(generate, 'reload')
    args = ({}, ['messages'], {'config': 1}, {}, 'path', session)
    assert adapter(*args, response_schema={'schema': 2}) == 'response'
    assert calls[0][0][:5] == args[:5]
    assert calls[0][1] == {'response_schema': {'schema': 2}}
    assert calls[0][0][5] is None


def test_reload_does_not_reuse_session(bench):
    sessions = []
    def generate(*args, **kwargs):
        sessions.append(args[5])
    adapter = bench.generation_adapter(generate, 'reload')
    for _ in range(4):
        adapter(None, None, None, None, None, {})
    assert sessions == [None] * 4


def test_condition_crosscheck_is_not_skipped(bench, article, candidate, tmp_path, monkeypatch):
    from clue.records import read
    checker = bench.context
    candidate['conditions'] = ['신청을 검토하고 있다']
    monkeypatch.setenv('CLUE_REVIEW_KEY', 'test-only-benchmark-key-at-least-32-chars')
    sessions = []

    def generate(article, messages, config, runtime, request_path, session, **kwargs):
        sessions.append(session)
        prompt = messages[0]['content']
        if prompt == checker.PROBE_PROMPT:
            return json.dumps(dict(status='conflict', paragraph_id='p1', reason='source'))
        if prompt == checker.FIELD_PROMPT:
            return json.dumps(dict(title_status='supported', added_title_details=[],
                                   condition_roles={'c1': 'constraint'}))
        if prompt == checker.BACKGROUND_PROMPT:
            return json.dumps(dict(added_title_details=[], background_condition_ids=[], uncertain=False))
        if prompt == checker.CITATION_PROMPT:
            return json.dumps(dict(reason='quoted evidence', status='supported'))
        return json.dumps({key: dict(status='match', locations=['title'] if key == 'title_claim' else ['p1'],
                                    reason='source') for key in checker.CHECKS})

    monkeypatch.setattr(checker, 'generate_response', generate)
    records = []
    for mode in ('reuse', 'reload'):
        bench.worker(dict(article=article, candidate=candidate,
                          config={'revision': 'a'*40, 'code_revision': 'b'*40}, mode=mode), tmp_path / mode)
        records.append(read(tmp_path / mode / 'metrics.json'))
    assert [r['status'] for r in records] == ['passed', 'passed']
    assert [r['request_count'] for r in records] == [5, 5]
    assert records[0]['request_hash'] == records[1]['request_hash']
    assert all(s is sessions[0] for s in sessions[:5])
    assert sessions[0] is not None
    assert sessions[5:] == [None] * 5


def test_failed_pairs_are_not_speedups(bench):
    good = dict(status='passed', errors=[], request_hash='a', outcome_hash='b',
                article_hash='c', candidate_hash='d', process=dict(returncode=0, timed_out=False, wall_seconds=10))
    bad = {**good, 'process': dict(returncode=2, timed_out=True, wall_seconds=1)}
    assert bench.compare_pair(good, bad)['speedup_fraction'] is None
    assert bench.compare_pair(good, {**good, 'outcome_hash': 'changed'})['speedup_fraction'] is None
    faster = {**good, 'process': dict(returncode=0, timed_out=False, wall_seconds=8)}
    assert bench.compare_pair(good, faster)['speedup_fraction'] == pytest.approx(.2)
