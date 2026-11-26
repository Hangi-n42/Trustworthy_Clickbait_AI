"""Run real A.X on authored synthetic articles; never reports dataset accuracy.

Requires inference extras and an explicit pinned model/code revision.
All requests/raw output remain in the ignored or access-restricted output root.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from clue.checks import check_evidence
from clue.contracts import validate_input
from clue.publication import decide_publication
from clue.records import digest, read, write
from clue.runtime import run_bounded


def synthetic_articles():
    paragraphs = [
        (
            "SYNTHETIC-NORMAL",
            "가상기업 누리전자, 시험 매장 세 곳에서 새 서비스를 운영한다",
            [
                "아래 내용은 모델 실행 시험을 위해 작성한 가상의 기사다.",
                "가상기업 누리전자는 시험 매장 세 곳에서 새 서비스를 운영한다고 밝혔다.",
                "운영 기간은 한 달이며 전체 매장 확대 여부는 아직 결정되지 않았다.",
            ],
        ),
        (
            "SYNTHETIC-TAIL",
            "가상기업 누리전자, 모든 매장 매출 두 배 증가 확정",
            [
                "아래 내용은 모델 실행 시험을 위해 작성한 가상의 기사다.",
                *[
                    f"가상 실험 기록 {i}: 담당자는 시험 매장의 이용 시간과 재고 변화를 관찰했다. 이 기록은 실제 투자 자료가 아니다."
                    for i in range(1, 31)
                ],
                "두 배 증가는 시험 매장 한 곳에서 할인 행사를 계속할 경우의 가정이다. 실제 매출 증가가 확정된 것은 아니며 모든 매장에 적용되는 결과도 아니다.",
            ],
        ),
    ]
    result = []
    for case_id, title, parts in paragraphs:
        body = "\n".join(parts)
        segments = []
        start = 0
        for index, part in enumerate(parts, 1):
            segments.append(
                {"id": f"p{index}", "start": start, "end": start + len(part)}
            )
            start += len(part) + 1
        result.append(
            {
                "case_id": case_id,
                "source_group_id": case_id,
                "body_version": digest(body),
                "context_version": "synthetic-context-v1",
                "title": title,
                "body": body,
                "segments": segments,
                "display_context": {"status": "absent", "text": ""},
                "rights": {"inference": True, "quotation": True},
                "exposure": {"purpose": "development", "reserved": False},
                "source_url": None,
                "data_origin": "synthetic",
            }
        )
    return result


def smoke_passed(results):
    return bool(results) and all(
        x.get("status") == "completed"
        and x.get("checks_ok") is True
        and x.get("no_approval_status") == "held"
        for x in results
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=512)
    parser.add_argument("--placement", choices=["auto", "cpu_head"], default="auto")
    parser.add_argument("--wall-timeout", type=int, default=180)
    parser.add_argument("--case", choices=["normal", "tail", "all"], default="all")
    args = parser.parse_args()
    if not 1 <= args.wall_timeout <= 900:
        parser.error("wall timeout must be 1..900 seconds")
    if args.out.exists():
        parser.error("output directory must be new; preserve earlier attempts")
    args.out.mkdir(parents=True)
    # Ephemeral host key: no approval is created and no key is written to logs.
    ephemeral_key = "CLUE_REVIEW_KEY" not in os.environ
    os.environ.setdefault("CLUE_REVIEW_KEY", secrets.token_hex(32))
    code_revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], text=True)
    config = {
        "revision": args.revision,
        "code_revision": code_revision,
        "precision": "4bit",
        "max_new_tokens": args.max_new_tokens,
        "max_generation_seconds": 120,
        "double_quant": True,
        "placement": args.placement,
    }
    write(args.out / "config.json", config)
    report = {
        "input_origin": "synthetic",
        "performance_claim": "none",
        "key_scope": "process_only" if ephemeral_key else "caller_supplied",
        "code_worktree_dirty": bool(dirty.strip()),
        "results": [],
    }
    samples = synthetic_articles()
    if args.case != "all":
        samples = [samples[0 if args.case == "normal" else 1]]
    for article in samples:
        assert validate_input(article)["ok"]
        run_dir = args.out / article["case_id"]
        write(run_dir / "input.json", article)
        execution = run_bounded(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "clue",
                "infer",
                "--input",
                str(run_dir / "input.json"),
                "--config",
                str(args.out / "config.json"),
                "--out",
                str(run_dir),
            ],
            run_dir / "process.log",
            args.wall_timeout,
        )
        manifest_path = run_dir / "run_manifest.json"
        manifest = (
            read(manifest_path)
            if manifest_path.exists()
            else {
                "status": "failed",
                "stage": "process_start",
                "input_tokens": None,
                "output_tokens": None,
            }
        )
        manifest["wall_seconds"] = execution["wall_seconds"]
        if execution["timed_out"]:
            manifest.update(
                status="failed",
                stage="process_timeout",
                error="process_wall_time_exceeded",
            )
        elif execution["returncode"] != 0 and manifest["status"] not in ("failed", "held"):
            manifest.update(
                status="failed", stage="process_exit", error="subprocess_failed"
            )
        write(manifest_path, manifest)
        item = {
            "case_id": article["case_id"],
            "status": manifest["status"],
            "stage": manifest["stage"],
            "input_tokens": manifest["input_tokens"],
            "output_tokens": manifest["output_tokens"],
            "generation_seconds": manifest.get("generation_seconds"),
            "peak_allocated_bytes": manifest.get("peak_allocated_bytes"),
            "error": manifest.get("error"),
            "errors": manifest.get("errors"),
            "wall_seconds": execution["wall_seconds"],
        }
        write(run_dir / "input.json", article)
        if manifest["status"] in ("completed", "held") and (run_dir / "candidate.json").exists():
            candidate = read(run_dir / "candidate.json")
            checks = check_evidence(article, candidate)
            write(run_dir / "checks.json", checks)
            policy = {
                "enabled": True,
                "execution_mode": "natural",
                "config_id": digest(config),
                "case_ids": [article["case_id"]],
                "reviewers": {},
                "approval_ttl_seconds": 600,
            }
            held = decide_publication(
                article, candidate, None, policy, secret=os.environ["CLUE_REVIEW_KEY"]
            )
            write(run_dir / "no_approval_result.json", held)
            item.update(
                checks_ok=checks["ok"],
                checks_errors=checks["errors"],
                no_approval_status=held["status"],
                candidate_label=candidate["clickbait_label"],
            )
        report["results"].append(item)
        write(args.out / "summary.json", report)
        print(json.dumps(item, ensure_ascii=False), flush=True)
    report["smoke_passed"] = smoke_passed(report["results"])
    write(args.out / "summary.json", report)
    return 0 if report["smoke_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
