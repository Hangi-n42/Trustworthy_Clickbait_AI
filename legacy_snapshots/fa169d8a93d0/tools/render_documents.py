"""Call an explicitly configured DOCX renderer; never infer visual approval."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('documents', nargs='+', type=Path)
parser.add_argument('--renderer', required=True, type=Path,
                    help='Path to a render_docx.py supporting --output_dir and --emit_pdf')
parser.add_argument('--output-dir', required=True, type=Path)
parser.add_argument('--fontconfig', type=Path)
args = parser.parse_args()
if not args.renderer.is_file():
    parser.error('Renderer file does not exist.')
if len({p.stem for p in args.documents}) != len(args.documents):
    parser.error('Document stems must be unique within one render batch.')
for doc in args.documents:
    if not doc.is_file():
        parser.error(f'Document does not exist: {doc}')
args.output_dir.mkdir(parents=True, exist_ok=True)
env = dict(os.environ)
if args.fontconfig:
    if not args.fontconfig.is_file():
        parser.error('Fontconfig file does not exist.')
    env['FONTCONFIG_FILE'] = str(args.fontconfig.resolve())

def render(doc):
    out = args.output_dir / doc.stem
    if out.exists() and any(out.iterdir()):
        raise RuntimeError(f'Use a new output directory; existing render preserved: {out}')
    out.mkdir(exist_ok=True)
    digest = hashlib.sha256(doc.read_bytes()).hexdigest()
    result = subprocess.run(
        [sys.executable, str(args.renderer.resolve()), str(doc.resolve()),
         '--output_dir', str(out.resolve()), '--emit_pdf'],
        env=env, capture_output=True, text=True)
    (out / 'render.log').write_text(result.stdout + '\n' + result.stderr)
    if result.returncode:
        raise RuntimeError(f'Render failed: {doc}; see {out}/render.log')
    assert hashlib.sha256(doc.read_bytes()).hexdigest() == digest, 'Document changed during render'
    pages = len(list(out.glob('page-*.png')))
    assert pages and (out / (doc.stem + '.pdf')).is_file(), 'Missing render outputs'
    return dict(document=doc.name, sha256=digest, pages=pages, render_dir=doc.stem)

with ThreadPoolExecutor(max_workers=3) as pool:
    records = list(pool.map(render, args.documents))
(args.output_dir / 'manifest.json').write_text(json.dumps(records, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'documents': len(records), 'pages': sum(x['pages'] for x in records),
                  'visual_review': 'pending; inspect every page'}, ensure_ascii=False))
