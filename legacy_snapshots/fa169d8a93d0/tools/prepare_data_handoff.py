"""Build local, label-free issue #9 drafts; never infer permissions or human labels.

Python 3.11+. Original articles/labels stay under ignored data/. No model calls.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import sqlite3
from zipfile import ZipFile


SEED = 'clue-issue9-20261107-v1'
TOOL_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
INPUT_FIELDS = {'case_id', 'source_group_id', 'body_version', 'context_version',
                'title', 'body', 'segments', 'display_context', 'rights',
                'exposure', 'source_url', 'data_origin'}


def sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def body_key(value):
    return sha(re.sub(r'\s+', ' ', value).strip())


def extract_aihub(obj):
    source, label = obj['sourceDataInfo'], obj['labeledDataInfo']
    part = source['partNum']
    if part == 'P1':
        title, body = label['newTitle'], source['newsContent']
    elif part == 'P2':
        sentences = sorted(label['processSentenceInfo'], key=lambda x: int(x['sentenceNo']))
        numbers = [int(s['sentenceNo']) for s in sentences]
        if len(numbers) != len(set(numbers)):
            raise ValueError('duplicate_sentence_number')
        title, body = source['newsTitle'], '\n'.join(s['sentenceContent'] for s in sentences)
    else:
        raise ValueError('unknown_part')
    if not all(isinstance(x, str) and x.strip() and x.strip().lower() != 'null'
               for x in (title, body, source['newsContent'])):
        raise ValueError('missing_title_or_body')
    return title, body, source['newsContent']


def segments(body):
    """Code-point offsets, excluding separators; every nonspace character mapped."""
    return [{'id': f'p{i}', 'start': m.start(), 'end': m.end()}
            for i, m in enumerate(re.finditer(r'[^\r\n]+', body), 1) if m.group().strip()]


class Groups:
    """Exact original/effective-body connected components, including cross-Part links."""
    def __init__(self):
        self.parents = {}

    def find(self, item):
        self.parents.setdefault(item, item)
        while item != self.parents[item]:
            self.parents[item] = self.parents[self.parents[item]]
            item = self.parents[item]
        return item

    def union(self, left, right):
        left, right = sorted((self.find(left), self.find(right)))
        self.parents[right] = left


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(canonical(row) + '\n' for row in rows), encoding='utf-8')


def write_recipes(output, technical, review, manifest):
    """Text-free reconstruction indices; no source names, labels, or article text."""
    by_case = {row['case_id']: row for row in manifest}
    hashes = {}
    for folder, payloads in (('technical', technical), ('independent', review)):
        entries = []
        for payload in payloads:
            row = by_case[payload['case_id']]
            archive = Path(row['archive'])
            if archive not in hashes:
                with archive.open('rb') as stream:
                    hashes[archive] = hashlib.file_digest(stream, 'sha256').hexdigest()
            member = row['member'].rsplit(':', 1)[0] if row['dataset'] == 'webis' else row['member']
            entries.append({'dataset': row['dataset'], 'archive_sha256': hashes[archive],
                            'member_name_sha256': sha(member), 'pair_sha256': row['pair_hash'],
                            'input_sha256': row['input_sha256'],
                            'metadata': {k: v for k, v in payload.items()
                                         if k not in ('title', 'body', 'segments')}})
        write_json(output / folder / 'selection.recipe.json', {
            'schema_version': 1, 'role': folder, 'status': 'pending_scope_context_and_permissions',
            'handling': 'Use individually authorized local ZIPs. Keep independent recipes from model '
                        'operators before both first judgments. Reconstruction certifies no permission.',
            'entries': entries})


def neutral_payload(row, title, body):
    """Drafts deliberately fail the model permission/context gates until verified."""
    initial_review = row.get('role') == 'initial_review_proposal'
    payload = {
        'case_id': row['case_id'], 'source_group_id': row['group_id'],
        'body_version': 'sha256:' + sha(body),
        'context_version': 'unconfirmed-original-display-v1',
        'title': title, 'body': body, 'segments': segments(body),
        'display_context': {'status': 'unavailable', 'text': ''},
        'rights': {'inference': None, 'quotation': None},
        'exposure': {'purpose': 'initial_independent_review' if initial_review else 'development',
                     'reserved': initial_review},
        'source_url': None, 'data_origin': 'unconfirmed',
    }
    if set(payload) != INPUT_FIELDS:
        raise ValueError('unexpected_input_field')
    return payload


def build(aihub, webis, output):
    if output.exists():
        raise ValueError('Use a new output directory; existing results are preserved.')
    output.mkdir(parents=True, mode=0o700)
    private = output / 'private'
    private.mkdir(mode=0o700)
    database = sqlite3.connect(private / 'record_index.sqlite3')
    database.row_factory = sqlite3.Row
    database.execute('''CREATE TABLE records (
        dataset TEXT, part TEXT, split TEXT, archive TEXT, member TEXT,
        source_id TEXT, category TEXT, source_label TEXT,
        original_hash TEXT, effective_hash TEXT, pair_hash TEXT,
        title_chars INTEGER, body_chars INTEGER, rank TEXT, group_id TEXT)''')
    groups = Groups()
    errors, archives, counts = [], [], Counter()

    def insert(dataset, part, split, archive, member, source_id, category, label,
               title, body, original):
        original_hash, effective_hash = body_key(original), body_key(body)
        groups.union(original_hash, effective_hash)
        pair = sha(sha(title) + sha(body))
        rank = sha(SEED + dataset + str(source_id) + part + pair)
        database.execute('INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)',
                         (dataset, part, split, str(archive), member, str(source_id),
                          category, str(label), original_hash, effective_hash, pair,
                          len(title), len(body), rank))
        counts[dataset + ':' + split] += 1

    for split in ('Training', 'Validation'):
        parent = aihub / '01-1.정식개방데이터' / split / '02.라벨링데이터'
        paths = sorted(parent.glob('*.zip'))
        if not paths:
            raise ValueError('No AI-Hub label ZIPs for ' + split)
        for path in paths:
            parsed = failed = 0
            with ZipFile(path) as z:
                members = sorted(n for n in z.namelist() if n.endswith('.json'))
                for member in members:
                    try:
                        obj = json.loads(z.read(member))
                        title, body, original = extract_aihub(obj)
                        source, label = obj['sourceDataInfo'], obj['labeledDataInfo']
                        insert('aihub', source['partNum'], split, path, member,
                               source['newsID'], source['newsCategory'],
                               label['clickbaitClass'], title, body, original)
                        parsed += 1
                    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
                        failed += 1
                        errors.append({'archive': str(path), 'member': member,
                                       'error_type': type(exc).__name__})
                archives.append({'path': str(path), 'members': len(members),
                                 'parsed': parsed, 'failed': failed})
            database.commit()
            print(f'Indexed AI-Hub {split}: {len(archives)} archives', flush=True)

    webis_path = webis / 'clickbait17-train-170630.zip'
    with ZipFile(webis_path) as z:
        names = {Path(n).name: n for n in z.namelist() if n.endswith('.jsonl')}
        if set(names) != {'instances.jsonl', 'truth.jsonl'}:
            raise ValueError('Unexpected Webis JSONL inventory')
        with z.open(names['truth.jsonl']) as stream:
            truth = {}
            for raw in stream:
                if not raw.strip():
                    continue
                obj = json.loads(raw)
                if obj['id'] in truth:
                    raise ValueError('duplicate_truth_id')
                truth[obj['id']] = obj['truthClass']
        webis_missing = 0
        with z.open(names['instances.jsonl']) as stream:
            for line_number, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                try:
                    obj = json.loads(raw)
                    title = ' '.join(obj['postText'])
                    body = '\n'.join(obj['targetParagraphs'])
                    if not title.strip() or not body.strip():
                        webis_missing += 1
                        continue
                    insert('webis', 'post', 'designated_train', webis_path,
                           names['instances.jsonl'] + ':' + str(line_number),
                           obj['id'], 'unclassified', truth[obj['id']], title, body, body)
                except (ValueError, KeyError, TypeError, UnicodeError) as exc:
                    errors.append({'archive': str(webis_path), 'line': line_number,
                                   'error_type': type(exc).__name__})
    database.execute('CREATE TABLE components (hash TEXT PRIMARY KEY, group_id TEXT)')
    database.executemany('INSERT INTO components VALUES (?,?)',
                        ((h, 'G-' + groups.find(h)) for h in groups.parents))
    database.execute('UPDATE records SET group_id=(SELECT group_id FROM components WHERE hash=original_hash)')
    database.execute('CREATE INDEX record_selection ON records(dataset,part,source_label,rank)')
    database.execute('CREATE INDEX record_groups ON records(group_id)')
    database.commit()
    selected, used = [], set()

    def choose(where, params, role):
        for row in database.execute('SELECT rowid,* FROM records WHERE ' + where + ' ORDER BY rank', params):
            if row['group_id'] not in used:
                used.add(row['group_id'])
                record = dict(row)
                record['role'] = role
                selected.append(record)
                return
        raise ValueError('No unused candidate for ' + role)

    # Technical pilot: one example of each input reconstruction, never a performance sample.
    for part in ('P1', 'P2'):
        choose("dataset='aihub' AND split='Training' AND part=? AND category='경제' AND body_chars BETWEEN 500 AND 1800",
               (part,), 'technical_development')
    choose("dataset='webis' AND body_chars BETWEEN 500 AND 1800", (), 'technical_development')
    # Initial Korean review proposal: 2 Parts x 2 source-label strata x 2 length bands.
    # Strata stay private and are not project truth. Selection is not semantic annotation.
    for part in ('P1', 'P2'):
        for label in ('0', '1'):
            for low, high in ((500, 1199), (1200, 3500)):
                choose("dataset='aihub' AND split='Training' AND part=? AND source_label=? "
                       "AND category IN ('경제','정치','세계','IT&과학') AND body_chars BETWEEN ? AND ?",
                       (part, label, low, high), 'initial_review_proposal')
    # Withhold all other exact groups from development until a sampling decision is made.
    database.execute('CREATE TABLE allocation (group_id TEXT PRIMARY KEY, role TEXT)')
    database.execute("INSERT INTO allocation SELECT DISTINCT group_id,'unexposed_candidate_pool' FROM records")
    for row in selected:
        database.execute('UPDATE allocation SET role=? WHERE group_id=?', (row['role'], row['group_id']))
    database.commit()
    random.Random(SEED).shuffle(selected)
    technical, review, manifest = [], [], []
    webis_needed = {r['source_id'] for r in selected if r['dataset'] == 'webis'}
    webis_text = {}
    with ZipFile(webis_path) as z, z.open(names['instances.jsonl']) as stream:
        for raw in stream:
            if not raw.strip():
                continue
            obj = json.loads(raw)
            if obj['id'] in webis_needed:
                webis_text[obj['id']] = (' '.join(obj['postText']), '\n'.join(obj['targetParagraphs']))
    for row in selected:
        if row['dataset'] == 'aihub':
            with ZipFile(row['archive']) as z:
                title, body, _ = extract_aihub(json.loads(z.read(row['member'])))
        else:
            title, body = webis_text[row['source_id']]
        target = technical if row['role'] == 'technical_development' else review
        prefix = 'DEV' if target is technical else 'CASE'
        row['case_id'] = f'{prefix}-{len(target)+1:03}'
        payload = neutral_payload(row, title, body)
        target.append(payload)
        manifest.append({**row, 'input_sha256': sha(canonical(payload)),
                         'source_url': None, 'publication_time': None,
                         'original_display_context': 'unavailable',
                         'investment_topic_human_check': 'pending',
                         'preparation': 'automated_extract_no_model_inference',
                         'human_prior_exposure': 'no_recalled_cases_user_report_2026-11-07',
                         'team_scope_and_initial_count_approval': 'pending'})
    write_jsonl(output / 'technical/inputs.pending.jsonl', technical)
    write_jsonl(output / 'independent/articles.pending.jsonl', review)
    write_jsonl(private / 'case_manifest.jsonl', manifest)
    write_recipes(output, technical, review, manifest)
    template = []
    for row in review:
        template.append({'case_id': row['case_id'], 'body_version': row['body_version'],
                         'context_version': row['context_version'], 'guideline_version': '2.0',
                         'reviewer': '', 'started_at': '', 'submitted_at': '',
                         'AI_output_seen': None, 'other_reviewer_seen': None,
                         'source_answer_seen': None, 'prior_exposure_note': '',
                         'axes': {axis: {'status': 'not_started', 'score': None,
                                         'title_expression': '', 'body_quote': '',
                                         'segment_id': '', 'reason': '', 'conditions': [],
                                         'reason_codes': [], 'missing_information': ''}
                                  for axis in ('IG', 'SE', 'HCI')}})
    write_jsonl(output / 'independent/blank_judgments.jsonl', template)
    text = ['# 초기 기사 중립 자료 · 제안본', '',
            '권리·표시 문맥·초기 분량 승인 전 판정 착수/외부 공유 보류.',
            'AI 판정·원천 정답·예상 유형은 포함하지 않음. 전체 본문을 그대로 표시.', '']
    for row in review:
        text.extend([f"## {row['case_id']}", '', f"본문 버전: {row['body_version']}",
                     '표시 문맥: 미확보. 제목만 표시하는 시험 화면은 별도 승인 필요.', '',
                     row['title'], ''])
        for s in row['segments']:
            text.extend([f"[{s['id']}] {row['body'][s['start']:s['end']]}", ''])
    (output / 'independent/articles.pending.md').write_text('\n'.join(text), encoding='utf-8')
    group_counts = dict(database.execute('SELECT role,count(*) FROM allocation GROUP BY role'))
    overlap = len({r['source_group_id'] for r in technical}
                  & {r['source_group_id'] for r in review})
    if overlap or len({r['group_id'] for r in manifest}) != len(manifest):
        raise ValueError('selected_group_overlap')
    summary = {'seed': SEED, 'created_at_utc': datetime.now(timezone.utc).isoformat(),
               'tool_sha256': TOOL_SHA256,
               'status': 'local_draft_not_handed_off', 'counts': dict(counts),
               'aihub_label_archives': len(archives), 'errors': len(errors),
               'webis_records_missing_title_or_body': webis_missing,
               'technical_drafts': len(technical), 'initial_review_proposal': len(review),
               'allocation_group_counts': group_counts, 'selected_group_intersection': overlap,
               'grouping': 'connected components of whitespace-normalized exact original/effective bodies',
               'not_verified': ['near duplicates and article families', 'human topic suitability',
                                'original displayed introduction/truncation', 'case-specific historical exposure',
                                'inference/quotation/team sharing rights', 'team scope/count/schema acceptance'],
               'source_json_scope': 'labeled JSON parsed; original-source ZIP content not parsed here',
               'labels': 'source labels are private selection metadata, not IG/SE/HCI judgments',
               'human_judgments': 'not started; no AI scores or evidence generated',
               'inference_and_upload': 'not performed'}
    write_json(output / 'summary.json', summary)
    write_json(private / 'archive_inventory.json', archives)
    write_json(private / 'errors.json', errors)
    database.close()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aihub', required=True, type=Path)
    parser.add_argument('--webis', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    build(args.aihub.resolve(), args.webis.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
