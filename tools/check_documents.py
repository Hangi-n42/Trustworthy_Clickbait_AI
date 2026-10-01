"""Read-only content, traceability and historical review check; no service tests."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from docx import Document
from docx.oxml.ns import qn


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def norm(text):
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).replace('**', '').replace('\u200b', '')


def check_content(doc):
    document = Document(doc)
    alltext = norm(''.join(x.text or '' for x in document.element.body.iter(qn('w:t'))))
    for line in doc.with_suffix('.md').read_text().splitlines():
        if not line.strip() or line.startswith(('<!--', '![', '```')) or re.match(r'^\|[\s:|\-]+\|$', line):
            continue
        parts = line.strip('|').split('|') if line.startswith('|') else [re.sub(r'^(#+ |\- )', '', line)]
        for part in parts:
            text = norm(part.replace('<br>', ''))
            # The existing service-plan renderer removes commas from H1 headings.
            if line.startswith('## ') and doc.name == 'INVESTMENT_NEWS_SERVICE_PLAN.docx':
                text = text.replace(',', '')
            require(not text or text in alltext, f'Markdown text missing in {doc.name}: {text[:100]}')


def check(root, require_local):
    package = root / 'docs/preliminary_v0.1'
    evidence = root / 'docs/evidence'
    registry = json.loads((package / '02_registry.json').read_text())
    groups = {key: {item['id']: item for item in registry[key]}
              for key in ('impacts', 'risks', 'controls', 'tests')}
    for key, group in groups.items():
        require(len(group) == len(registry[key]), f'Duplicate IDs: {key}')
    roles = {row[0] for row in registry['roles']}
    for key in ('risks', 'controls', 'tests'):
        require(all(x['owner'] in roles for x in groups[key].values()), f'Unknown owner: {key}')
    for left, field, right, reverse in [('impacts', 'risks', 'risks', 'impacts'),
                                      ('controls', 'tests', 'tests', 'controls')]:
        for item in groups[left].values():
            for target in item[field]:
                require(target in groups[right], f'Unknown reference: {item["id"]} → {target}')
                require(item['id'] in groups[right][target][reverse], f'One-way reference: {item["id"]} → {target}')
        for item in groups[right].values():
            for target in item[reverse]:
                require(target in groups[left] and item['id'] in groups[left][target][field],
                        f'One-way reference: {item["id"]} → {target}')
    edges = 0
    for risk in groups['risks'].values():
        require(set(risk['controls']) <= groups['controls'].keys(), f'Unknown control: {risk["id"]}')
        for test_id in risk['tests']:
            require(test_id in groups['tests'], f'Unknown test: {test_id}')
            require(set(risk['controls']) & set(groups['tests'][test_id]['controls']),
                    f'No shared control: {risk["id"]} → {test_id}')
            edges += 1
    require(set(groups['tests']) == {t for r in groups['risks'].values() for t in r['tests']}, 'Unlinked test')
    require(all(t['status'] == '미실행' and t['result'] is None for t in groups['tests'].values()),
            'This version records planned tests only; review evidence and update QA when tests are executed.')

    sources = registry['sources'] + json.loads((evidence / 'local_source_manifest.json').read_text())['files']
    missing, checked = set(), set()
    for source in sources:
        path = root / source['path']
        if not path.is_file():
            missing.add(source['path'])
        else:
            require(digest(path) == source['sha256'], f'Source hash mismatch: {source["path"]}')
            checked.add(source['path'])
    require(not require_local or not missing, 'Local sources missing: ' + ', '.join(sorted(missing)))

    visual = json.loads((evidence / 'basekit_visual_review_2026-10-01.json').read_text())
    docs = sorted(package.glob('BK*.docx'))
    require({d.name for d in docs} == {x['document'] for x in visual['documents']}, 'Review inventory mismatch')
    for doc in docs:
        check_content(doc)
        reviewed = next(x for x in visual['documents'] if x['document'] == doc.name)
        require(digest(doc) == reviewed['sha256'], f'New visual review needed: {doc.name}')
        require(reviewed['result'] == 'pass' and reviewed['pages'] == list(range(1, len(reviewed['pages']) + 1)),
                f'Incomplete historical review: {doc.name}')
    require(digest(package / '11_PIPELINE.png') == visual['pipeline_sha256'], 'Pipeline review is stale')
    plan_qa = json.loads((evidence / 'service_plan_document_qa_2026-10-01.json').read_text())
    for name, expected in plan_qa['sha256'].items():
        require(digest(root / 'docs' / name) == expected, f'Planning review is stale: {name}')
    check_content(root / 'docs/INVESTMENT_NEWS_SERVICE_PLAN.docx')
    return dict(tracked_documents='pass', counts={k: len(v) for k, v in groups.items()},
                direct_risk_test_edges=edges, word_documents=len(docs) + 1,
                source_files_checked=len(checked), local_sources='complete' if not missing else 'incomplete',
                missing_local_sources=sorted(missing),
                visual_review='historical approved bytes unchanged; no new visual review',
                service_tests='all unexecuted; this is document QA only')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--require-local-sources', action='store_true')
    args = parser.parse_args()
    try:
        report = check(args.root.resolve(), args.require_local_sources)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f'Document check failed: {exc}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
