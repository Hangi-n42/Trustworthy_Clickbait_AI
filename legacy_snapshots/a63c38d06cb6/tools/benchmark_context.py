"""Sequential same-checker reuse/reload experiment, not independent evaluation."""

import argparse
import os
import statistics
import sys
from pathlib import Path
from unittest.mock import patch

import clue.context as context
from clue.provenance import verify_provenance
from clue.records import digest, read, write
from clue.runtime import run_bounded

# Sibling command import works both for CLI execution and importlib-based tests.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_development_checks import load_manifest  # noqa: E402


def generation_adapter(generate, mode):
    if mode not in ('reuse', 'reload'):
        raise ValueError('invalid mode')

    def wrapped(article, messages, config, manifest, request_path, session=None, **kwargs):
        return generate(article, messages, config, manifest, request_path,
                        session if mode == 'reuse' else None, **kwargs)
    return wrapped


def compare_pair(reload, reuse):
    comparable = all(
        row.get('status') == 'passed' and row['process']['returncode'] == 0
        and not row['process']['timed_out'] for row in (reload, reuse)
    ) and all(reload.get(k) is not None and reload.get(k) == reuse.get(k)
              for k in ('request_hash', 'outcome_hash', 'article_hash', 'candidate_hash'))
    before = reload['process']['wall_seconds']
    after = reuse['process']['wall_seconds']
    return dict(comparable=comparable,
                speedup_fraction=(before-after)/before if comparable and before > 0 else None,
                difference_seconds=before-after if comparable else None)


def worker(job, out):
    original = context.generate_response
    calls = []
    generate = generation_adapter(original, job['mode'])

    def measured(article, messages, config, runtime, request_path, session=None, **kwargs):
        call = dict(request_hash=digest({'messages': messages, 'schema': kwargs['response_schema']}))
        calls.append(call)
        try:
            raw = generate(article, messages, config, runtime, request_path, session, **kwargs)
            call['raw_hash'] = digest(raw)
            return raw
        finally:
            call['runtime'] = dict(runtime)

    with patch.object(context, 'generate_response', measured):
        receipt = context.run_context_check(job['article'], job['candidate'], job['config'], out,
                                            secret=os.environ['CLUE_REVIEW_KEY'])
    # Only behavior fields: IDs, timestamps and signatures cannot be compared across runs.
    outcome = {k: receipt.get(k) for k in ('status', 'errors', 'judgments', 'checks_complete',
                'condition_roles', 'title_findings', 'audit_source_quotes')}
    write(out / 'metrics.json', dict(mode=job['mode'], status=receipt['status'], errors=receipt['errors'],
          calls=calls, request_count=len(calls), request_hash=digest([x['request_hash'] for x in calls]),
          outcome_hash=digest(outcome), article_hash=digest(job['article']),
          candidate_hash=digest(job['candidate'])))


def run(manifest, config, repeats, out):
    if not 1 <= repeats <= 10:
        raise ValueError('repeats must be 1..10')
    secret = os.environ.get('CLUE_REVIEW_KEY', '')
    if len(secret) < 32:
        raise ValueError('host key required')
    rows = load_manifest(manifest)
    for row in rows:
        if row['kind'] == 'natural' and not verify_provenance(row['article'], row['candidate'], secret):
            raise ValueError('unverified natural provenance')
    out.mkdir(parents=True, exist_ok=False)
    results = []
    for repeat in range(repeats + 1):
        for row in rows:
            modes = ('reuse', 'reload') if repeat % 2 == 0 else ('reload', 'reuse')
            for mode in modes:
                name = f"{row['sample_id']}-{repeat}-{mode}"
                job = out / (name + '.job.json')
                write(job, dict(article=row['article'], candidate=row['candidate'],
                                config=config, mode=mode))
                process = run_bounded([sys.executable, '-X', 'utf8', str(Path(__file__).resolve()),
                    '--worker', str(job.resolve()), '--out', str((out / name).resolve())],
                    out / (name + '.log'), 600)
                metric = out / name / 'metrics.json'
                result = read(metric) if metric.exists() else dict(status='failed', errors=['worker_failed'])
                if process['timed_out'] or process['returncode'] != 0:
                    result.update(status='failed', errors=['worker_timeout' if process['timed_out'] else 'worker_failed'])
                result.update(sample_id=row['sample_id'], repeat=repeat, warmup=repeat == 0,
                              mode=mode, process=process)
                results.append(result)
                write(out / 'results.json', results)
                print(name, result['status'], round(process['wall_seconds'], 2), flush=True)
    pairs = []
    for row in rows:
        for repeat in range(1, repeats + 1):
            pair = {r['mode']: r for r in results if r['sample_id'] == row['sample_id'] and r['repeat'] == repeat}
            pairs.append(dict(sample_id=row['sample_id'], repeat=repeat, **compare_pair(pair['reload'], pair['reuse'])))
    summaries = []
    for row in rows:
        for mode in ('reuse', 'reload'):
            values = [r['process']['wall_seconds'] for r in results if r['sample_id'] == row['sample_id']
                      and not r['warmup'] and r['mode'] == mode and r['status'] == 'passed'
                      and r['process']['returncode'] == 0 and not r['process']['timed_out']]
            summaries.append(dict(sample_id=row['sample_id'], mode=mode, successful_runs=len(values),
                median=statistics.median(values) if values else None,
                minimum=min(values) if values else None, maximum=max(values) if values else None))
    write(out / 'summary.json', dict(pairs=pairs, successful_process_times=summaries,
        note='Only comparable completed pairs support reuse effects. Raw failures are retained.'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(read(args.worker), args.out)
    else:
        if not args.manifest or not args.config:
            parser.error('--manifest and --config required')
        run(args.manifest, read(args.config), args.repeats, args.out)


if __name__ == '__main__':
    main()
