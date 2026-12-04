"""Private A100 paired experiment. Input JSONL contains article fields only."""

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import time

from clue.citation import parts_of
from clue.core import canonical, digest, rows, sentences, validate_article
from clue.models import (
    CHOICE_SYSTEMS, POSITIVE_CHOICE, QUESTIONS, LocalModels, extraction_prompts, hash_file, linked_candidate,
    parse_model_json,
)
from clue.selection import MAX_NOMINATIONS


OFFICIAL_BF16 = ("qwen9", "gemma4")


class StudyModel(LocalModels):
    def choice(self, article, question):
        # Retain the alternatives from the same forward pass: a mass failure
        # can come from a newline or another format token, with valid A/B logits.
        alternatives = []

        def capture(_module, _args, output):
            logits = output.logits[0, -1].detach().float().cpu().double()
            probabilities, indices = logits.softmax(0).topk(5)
            for probability, index in zip(probabilities.tolist(), indices.tolist()):
                token_text = self.tokenizer.decode(
                    [index], skip_special_tokens=False, clean_up_tokenization_spaces=False
                )
                alternatives.append({"id": index, "token": token_text, "probability": probability})

        with self.ax.register_forward_hook(capture):
            result = super().choice(article, question)
        result["top_tokens"] = alternatives
        return result

    def generate_json(self, system, user, log, limit, **kwargs):
        # Production parses a trimmed string. Preserve the exact generated IDs
        # and EOS as well, including for a truncated or semantically invalid reply.
        generate = self.ax.generate
        def capture(*args, **settings):
            result = generate(*args, **settings)
            output = result[0, settings["input_ids"].shape[1]:].tolist()
            log["output_token_ids"] = output
            log["untrimmed_decode"] = self.tokenizer.decode(
                output, skip_special_tokens=False, clean_up_tokenization_spaces=False
            )
            return result
        self.ax.generate = capture
        try:
            return super().generate_json(system, user, log, limit, **kwargs)
        finally:
            self.ax.generate = generate

    def encode_prompt(self, system, user):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user if isinstance(user, str) else canonical(user)},
        ]
        options = {} if self.name == "ax" else {"enable_thinking": False}
        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                                   **options)
        return text, self.tokenizer.encode(text, add_special_tokens=False, truncation=False)

    def prompt(self, system, user):
        text, ids = self.encode_prompt(system, user)
        if len(ids) > min(8192, self.ax.config.max_position_embeddings) - 110:
            raise ValueError("full_input_exceeds_budget")
        return text, ids, self.torch.tensor([ids], device=self.device)


def verify_snapshot(directory, expected):
    # Transformers loads this file automatically even when the official model
    # derives its entire generation configuration from config.json.
    if "generation_config.json" not in expected["files"] and os.path.lexists(directory / "generation_config.json"):
        raise ValueError("unverified generation_config.json in checkpoint")
    for name, target in expected["files"].items():
        path = directory / name
        with path.open("rb") as src:
            if len(target) == 64:
                got = hashlib.file_digest(src, "sha256").hexdigest()
            else:
                blob = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    blob.update(block)
                got = blob.hexdigest()
        if got != target:
            raise ValueError("checkpoint file hash mismatch " + name)


def load_official_bf16(directory, pinned, torch, transformers):
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError("official model requires BF16 on the contest GPU")
    model_class = getattr(transformers, pinned["architecture"])
    model, info = model_class.from_pretrained(
        directory, local_files_only=True, dtype=torch.bfloat16, device_map={"": "cuda"},
        output_loading_info=True,
    )
    for key in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs", "conversion_errors"):
        if info.get(key):
            raise ValueError(f"incomplete official checkpoint: {key}={info[key]}")
    text = model.config.get_text_config()
    head = model.get_output_embeddings().weight
    if (type(model).__name__ != pinned["architecture"] or head.dtype != torch.bfloat16
            or head.device.type != "cuda" or head.shape[0] != text.vocab_size):
        raise ValueError("official BF16 text output head does not match checkpoint")
    # Both published checkpoints nest text limits. The existing gate and grammar
    # read them from the top-level config; mirror the official values in memory.
    model.config.vocab_size = text.vocab_size
    model.config.max_position_embeddings = text.max_position_embeddings
    return model.eval(), dict(model_class=type(model).__name__, activation="bfloat16",
                              quantization=None, text_vocab_size=text.vocab_size,
                              text_context=text.max_position_embeddings)


