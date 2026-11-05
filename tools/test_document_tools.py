"""Smoke check: a clean shareable copy passes; broken links/content are rejected."""
import json
from pathlib import Path
import shutil
import tempfile

from check_documents import check


root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    copy = Path(directory)
    (copy / 'docs').mkdir()
    for folder in ('preliminary_v0.1', 'evidence', 'final_round', 'model'):
        shutil.copytree(root / 'docs' / folder, copy / 'docs' / folder,
                        ignore=shutil.ignore_patterns('_work', 'data_profile*',
                                                     'finance_scope_audit*', 'source_manifest*'))
    (copy / 'tools').mkdir()
    (copy / 'data').mkdir()
    for name in ('README.md', 'tools/README.md', 'docs/REPOSITORY_GUIDE.md', 'docs/LOCAL_SOURCES.md', 'data/README.md', 'LICENSE'):
        shutil.copy2(root / name, copy / name)
    shutil.copytree(root / 'docs/archive', copy / 'docs/archive')
    report = check(copy, False)
    assert report['tracked_documents'] == 'pass' and report['local_sources'] == 'incomplete'
    try:
        check(copy, True)
    except ValueError as exc:
        assert 'Local sources missing' in str(exc)
    else:
        raise AssertionError('Strict source check accepted missing originals')

    registry = copy / 'docs/preliminary_v0.1/02_registry.json'
    original = registry.read_bytes()
    value = json.loads(original)
    value['risks'][0]['tests'].append('TEST-NOT-REGISTERED')
    registry.write_text(json.dumps(value))
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Unknown test' in str(exc)
    else:
        raise AssertionError('Broken risk-test reference accepted')
    registry.write_bytes(original)

    value = json.loads(original)
    value['risks'][0]['components'] = ['A-NOT-REGISTERED']
    registry.write_text(json.dumps(value))
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Unknown architecture component' in str(exc)
    else:
        raise AssertionError('Broken risk-architecture reference accepted')
    registry.write_bytes(original)

    plan = copy / 'docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.md'
    plan_original = plan.read_bytes()
    plan.write_text(plan.read_text() + '\n검토되지 않은 정책 변경\n')
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Source hash mismatch' in str(exc)
    else:
        raise AssertionError('Unreviewed plan change accepted')
    plan.write_bytes(plan_original)
    word = copy / 'docs/preliminary_v0.1/basekit/BK01_Impact.docx'
    original_word = word.read_bytes()
    word.write_bytes(original_word + b'corrupt')
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Artifact changed' in str(exc)
    else:
        raise AssertionError('Modified Word was accepted')
    word.write_bytes(original_word)
    guide = copy / 'docs/preliminary_v0.1/BASEKIT_AUTHORING_GUIDE.md'
    guide.write_text(guide.read_text() + '\n[broken](missing-local-document.md)\n')
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Broken link' in str(exc)
    else:
        raise AssertionError('Missing current link was accepted')
print('PASS: shareable copy, missing sources, broken reference, stale plan, modified Word, broken current link')
