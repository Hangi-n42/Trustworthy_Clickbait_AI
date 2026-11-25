"""Development-only DQ-7 probe using a pinned, offline three-way NLI model."""

import uuid
from pathlib import Path

from .records import digest, write
from .sentences import resolve_sentence

MODEL = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
LABELS = {"entailment", "contradiction", "neutral"}
MAX_PAIR_TOKENS = 512


def score_pair(premise, hypothesis):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    options = {
        "revision": REVISION,
        "local_files_only": True,
        "trust_remote_code": False,
    }
    tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
    encoded = tokenizer(premise, hypothesis, truncation=False, return_tensors="pt")
    tokens = encoded["input_ids"].shape[-1]
    if tokens > MAX_PAIR_TOKENS:
        raise ValueError("pair_exceeds_512_tokens")
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL, use_safetensors=True, **options
    ).eval()
    if model.config._commit_hash != REVISION:
        raise ValueError("model_revision_mismatch")
    labels = model.config.id2label
    if set(labels) != {0, 1, 2} or set(labels.values()) != LABELS:
        raise ValueError("unexpected_nli_labels")
    with torch.inference_mode():
        logits = model(**encoded).logits
        if logits.shape != (1, 3) or not torch.isfinite(logits).all():
            raise ValueError("invalid_nli_logits")
        values = logits[0].double().softmax(dim=0).tolist()
    probabilities = {labels[i]: value for i, value in enumerate(values)}
    return {
        "relation": max(probabilities, key=probabilities.get),
        "probabilities": probabilities,
        "pair_tokens": tokens,
        "device": str(model.device),
    }


def run_dq7(article, sentence_id, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "run_id": str(uuid.uuid4()),
        "question_version": "DQ-7-dev-v1",
        "model": MODEL,
        "model_revision": REVISION,
        "sentence_id": sentence_id,
    }
    try:
        citation = resolve_sentence(article, sentence_id)
    except ValueError as exc:
        result.update(status="held", reasons=str(exc).split(", "))
    else:
        result.update(
            status="running",
            article_hash=digest(article),
            citation=citation,
            title=article["title"],
        )
        write(out / "result.json", result)
        try:
            scores = score_pair(citation["quote"], article["title"])
        except (OSError, RuntimeError, ValueError, ImportError) as exc:
            result.update(status="failed", error_type=type(exc).__name__, error=str(exc))
        else:
            result.update(status="scored", **scores)
    write(out / "result.json", result)
    return result