def main():
    import torch
    import transformers
    from clue.evidence_format import EvidenceFormatDecoder

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=("ax", "qwen", "exaone", *OFFICIAL_BF16))
    parser.add_argument("directory", type=Path)
    parser.add_argument("articles", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--tokenizer", type=Path, help="Official upstream tokenizer and template snapshot")
    args = parser.parse_args()
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=False)
    if not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name():
        raise RuntimeError("contest A100 required")
    torch.set_num_threads(min(6, torch.get_num_threads()))
    pinned = json.loads(Path(__file__).with_name("three_model_checkpoints.json").read_text())[args.name]
    verify_snapshot(args.directory, pinned)
    if args.name == "qwen":
        if not args.tokenizer:
            raise ValueError("the upstream Qwen tokenizer and chat template are required")
        verify_snapshot(args.tokenizer, pinned["tokenizer"])
    elif args.tokenizer and args.tokenizer.resolve() != args.directory.resolve():
        raise ValueError("use the pinned model tokenizer")
    m = object.__new__(StudyModel)
    m.name, m.device, m.torch = args.name, "cuda", torch
    m.tokenizer = transformers.AutoTokenizer.from_pretrained(args.tokenizer or args.directory, local_files_only=True)
    template_sha256 = hashlib.sha256(m.tokenizer.chat_template.encode()).hexdigest()
    if args.name in OFFICIAL_BF16 and template_sha256 != pinned["chat_template_sha256"]:
        raise ValueError("tokenizer did not load the pinned official chat template")
    t0 = time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    if args.name == "ax":
        m.ax = transformers.AutoModelForCausalLM.from_pretrained(
            args.directory, local_files_only=True, dtype=torch.float16
        ).to("cuda").eval()
        engine = dict(model_class=type(m.ax).__name__, activation="float16")
    elif args.name in OFFICIAL_BF16:
        m.ax, engine = load_official_bf16(args.directory, pinned, torch, transformers)
    else:
        from three_model_weights import load_text_weights
        m.ax, engine = load_text_weights(args.directory)
    m.grouped_prompt, m.missing_prompt = extraction_prompts("schema_roles")
    m.format_decoder = EvidenceFormatDecoder(m.tokenizer, m.ax)
    m.cpu_grammar_mask = True
    torch.cuda.synchronize()
    meta = dict(name=args.name, repo=pinned["repo"], revision=pinned["revision"],
                tokenizer_revision=pinned.get("tokenizer", pinned)["revision"],
                generation_config_source="generation_config.json" if "generation_config.json" in pinned["files"] else "model_config",
                generation_config_sha256=digest(json.loads(m.ax.generation_config.to_json_string(use_diff=False))),
                generation_eos_token_id=m.ax.generation_config.eos_token_id,
                load_seconds=time.monotonic()-t0, engine=engine,
                torch=torch.__version__, transformers=transformers.__version__,
                python=sys.version.split()[0], cuda_build=torch.version.cuda,
                packages={package: version(package) for package in ("kiwipiepy", "accelerate", "safetensors", "xgrammar")},
                gpu=torch.cuda.get_device_name(), load_peak_bytes=torch.cuda.max_memory_allocated(),
                runner_sha256=hash_file(Path(__file__)),
                weights_loader_sha256=(hash_file(Path(__file__).with_name("three_model_weights.py"))
                                       if args.name in ("qwen", "exaone") else None),
                schema=m.format_decoder.fingerprint, prompt_hash=digest([m.grouped_prompt, m.missing_prompt]),
                p1_prompt_hash=digest([CHOICE_SYSTEMS["dq1"], QUESTIONS["dq1"], POSITIVE_CHOICE["dq1"]]),
                template_sha256=template_sha256,
                input_sha256=hashlib.sha256(args.articles.read_bytes()).hexdigest(),
                thinking="model default" if args.name=="ax" else "off")
    with (args.out/"environment.json").open("x") as env_file:
        env_file.write(canonical(meta)+"\n")
    run_articles(m, args.articles, args.out)


