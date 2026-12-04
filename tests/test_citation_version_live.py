"""Exercise CLI live construction, the approved fingerprint, and ledger replay offline."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from clue import article_judge, citation, cli, models
from clue.core import read_json, write_json
from clue.demo import fixture
from clue.operations import Runtime
from clue.policy import calibrated


@pytest.fixture
def pinned_model_stubs(tmp_path, monkeypatch):
    # Replace weight I/O and forward passes. The constructors, both fingerprints,
    # scoring pipeline, evidence binding, and Phase 1 policy are production code.
    from clue import evidence_format

    monkeypatch.setattr(evidence_format, "EvidenceFormatDecoder", lambda *_: SimpleNamespace(fingerprint={"grammar": "fixture"}))
    registry = read_json(article_judge.MODELS)["mid"]["files"]
    article_dir = tmp_path / "article"
    article_dir.mkdir()
    for name in registry:
        (article_dir / name).touch()
    hash_file = models.hash_file
    monkeypatch.setattr(
        models,
        "hash_file",
        lambda p: registry[p.name] if p.parent == article_dir else hash_file(p),
    )
    model_files = Path(models.__file__).with_name("model_files.json")
    monkeypatch.setattr(models, "local_fingerprints", lambda *_: read_json(model_files))

    class Weights:
        dtype = "torch.float16"

        @classmethod
        def from_pretrained(cls, *args, **kwargs):
            return cls()

        def to(self, device):
            return self

        def eval(self):
            return self

    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(
            float16="torch.float16",
            bfloat16="torch.bfloat16",
            cuda=SimpleNamespace(is_bf16_supported=lambda: True),
            get_num_threads=lambda: 1,
            set_num_threads=lambda n: None,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoTokenizer=Weights,
            AutoModelForCausalLM=Weights,
            AutoModelForSequenceClassification=Weights,
        ),
    )
    positive = dict(entailment=0.98, neutral=0.01, contradiction=0.01)
    monkeypatch.setattr(
        citation,
        "load_citation_models",
        lambda *_: lambda *_pair: dict.fromkeys(("ko", "cross", "baseline"), positive),
    )
    article, result = fixture("phase1-fixture", p=0.95)
    monkeypatch.setattr(
        models.LocalModels, "choice", lambda self, a, k: result["scores"][k]
    )
    monkeypatch.setattr(
        article_judge.ArticleJudge, "score", lambda self, a: {"raw": 0.95}
    )
    monkeypatch.setattr(
        models.LocalModels, "extract_repaired", lambda self, a, log: result["candidate"]
    )
    return article


def test_default_live_calibration_and_opt_in_replay(tmp_path, pinned_model_stubs):
    article = pinned_model_stubs
    source = tmp_path / "article.json"
    write_json(source, article)
    crt = read_json(
        Path(__file__).resolve().parents[1]
        / "docs/final_round/evidence/article_phase1_crt.json"
    )

    def live(name, config, extra=()):
        root = tmp_path / name
        ledger = Runtime.create(root, simulated=True)
        try:
            ledger.configure((root / "lead.key").read_text().strip(), config, 1)
            cli.main(
                [
                    "live",
                    "--db",
                    str(ledger.path),
                    "--key",
                    str(root / "tech.key"),
                    "--article",
                    str(source),
                    "--ax-dir",
                    str(tmp_path / "ax"),
                    "--nli-dir",
                    str(tmp_path / "nli"),
                    "--device",
                    "cuda",
                    "--raw-out",
                    str(root / "result.json"),
                    *extra,
                ]
            )
            case = ledger.case(article["case_id"])
            return case, read_json(root / "result.json")
        finally:
            ledger.close()

    new, r13 = live("default", crt)
    assert r13["fingerprint"].startswith(citation.V7_1_R13 + ":docp1-v1:")
    assert "TRG-11" in new["sig"]["flags"] and new["target"] == "review"
    _, explicit = live("explicit-current", crt, ["--citation-version", "r13", "--evidence-profile", "schema_roles"])
    assert explicit["fingerprint"] == r13["fingerprint"]
    _, alternate = live("baseline-r13", crt, ["--evidence-profile", "baseline"])
    assert alternate["fingerprint"] != r13["fingerprint"]
    current, verified = live("matched-current", dict(crt, fingerprint=r13["fingerprint"]))
    default, r9 = live("phase1", crt, ["--citation-version", "r9"])
    assert r9["fingerprint"] == crt["fingerprint"]
    mismatched, r10 = live("unmatched", crt, ["--citation-version", "r10"])
    assert r10["fingerprint"] != r9["fingerprint"]
    assert (mismatched["sig"]["p"], mismatched["sig"]["alt"]) == (None, None)
    assert "TRG-11" in mismatched["sig"]["flags"] and mismatched["target"] == "review"

    unmatched_r11, r11 = live("unmatched-r11", crt, ["--citation-version", "r11"])
    assert r11["fingerprint"].startswith(citation.V7_1_R11 + ":docp1-v1:")
    assert unmatched_r11["target"] == "review"
    assert "TRG-11" in unmatched_r11["sig"]["flags"]

    unmatched_r12, r12 = live("unmatched-r12", crt, ["--citation-version", "r12"])
    assert unmatched_r12["target"] == "review" and r12["fingerprint"] != r11["fingerprint"]
    with pytest.raises(ValueError, match="citation_version_requires_article_profile"):
        citation.result_preview(article, dict(r12, fingerprint=citation.V7_1_R12 + ":legacy"))

    # This matching CRT is a test fixture only, never an approved r10 calibration.
    matched, repeated = live(
        "matched",
        dict(crt, fingerprint=r10["fingerprint"]),
        ["--citation-version", "r10"],
    )
    assert repeated["fingerprint"] == r10["fingerprint"]
    for case, result, version in (
        (current, verified, citation.V7_1_R13),
        (default, r9, citation.V7_1_R9),
        (matched, repeated, citation.V7_1_R10),
    ):
        assert case["sig"]["p"] == calibrated(0.95, crt["calibration"]["ax"])
        assert case["sig"]["alt"] == calibrated(0.95, crt["calibration"]["alt"])
        assert case["target"] == "preview" and "TRG-11" not in case["sig"]["flags"]
        assert result["citation_record"]["version"] == version
        assert result["preview"] is not None
        assert citation.result_preview(article, case["result"]) == result["preview"]
        replay_dir = tmp_path / ("replay-" + version)
        ledger = Runtime.create(replay_dir, simulated=True)
        try:
            config = (
                crt
                if version == citation.V7_1_R9
                else dict(crt, fingerprint=result["fingerprint"])
            )
            ledger.configure((replay_dir / "lead.key").read_text().strip(), config, 1)
            ledger.ingest_cached(
                (replay_dir / "tech.key").read_text().strip(), article, result
            )
            restored = ledger.case(article["case_id"])
            assert restored["sig"] == case["sig"]
            assert restored["target"] == case["target"]
            assert restored["preview"] == case["preview"]
        finally:
            ledger.close()
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        citation.result_preview(
            article, dict(r10, citation_record=r9["citation_record"])
        )
