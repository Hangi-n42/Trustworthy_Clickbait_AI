"""Download immutable public snapshots. Article data never enters these requests."""

import argparse
from pathlib import Path
from huggingface_hub import snapshot_download
from clue.core import AX_REV, NLI_REV, read_json
from clue import models
from clue.article_judge import DEFAULT_MODEL, MODELS


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--with-citation",
        action="store_true",
        help="Also fetch the pinned Korean verifier.",
    )
    p.add_argument(
        "--legacy-sentence-judge",
        action="store_true",
        help="Prepare the historical baseline instead of the submission profile.",
    )
    p.add_argument(
        "--article-model",
        choices=sorted(read_json(MODELS)),
        help="Prepare a study candidate. The submission runtime accepts only its selected weights.",
    )
    a = p.parse_args()
    if a.article_model and a.legacy_sentence_judge:
        p.error("--article-model cannot be used with --legacy-sentence-judge")
    files = read_json(Path(models.__file__).with_name("model_files.json"))
    for run, repo, rev in [
        ("ax", "skt/A.X-4.0-Light", AX_REV),
        ("nli", "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli", NLI_REV),
    ]:
        snapshot_download(
            repo,
            revision=rev,
            local_dir=a.out / run,
            allow_patterns=[*files[run], "LICENSE", "README.md"],
        )
    models.local_fingerprints(a.out / "ax", a.out / "nli")
    if not a.legacy_sentence_judge:
        release = read_json(MODELS)[a.article_model or DEFAULT_MODEL]
        directory = a.out / "article"
        snapshot_download(
            release["repo"],
            revision=release["revision"],
            local_dir=directory,
            allow_patterns=list(release["files"]),
        )
        if any(
            models.hash_file(directory / name) != h
            for name, h in release["files"].items()
        ):
            raise ValueError("article_model_snapshot_mismatch")
    if a.with_citation or not a.legacy_sentence_judge:
        from clue.citation import SNAPSHOTS

        for name, (repo, revision, inventory) in SNAPSHOTS.items():
            expected = read_json(Path(models.__file__).with_name(inventory))
            directory = a.out / "citation" / name
            snapshot_download(
                repo,
                revision=revision,
                local_dir=directory,
                allow_patterns=list(expected),
            )
            if any(
                models.hash_file(directory / key) != h for key, h in expected.items()
            ):
                raise ValueError("citation_snapshot_mismatch")
    print("Verified requested local model snapshots.")


if __name__ == "__main__":
    main()
