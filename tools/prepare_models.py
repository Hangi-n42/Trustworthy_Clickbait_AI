"""Download immutable public snapshots. Article data never enters these requests."""

import argparse
from pathlib import Path
from huggingface_hub import snapshot_download
from clue.core import AX_REV, NLI_REV, read_json
from clue import models


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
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
    print("Verified two local model snapshots.")


if __name__ == "__main__":
    main()
