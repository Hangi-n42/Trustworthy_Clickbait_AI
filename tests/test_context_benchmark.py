import importlib.util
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


def test_condition_crosscheck_is_not_skipped(bench):
    calls = []
    adapter = bench.generation_adapter(lambda *a, **kw: calls.append(a[1]), 'reuse')
    for stage in ['headline', 'field', 'audit', 'condition_crosscheck']:
        adapter(None, stage, None, None, None, {})
    assert calls == ['headline', 'field', 'audit', 'condition_crosscheck']


def test_failed_pairs_are_not_speedups(bench):
    good = dict(status='passed', errors=[], request_hash='a', outcome_hash='b',
                article_hash='c', candidate_hash='d', process=dict(returncode=0, timed_out=False, wall_seconds=10))
    bad = {**good, 'process': dict(returncode=2, timed_out=True, wall_seconds=1)}
    assert bench.compare_pair(good, bad)['speedup_fraction'] is None
    assert bench.compare_pair(good, {**good, 'outcome_hash': 'changed'})['speedup_fraction'] is None
    faster = {**good, 'process': dict(returncode=0, timed_out=False, wall_seconds=8)}
    assert bench.compare_pair(good, faster)['speedup_fraction'] == pytest.approx(.2)
