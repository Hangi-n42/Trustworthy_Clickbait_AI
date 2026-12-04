"""Private A100 experiment. Pair the production first ④ request with one extra state check."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import time
from unittest.mock import patch

from clue.citation import parts_of
from clue.core import AX_REV, canonical, digest, read_json, sentences, strict_json, validate_article, write_json
from clue.evidence_format import EvidenceFormatDecoder, FORMAT_VERSION, XGRAMMAR_VERSION
from clue.models import LocalModels, extraction_prompts, hash_file, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS


ARMS = ("baseline", "commitment")
SOURCE_MAIN = "9768c62d7fa341908c73aefcad09dd0b5fa00879"
STATE_CHECK = (
    "근거를 선택하기 전에 같은 주체의 같은 사안에서 제목이 말하는 상태까지 확인하라. "
    "전망을 말한 제목은 해당 전망 발언으로, 검토를 말한 제목은 해당 검토 사실로 지지할 수 있다. "
    "확정이나 실행을 말한 제목에는 해당 결정이나 실행을 확인하는 근거가 필요하다. "
    "결정 근거가 없다는 이유만으로 반박하지 말고, 해당 당사자가 같은 사안을 직접 부인한 경우에만 그 부인을 반박 근거로 삼아라."
)
BASELINE, REPAIR = extraction_prompts("schema_roles")
SYSTEM = dict(baseline=BASELINE, commitment=BASELINE + "\n" + STATE_CHECK)


def hash_text(text):
    return sha256(text.encode()).hexdigest()


def frozen_articles(path, expected):
    source = path.read_bytes()
    if sha256(source).hexdigest() != expected:
        raise ValueError("input bytes differ from pre-registered SHA-256")
    articles = [validate_article(strict_json(line)) for line in source.splitlines() if line.strip()]
    if (not articles or len({a["case_id"] for a in articles}) != len(articles)
            or any(not a["local_inference"] or not a["body"].strip() for a in articles)):
        raise ValueError("empty, duplicate, or unauthorized article")
    return articles


class FirstSelector(LocalModels):
    """Use the production grouping, chat template, greedy generator and grammar; load A.X only."""

    def load(self, folder, torch, transformers):
        expected = read_json(Path(__file__).resolve().parents[2]/"src/clue/model_files.json")["ax"]
        files = {p.name for p in folder.iterdir() if p.suffix in {".json", ".model", ".txt", ".safetensors"}
                 and p.name != "download-manifest.json"}
        if files != set(expected) or any(hash_file(folder/name) != checksum for name, checksum in expected.items()):
            raise ValueError("A.X checkpoint or tokenizer differs from pinned snapshot")
        self.device, self.torch = "cuda", torch
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(folder, local_files_only=True)
        if self.tokenizer.chat_template != read_json(folder/"tokenizer_config.json")["chat_template"]:
            raise ValueError("unexpected tokenizer chat template")
        self.ax = transformers.AutoModelForCausalLM.from_pretrained(
            folder, local_files_only=True, dtype=torch.float16, use_safetensors=True
        ).to("cuda").eval()
        if next(self.ax.parameters()).dtype != torch.float16:
            raise ValueError("A.X did not load in FP16")
        self.format_decoder = EvidenceFormatDecoder(self.tokenizer, self.ax)
        self.cpu_grammar_mask = True
        return digest(expected)

    def generate_json(self, system, user, log, limit, **options):
        log.update(system=system, user=user)
        generate = self.ax.generate

        def capture(*args, **kwargs):
            prompt_ids = kwargs["input_ids"][0].tolist()
            log["input_token_ids"] = prompt_ids
            result = generate(*args, **kwargs)
            output = result[0, len(prompt_ids):].tolist()
            log["output_token_ids"] = output
            log["untrimmed_decode"] = self.tokenizer.decode(
                output, skip_special_tokens=False, clean_up_tokenization_spaces=False)
            return result

        with patch.object(self.ax, "generate", capture):
            try:
                return super().generate_json(system, user, log, limit, **options)
            finally:
                if "prompt" not in log:
                    # The normal generator rejects over-budget requests before saving the rendered input.
                    log["prompt"] = self.tokenizer.apply_chat_template(
                        [{"role":"system","content":system},{"role":"user","content":canonical(user)}],
                        tokenize=False, add_generation_prompt=True)
                    log["input_token_ids"] = self.tokenizer.encode(
                        log["prompt"], add_special_tokens=False, truncation=False)


def first_record(model, article, arm):
    trace = {}
    parts = parts_of(article["title"])
    model.grouped_prompt = SYSTEM[arm]
    proposal = candidate = error = runtime_error = None
    model.torch.cuda.synchronize()
    model.torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    try:
        model.grouped_proposal(article, trace)
    except ValueError as exc:
        error = trace.get("request_error") or str(exc)
    except RuntimeError as exc:
        error = runtime_error = str(exc)
    if trace.get("raw") is not None:
        try:
            proposal = parse_model_json(trace["raw"])
            candidate = linked_candidate(article, parts, proposal, nomination_limit=MAX_NOMINATIONS)
        except (ValueError, KeyError, TypeError) as exc:
            error = error or str(exc)
    if runtime_error is None:
        try:
            model.torch.cuda.synchronize()
        except RuntimeError as exc:
            error = runtime_error = str(exc)
    return dict(id=article["case_id"], article_hash=digest(article), source_version=article["version"],
                part_texts=parts, sentence_count=len(sentences(article["body"])), trace=trace, proposal=proposal,
                first_candidate=candidate, first_error=error, runtime_error=runtime_error,
                first_raw_sha256=hash_text(trace["raw"]) if "raw" in trace else None,
                first_prompt_sha256=hash_text(trace["prompt"]) if "prompt" in trace else None,
                final_candidate=candidate if trace.get("format_complete") and not error else None,
                selector_seconds=time.monotonic()-started, peak_bytes=model.torch.cuda.max_memory_allocated(),
                peak_reserved_bytes=model.torch.cuda.max_memory_reserved())


def load_fixture(folder, raw_sha, env_sha, articles):
    if not folder:
        if raw_sha or env_sha:
            raise ValueError("missing baseline fixture directory")
        return {}, None
    data, env_data = (folder/"raw.jsonl").read_bytes(), (folder/"environment.json").read_bytes()
    if sha256(data).hexdigest() != raw_sha or sha256(env_data).hexdigest() != env_sha:
        raise ValueError("baseline fixture raw or environment hash mismatch")
    env = strict_json(env_data)
    if (env["name"] != "ax" or env["revision"] != AX_REV or env["tokenizer_revision"] != AX_REV
            or env["engine"]["activation"] != "float16" or env["prompt_hash"] != digest([BASELINE,REPAIR])
            or env["schema"]["version"] != FORMAT_VERSION or env["schema"]["xgrammar"] != XGRAMMAR_VERSION):
        raise ValueError("incompatible baseline fixture")
    by_id = {}
    for line in data.splitlines():
        if not line.strip():
            continue
        row = strict_json(line)
        if row["id"] in by_id:
            raise ValueError("duplicate baseline fixture id")
        by_id[row["id"]] = row
    for a in articles:
        row = by_id.get(a["case_id"])
        if row is None:
            continue
        parts = parts_of(a["title"])
        if row["article_hash"] != digest(a) or row["source_version"] != a["version"] or row["part_texts"] != parts:
            raise ValueError("baseline fixture article/version mismatch")
        proposal = candidate = None
        if row["trace"].get("raw") is not None:
            if row["trace"].get("mask_backend") != "xgrammar-cpu-v1":
                raise ValueError("baseline fixture mask backend mismatch")
            try:
                proposal = parse_model_json(row["trace"]["raw"])
                candidate = linked_candidate(a,parts,proposal,nomination_limit=MAX_NOMINATIONS)
            except (ValueError, KeyError, TypeError):
                pass
        if row["proposal"] != proposal or row["first_candidate"] != candidate:
            raise ValueError("baseline fixture nomination differs from raw")
    return by_id, dict(raw_sha256=raw_sha, environment_sha256=env_sha, prior_input_sha256=env["input_sha256"])


def fixture_comparison(prior, current):
    if prior is None:
        return None
    old, new = prior["trace"], current["trace"]
    fields = ("prompt", "raw", "output_token_ids", "format_complete")
    matched = {name:(old[name] == new[name] if name in old and name in new else None) for name in fields}
    return dict(fixture_record_hash=digest(prior), matched=matched, proposal_equal=prior["proposal"] == current["proposal"])


def run_pairs(model, articles, env, out, start, stop, stop_file=None, prior=None):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    completed = 0
    with ExitStack() as stack:
        streams = {}
        for arm in ARMS:
            dest = out/arm
            dest.mkdir(mode=0o700)
            write_json(dest/"environment.json", dict(env, trial_arm=arm, prompt_hash=digest([SYSTEM[arm],REPAIR]),
                                                   first_system_sha256=hash_text(SYSTEM[arm])))
            streams[arm] = stack.enter_context((dest/"raw.jsonl").open("x", encoding="utf-8"))
        for index in range(start, stop):
            if stop_file is not None and stop_file.exists():
                break
            article = articles[index]
            order = ARMS if index % 2 == 0 else ARMS[::-1]
            for order_index, arm in enumerate(order):
                record = first_record(model, article, arm)
                record.update(input_index=index, arm=arm, pair_order=list(order), order_index=order_index)
                if arm == "baseline" and prior is not None:
                    record["fixture"] = fixture_comparison(prior.get(article["case_id"]), record)
                streams[arm].write(canonical(record)+"\n")
                streams[arm].flush()
                if record["runtime_error"] is not None:
                    raise RuntimeError("A100 inference failed; see the saved first response")
            completed += 1
            print(f"completed pair {index+1}/{len(articles)}",flush=True)
    receipt = dict(input_sha256=env["input_sha256"],start=start,stop=stop,next_start=start+completed,
                   completed_pairs=completed,completed_range=(start+completed==stop),
                   raw_sha256={a:hash_file(out/a/"raw.jsonl") for a in ARMS},
                   environment_sha256={a:hash_file(out/a/"environment.json") for a in ARMS})
    write_json(out/"receipt.json",receipt)
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("input", "models", "out"):
        p.add_argument("--"+flag, type=Path, required=True)
    p.add_argument("--input-sha256", required=True, help="Hash of the preregistered, label-free input JSONL")
    p.add_argument("--start",type=int,default=0,help="Inclusive index in the frozen file")
    p.add_argument("--stop",type=int,help="Exclusive index in the frozen file")
    p.add_argument("--stop-file",type=Path,help="Yield the GPU after the current pair when this path exists")
    p.add_argument("--baseline-fixture",type=Path,help="Optional archived A.X directory for baseline replay comparison")
    p.add_argument("--fixture-raw-sha256")
    p.add_argument("--fixture-environment-sha256")
    args = p.parse_args()
    os.umask(0o077)
    articles = frozen_articles(args.input,args.input_sha256)
    stop = len(articles) if args.stop is None else args.stop
    if not 0 <= args.start < stop <= len(articles):
        p.error("invalid half-open input range")
    if args.out.exists():
        p.error("--out must be a new directory")
    prior, fixture = load_fixture(args.baseline_fixture,args.fixture_raw_sha256,args.fixture_environment_sha256,articles)
    import torch
    import transformers
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1 or "A100" not in torch.cuda.get_device_name():
        raise RuntimeError("requires exactly one visible contest A100")
    torch.set_num_threads(min(6,torch.get_num_threads()))
    torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    model = object.__new__(FirstSelector)
    snapshot = model.load(args.models,torch,transformers)
    torch.cuda.synchronize()
    src = Path(__file__).resolve().parents[2]/"src/clue"
    env = dict(name="ax", repo="skt/A.X-4.0-Light", revision=AX_REV, tokenizer_revision=AX_REV, source_main=SOURCE_MAIN,
               engine=dict(model_class=type(model.ax).__name__,activation="float16"), snapshot_sha256=snapshot,
               template_sha256=hash_text(model.tokenizer.chat_template), torch=torch.__version__, transformers=transformers.__version__,
               cuda_build=torch.version.cuda,
               gpu=torch.cuda.get_device_name(), load_seconds=time.monotonic()-started, load_peak_bytes=torch.cuda.max_memory_allocated(),
               runner_sha256=hash_file(__file__), core_sha256={p.name:hash_file(p) for p in src.glob("*.py")},
               schema=model.format_decoder.fingerprint, mask_backend="xgrammar-cpu-v1", do_sample=False,
               first_requests_only=True, repair_system_sha256=hash_text(REPAIR),
               input_sha256=args.input_sha256, input_count=len(articles), fixture=fixture)
    run_pairs(model,articles,env,args.out,args.start,stop,args.stop_file,prior if fixture else None)


if __name__ == "__main__":
    main()
