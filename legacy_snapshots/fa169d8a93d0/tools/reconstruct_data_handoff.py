"""Recreate a neutral packet from each recipient's own original ZIPs and a text-free recipe."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

from prepare_data_handoff import INPUT_FIELDS, canonical, extract_aihub, segments, sha


def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def reconstruct(recipe_path, aihub, webis, output):
    if output.exists():
        raise ValueError('Use a new output directory.')
    recipe = json.loads(recipe_path.read_text(encoding='utf-8'))
    if recipe.get('schema_version') != 1:
        raise ValueError('unsupported_recipe')
    forbidden = {'title', 'body', 'segments', 'source_label', 'clickbaitClass', 'truthClass'}
    entries = recipe['entries']
    if any(forbidden & e.keys() for e in entries):
        raise ValueError('recipe_contains_article_text_or_answer')
    if recipe.get('role') not in ('technical', 'independent'):
        raise ValueError('unknown_recipe_role')
    for entry in entries:
        metadata = entry.get('metadata', {})
        if set(metadata) != INPUT_FIELDS - {'title', 'body', 'segments'}:
            raise ValueError('unrecognized_metadata_fields')
        if metadata.get('rights') != {'inference': None, 'quotation': None}:
            raise ValueError('recipe_must_not_grant_permission')
        if metadata.get('display_context') != {'status': 'unavailable', 'text': ''}:
            raise ValueError('recipe_must_not_claim_original_context')
        expected = ({'purpose': 'development', 'reserved': False} if recipe['role'] == 'technical'
                    else {'purpose': 'initial_independent_review', 'reserved': True})
        if metadata.get('exposure') != expected:
            raise ValueError('recipe_exposure_boundary_changed')
    wanted = {e['archive_sha256'] for e in entries}
    archive_paths = {}
    label_root = aihub / '01-1.정식개방데이터'
    candidates = sorted(label_root.glob('*/02.라벨링데이터/*.zip'))
    designated = webis / 'clickbait17-train-170630.zip'
    if designated.exists():
        candidates.append(designated)
    for path in candidates:
        digest = file_sha(path)
        if digest in wanted:
            archive_paths[digest] = path
    if wanted - archive_paths.keys():
        raise ValueError('required_archive_missing_or_different_version')
    rows = []
    for entry in entries:
        with ZipFile(archive_paths[entry['archive_sha256']]) as z:
            members = [n for n in z.namelist() if sha(n) == entry['member_name_sha256']]
            if len(members) != 1:
                raise ValueError('source_member_missing_or_ambiguous')
            if entry['dataset'] == 'aihub':
                title, body, _ = extract_aihub(json.loads(z.read(members[0])))
            elif entry['dataset'] == 'webis':
                matching = []
                with z.open(members[0]) as stream:
                    for raw in stream:
                        if not raw.strip():
                            continue
                        obj = json.loads(raw)
                        title, body = ' '.join(obj['postText']), '\n'.join(obj['targetParagraphs'])
                        if sha(sha(title) + sha(body)) == entry['pair_sha256']:
                            matching.append((title, body))
                if not matching or len(set(matching)) != 1:
                    raise ValueError('webis_pair_missing_or_ambiguous')
                title, body = matching[0]
            else:
                raise ValueError('unknown_dataset')
        if sha(sha(title) + sha(body)) != entry['pair_sha256']:
            raise ValueError('input_text_changed')
        row = {**entry['metadata'], 'title': title, 'body': body, 'segments': segments(body)}
        if set(row) != INPUT_FIELDS or sha(canonical(row)) != entry['input_sha256']:
            raise ValueError('reconstructed_input_mismatch')
        rows.append(row)
    if len({r['case_id'] for r in rows}) != len(rows):
        raise ValueError('duplicate_case_id')
    output.mkdir(parents=True, mode=0o700)
    (output / 'inputs.pending.jsonl').write_text(
        ''.join(canonical(row) + '\n' for row in rows), encoding='utf-8')
    receipt = {'status': 'reconstructed_pending_permissions_and_context',
               'recipe_sha256': file_sha(recipe_path), 'matched_archives': len(archive_paths),
               'cases': len(rows), 'all_input_hashes_match': True,
               'model_inference': 'not performed', 'external_transfer': 'not performed',
               'permission_confirmation': 'not certified by checksum or reconstruction'}
    (output / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', required=True, type=Path)
    parser.add_argument('--aihub', required=True, type=Path)
    parser.add_argument('--webis', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(reconstruct(args.recipe, args.aihub, args.webis, args.output), ensure_ascii=False))
