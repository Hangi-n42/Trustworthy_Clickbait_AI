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
    for folder in ('preliminary_v0.1', 'evidence'):
        shutil.copytree(root / 'docs' / folder, copy / 'docs' / folder,
                        ignore=shutil.ignore_patterns('_work', 'data_profile*',
                                                     'finance_scope_audit*', 'source_manifest*'))
    for name in ('INVESTMENT_NEWS_SERVICE_PLAN.md', 'INVESTMENT_NEWS_SERVICE_PLAN.docx',
                 'CLICKBAIT_DEFINITION_AND_CRITERIA.md'):
        shutil.copy2(root / 'docs' / name, copy / 'docs' / name)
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

    plan = copy / 'docs/INVESTMENT_NEWS_SERVICE_PLAN.md'
    plan.write_text(plan.read_text() + '\n검토되지 않은 정책 변경\n')
    try:
        check(copy, False)
    except ValueError as exc:
        assert 'Source hash mismatch' in str(exc)
    else:
        raise AssertionError('Unreviewed plan change accepted')
print('PASS: shareable copy, missing sources, broken reference, stale plan')
