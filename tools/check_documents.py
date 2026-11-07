"""Read-only content, traceability and historical review check; no service tests."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit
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
    root = root.resolve()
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

    components = {c['id'] for c in registry['architecture']['components']}
    require(len(components) == len(registry['architecture']['components']), 'Duplicate architecture IDs')
    for impact in groups['impacts'].values():
        require(all(impact.get(k) for k in ('direction', 'direct_path', 'indirect_path', 'use_scene')),
                f'Missing impact path: {impact["id"]}')
    for control in groups['controls'].values():
        require(bool(control.get('components')) and set(control['components']) <= components,
                f'Unknown architecture component: {control["id"]}')
    for risk in groups['risks'].values():
        require(bool(risk.get('components')) and set(risk['components']) <= components,
                f'Unknown architecture component: {risk["id"]}')
        require(risk.get('requirement') and risk.get('architecture_failure'),
                f'Missing requirement or failure response: {risk["id"]}')
        for control_id in risk['controls']:
            require(set(risk['components']) & set(groups['controls'][control_id]['components']),
                    f'Control location missing: {risk["id"]} → {control_id}')
    for suffix in ('md', 'png', 'svg'):
        require((package / f'11_PIPELINE.{suffix}').is_file(), f'Missing current pipeline: {suffix}')

    # Current registry supersedes historical source hashes at explicitly revised paths.
    historical = json.loads((evidence / 'local_source_manifest.json').read_text())['files']
    sources = {s['path']: s for s in historical}
    sources.update({s['path']: s for s in registry['sources']})
    missing, checked = set(), set()
    for source in sources.values():
        path = root / source['path']
        if not path.is_file():
            if source['path'].startswith('docs/preliminary_v0.1/'):
                require(False, f'Missing tracked source: {source["path"]}')
            missing.add(source['path'])
        else:
            require(digest(path) == source['sha256'], f'Source hash mismatch: {source["path"]}')
            checked.add(source['path'])
    require(not require_local or not missing, 'Local sources missing: ' + ', '.join(sorted(missing)))

    inventory = json.loads((evidence / 'document_inventory_2026-10-04.json').read_text())
    docs = sorted((package / 'basekit').glob('BK*.docx'))
    expected = {x['path'] for x in inventory['artifacts'] if x['kind'] == 'basekit'}
    require({d.relative_to(root).as_posix() for d in docs} == expected, 'Basekit inventory mismatch')
    require(not (list(package.glob('BK*.md')) + list((package / 'basekit').glob('BK*.md'))), 'Removed Basekit Markdown was regenerated')
    for name in ('INVESTMENT_NEWS_SERVICE_PLAN.md', 'INVESTMENT_NEWS_SERVICE_PLAN.docx',
                 'CLICKBAIT_DEFINITION_AND_CRITERIA.md', 'BASEKIT_AUTHORING_GUIDE.md'):
        require(not (root / 'docs' / name).exists(), f'Duplicate current document: {name}')
    for artifact in inventory['artifacts']:
        path = root / artifact['path']
        require(path.is_file(), f'Missing artifact: {artifact["path"]}')
        require(digest(path) == artifact['sha256'], f'Artifact changed; review needed: {artifact["path"]}')
        require((root / artifact['evidence']).is_file(), f'Missing review record: {artifact["evidence"]}')
        require(digest(root / artifact['evidence']) == artifact['evidence_sha256'],
                f'Review record changed: {artifact["evidence"]}')
    check_content(package / 'INVESTMENT_NEWS_SERVICE_PLAN.docx')

    # Historical/archive references and participant-only originals are not portable links.
    local_refs = set()
    current_md = list(package.glob('*.md')) + [root / 'README.md', root / 'tools/README.md',
                  root / 'docs/REPOSITORY_GUIDE.md', root / 'docs/LOCAL_SOURCES.md']
    for md in current_md:
        for link in re.findall(r'\]\(([^)]+)\)', md.read_text()):
            if urlsplit(link).scheme or link.startswith('#'):
                continue
            target = Path(unquote(link.split('#')[0]))
            target = target.resolve() if target.is_absolute() else (md.parent / target).resolve()
            if not target.is_relative_to(root):
                local_refs.add(link)
                continue
            relative = target.relative_to(root).as_posix()
            if relative.startswith(('Basekit v1.1/', 'informations/')):
                local_refs.add(relative)
                continue
            require(target.exists(), f'Broken link in {md.relative_to(root)}: {link}')
    return dict(tracked_documents='pass', counts={k: len(v) for k, v in groups.items()},
                direct_risk_test_edges=edges, word_documents=len(docs) + 1,
                source_files_checked=len(checked), local_sources='complete' if not missing else 'incomplete',
                missing_local_sources=sorted(missing), nonportable_reference_links=len(local_refs),
                visual_review='current Word hashes match retained review records; no new visual review',
                architecture_components=len(components),
                pipeline='current design and images present; risk/control locations linked; implementation unverified',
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
