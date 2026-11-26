import importlib.util
from pathlib import Path

import pytest

from clue.records import digest, write


@pytest.fixture
def runner():
    path = Path(__file__).parents[1] / 'tools/run_development_checks.py'
    spec = importlib.util.spec_from_file_location('development_checks', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def manifest(tmp_path, article, candidate):
    candidate['origin'] = 'synthetic_control'
    write(tmp_path / 'article.json', article)
    write(tmp_path / 'candidate.json', candidate)
    value = dict(split='development', rights_basis='self-authored synthetic test',
                 development_groups=[article['source_group_id']], samples=[dict(
                     sample_id='D01', kind='injected', article='article.json',
                     candidate='candidate.json', article_hash=digest(article),
                     candidate_hash=digest(candidate), target_issue=20,
                     target_check='title_claim')])
    write(tmp_path / 'manifest.json', value)
    return tmp_path / 'manifest.json', value


def test_rejects_hash_mismatch(runner, manifest):
    path, value = manifest
    value['samples'][0]['candidate_hash'] = '0' * 64
    write(path, value)
    with pytest.raises(ValueError, match='hash'):
        runner.load_manifest(path)


def test_rejects_reserved_or_non_development_input(runner, manifest):
    path, value = manifest
    from clue.records import read
    article = read(path.parent / 'article.json')
    article['exposure'] = dict(purpose='evaluation', reserved=True)
    write(path.parent / 'article.json', article)
    value['samples'][0]['article_hash'] = digest(article)
    write(path, value)
    with pytest.raises(ValueError, match='development'):
        runner.load_manifest(path)


def test_refuses_existing_output(runner, manifest, tmp_path):
    path, _ = manifest
    with pytest.raises(FileExistsError):
        runner.run(path, {}, tmp_path, secret='x' * 32)


def test_preserves_source_candidate(runner, manifest):
    path, _ = manifest
    source = path.parent / 'candidate.json'
    before = source.read_bytes()
    rows = runner.load_manifest(path)
    rows[0]['candidate']['reason'] = 'changed only in memory'
    assert source.read_bytes() == before


def test_rejects_fake_natural_origin(runner, manifest):
    path, value = manifest
    value['samples'][0]['kind'] = 'natural'
    write(path, value)
    with pytest.raises(ValueError, match='natural'):
        runner.load_manifest(path)


def test_failed_child_is_retained(runner, manifest, tmp_path, monkeypatch):
    path, _ = manifest
    monkeypatch.setattr(runner, 'run_bounded', lambda *a: dict(
        returncode=137, timed_out=True, wall_seconds=600))
    results = runner.run(path, {}, tmp_path / 'runs', secret='x' * 32)
    assert results[0]['status'] == 'failed'
    assert results[0]['process']['timed_out']
    assert results[0]['errors'] == ['worker_timeout']


def test_invalid_key_does_not_create_output(runner, manifest, tmp_path):
    path, _ = manifest
    with pytest.raises(ValueError, match='key'):
        runner.run(path, {}, tmp_path / 'runs', secret='')
    assert not (tmp_path / 'runs').exists()
