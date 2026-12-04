"""Run one frozen selector profile on label-free articles through the normal ④ and ⑤."""

import argparse
import hashlib
from importlib.metadata import version
from pathlib import Path
import platform
import time

from clue.citation import V7_1_R9
from clue.core import canonical, digest, rows, validate_article, write_json
from clue.models import LocalModels, extraction_prompts


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "out", "ax-dir", "nli-dir", "citation-dir", "article-dir", "code"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--profile", required=True,
                        choices=("baseline", "support_only", "roles", "minimal", "compact", "compact_reason",
                                 "source_check", "source_example", "reason_first", "schema_roles"))
    args = parser.parse_args()
    articles = [validate_article(a) for a in rows(args.input)]
    if not articles or len({a["case_id"] for a in articles}) != len(articles):
        raise ValueError("empty_or_duplicate_input")
    if not all(a["local_inference"] and a["body"].strip() for a in articles):
        raise ValueError("local_rights_or_body_missing")
    dest = Path(args.out)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    model = LocalModels(args.ax_dir, args.nli_dir, "cuda", args.citation_dir,
                        args.article_dir, evidence_profile=args.profile, citation_version=V7_1_R9)
    hashes = [digest(prompt) for prompt in extraction_prompts(args.profile)]
    receipt = {
        "profile": args.profile, "code": args.code, "model": model.fingerprint,
        "prompt_hashes": hashes, "snapshots": model.files,
        "input_sha256": hashlib.sha256(Path(args.input).read_bytes()).hexdigest(),
        "expected": len(articles), "gpu": torch.cuda.get_device_name(),
        "python": platform.python_version(),
        "packages": {n: version(n) for n in ("torch", "transformers", "kiwipiepy")},
        "completed": False,
    }
    if model.format_decoder is not None:
        receipt["format_decoder"] = model.format_decoder.fingerprint
    write_json(dest / "receipt.json", receipt)
    start = time.monotonic()
    with (dest / "raw.jsonl").open("x", encoding="utf-8") as stream:
        for article in articles:
            result = model.process(article)
            stream.write(canonical(result) + "\n")
            stream.flush()
    receipt.update(completed=True, seconds=time.monotonic() - start,
                   raw_sha256=hashlib.sha256((dest / "raw.jsonl").read_bytes()).hexdigest())
    write_json(dest / "receipt.json", receipt)


if __name__ == "__main__":
    main()
