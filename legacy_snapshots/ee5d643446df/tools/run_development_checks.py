"""Fixed development controls; never a human-reference evaluation."""

import argparse
import os
import sys
import time
from pathlib import Path

from clue.checks import check_evidence
from clue.context import run_context_check
from clue.provenance import verify_provenance
from clue.records import digest, read, write
from clue.runtime import run_bounded


def load_manifest(path):
    path = Path(path).resolve()
    manifest = read(path)
    if manifest.get('split') != 'development' or not manifest.get('rights_basis'):
        raise ValueError('development manifest and rights basis required')
    rows = []
    seen = set()
    for sample in manifest['samples']:
        name = sample['sample_id']
        if not isinstance(name, str) or not name.isascii() or not name.replace('-', '').isalnum() or name in seen:
            raise ValueError('invalid or duplicate sample ID')
        seen.add(name)
        article = read(path.parent / sample['article'])
        candidate = read(path.parent / sample['candidate'])
        if digest(article) != sample['article_hash'] or digest(candidate) != sample['candidate_hash']:
            raise ValueError('input hash mismatch')
        if (article.get('exposure') != {'purpose': 'development', 'reserved': False}
                or article.get('source_group_id') not in manifest['development_groups']):
            raise ValueError('only registered development inputs allowed')
        if article.get('rights', {}).get('inference') is not True:
            raise ValueError('inference rights required')
        if sample['kind'] not in ('natural', 'injected'):
            raise ValueError('invalid sample kind')
        if sample['kind'] == 'injected' and candidate.get('origin') != 'synthetic_control':
            raise ValueError('injected controls must be labelled')
        if sample['kind'] == 'natural' and candidate.get('origin') != 'natural_ax_output':
            raise ValueError('natural origin required')
        rows.append({**sample, 'article': article, 'candidate': candidate})
    if not rows:
        raise ValueError('empty manifest')
    return rows


def run(manifest, config, out, *, secret):
    out = Path(out)
    if out.exists():
        raise FileExistsError(out)
    if not isinstance(secret, str) or len(secret) < 32:
        raise ValueError('host key required')
    rows = load_manifest(manifest)
    for row in rows:
        if row['kind'] == 'natural' and not verify_provenance(row['article'], row['candidate'], secret):
            raise ValueError('unverified natural provenance')
    out.mkdir(parents=True)
    write(out / 'config.json', config)
    results = []
    for row in rows:
        start = time.perf_counter()
        article, candidate = row['article'], row['candidate']
        rules = check_evidence(article, candidate)
        job = out / (row['sample_id'] + '.job.json')
        write(job, {'article': article, 'candidate': candidate, 'config': config})
        previous_key = os.environ.get('CLUE_REVIEW_KEY')
        os.environ['CLUE_REVIEW_KEY'] = secret
        try:
            process = run_bounded([sys.executable, '-X', 'utf8', str(Path(__file__).resolve()),
                                   '--worker', str(job.resolve()), '--out',
                                   str((out / row['sample_id']).resolve())],
                                  out / (row['sample_id'] + '.log'), 600)
        finally:
            if previous_key is None:
                os.environ.pop('CLUE_REVIEW_KEY', None)
            else:
                os.environ['CLUE_REVIEW_KEY'] = previous_key
        receipt_path = out / row['sample_id'] / 'check.json'
        receipt = read(receipt_path) if receipt_path.exists() else {}
        if process['timed_out'] or process['returncode'] != 0 or not receipt:
            receipt = dict(status='failed', errors=[
                'worker_timeout' if process['timed_out'] else 'worker_failed'], run_id=None)
        results.append(dict(sample_id=row['sample_id'], kind=row['kind'],
                            article_hash=digest(article), candidate_hash=digest(candidate),
                            rule_errors=rules['errors'], status=receipt['status'],
                            errors=receipt['errors'], run_id=receipt['run_id'],
                            process=process,
                            wall_seconds=time.perf_counter()-start,
                            receipt=f"{row['sample_id']}/check.json"))
        write(out / 'results.json', results)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if args.worker:
        job = read(args.worker)
        run_context_check(job['article'], job['candidate'], job['config'], args.out,
                          secret=os.environ['CLUE_REVIEW_KEY'])
        return 0
    if not args.manifest or not args.config:
        parser.error('--manifest and --config required')
    results = run(args.manifest, read(args.config), args.out, secret=os.environ['CLUE_REVIEW_KEY'])
    return 2 if any(r['status'] == 'failed' for r in results) else 0


if __name__ == '__main__':
    raise SystemExit(main())