def run_articles(m, input_path, out):
    torch = m.torch
    articles = [validate_article(article) for article in rows(input_path)]
    if not articles or any(not a["local_inference"] for a in articles):
        raise ValueError("unexpected or unauthorized model input")
    # The token-longest grouped request runs first for each tokenizer. Nothing is truncated.
    def request_length(a):
        sents, parts = sentences(a["body"]), parts_of(a["title"])
        user = canonical({"제목":a["title"],"주장":[[i,p["claim"]] for i,p in enumerate(parts,1)],
                          "원문":[[s["id"],s["text"]] for s in sents]})
        return len(m.encode_prompt(m.grouped_prompt,user)[1])
    # Count the full input for ordering; only the stage that sends it enforces its budget.
    measured = sorted(((request_length(a), a) for a in articles), key=lambda item: item[0], reverse=True)
    outfile = out/"raw.jsonl"
    with outfile.open("x") as dest:
        for seq,(grouped_length,a) in enumerate(measured):
            started=time.monotonic()
            trace={}
            rec=dict(id=a["case_id"],article_hash=digest(a),source_version=a["version"],
                     part_texts=parts_of(a["title"]),sentence_count=len(sentences(a["body"])),
                     grouped_prompt_tokens=grouped_length,dq1=None,proposal=None,
                     first_candidate=None,final_candidate=None,first_error=None,trace=trace)
            torch.cuda.reset_peak_memory_stats()
            try:
                rec["dq1"]=m.choice(a,"dq1")
            except ValueError as exc:
                rec["dq1_error"]=str(exc)
            torch.cuda.synchronize()
            mid=time.monotonic()
            try:
                rec["final_candidate"]=m.extract_repaired(a,trace)
            except ValueError as exc:
                rec["final_error"]=str(exc)
            try:
                first=parse_model_json(trace.get("raw",""))
                rec["proposal"]=first
                rec["first_candidate"]=linked_candidate(a,rec["part_texts"],first,nomination_limit=MAX_NOMINATIONS)
            except (ValueError,KeyError,TypeError) as exc:
                rec["first_error"]=trace.get("request_error") or str(exc)
            torch.cuda.synchronize()
            rec.update(dq_seconds=mid-started,selector_seconds=time.monotonic()-mid,
                       peak_bytes=torch.cuda.max_memory_allocated(),peak_reserved_bytes=torch.cuda.max_memory_reserved())
            dest.write(canonical(rec)+"\n")
            dest.flush()
            if seq==0:
                feasibility = {
                    "id":a["case_id"], "grouped_tokens":rec["grouped_prompt_tokens"],
                    "two_token_logits":bool(rec["dq1"] and len(rec["dq1"]["logits"])==2),
                    "p1_valid":bool(rec["dq1"] and rec["dq1"]["score"] is not None),
                    "complete_json":bool(trace.get("format_complete")),
                    "valid_first_nomination":rec["first_candidate"] is not None,
                    "first_error":rec["first_error"],
                }
                with (out/"longest.json").open("x") as f:
                    f.write(canonical(feasibility)+"\n")
                print("longest input",canonical(feasibility),flush=True)
            if (seq+1)%10==0:
                print("completed",seq+1,len(articles),flush=True)


if __name__=="__main__":
    main()
