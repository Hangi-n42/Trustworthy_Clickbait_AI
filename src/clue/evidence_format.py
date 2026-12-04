"""Opt-in grammar for section ④. The source IDs, their roles and the reason are model choices."""

import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path

from .core import REASONS

FORMAT_VERSION = "ax-b-canonical-fields-v1"
XGRAMMAR_VERSION = "0.1.21"


def evidence_grammar(part_count, sentence_count, *, grouped):
    if type(part_count) is not int or part_count < 1:
        raise ValueError("invalid_format_part_count")
    if type(sentence_count) is not int or sentence_count < 1:
        raise ValueError("invalid_format_sentence_count")
    if type(grouped) is not bool or (not grouped and part_count != 1):
        raise ValueError("invalid_format_request_shape")

    # Terminals are literal JSON fragments escaped for XGrammar's EBNF.
    # Use the key order of B's existing examples for this separate experiment.
    lit = json.dumps
    if grouped:
        rows = [
            " ".join((lit('{"counter":'), "ids", lit(f',"part":{part},"support":'), "ids", lit("}")))
            for part in range(1, part_count + 1)
        ]
        root = " ".join((lit('{"links":['), ' "," '.join(rows), lit('],"reason":'), "reason", lit("}")))
    else:
        root = " ".join((lit('{"counter":'), "ids", lit(',"reason":'), "reason", lit(',"support":'), "ids", lit("}")))

    reasons = " | ".join(lit(lit(key)) for key in REASONS)
    numbers = " | ".join(lit(str(n)) for n in range(1, sentence_count + 1))
    # Repeated or conflicting nominations still go through the production validator.
    # No two-sentence cap here: this is the nomination, not the reader's quote list.
    return "\n".join((
        f"root ::= {root}",
        f"reason ::= {reasons}",
        'ids ::= "[" (sentence ("," sentence)*)? "]"',
        f"sentence ::= {numbers}",
    ))


class EvidenceFormatDecoder:
    def __init__(self, tokenizer, model):
        try:
            installed = version("xgrammar")
        except PackageNotFoundError as exc:
            raise RuntimeError(f"format_experiment_requires_xgrammar=={XGRAMMAR_VERSION}") from exc
        if installed != XGRAMMAR_VERSION:
            raise RuntimeError(f"format_experiment_requires_xgrammar=={XGRAMMAR_VERSION}")

        import xgrammar as xgr
        from xgrammar.contrib.hf import LogitsProcessor

        stops = model.generation_config.eos_token_id
        if stops is None:
            stops = tokenizer.eos_token_id
        if isinstance(stops, int):
            stops = [stops]
        if not stops:
            raise ValueError("format_experiment_requires_eos")
        info = xgr.TokenizerInfo.from_huggingface(
            tokenizer, vocab_size=model.config.vocab_size, stop_token_ids=stops
        )
        self.compiler = xgr.GrammarCompiler(info, cache_limit_bytes=64 * 1024**2)
        self.processor = LogitsProcessor
        self.fingerprint = {
            "version": FORMAT_VERSION,
            "xgrammar": installed,
            "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "vocab_size": model.config.vocab_size,
            "eos_token_ids": list(stops),
        }

    def generation_kwargs(self, part_count, sentence_count, *, grouped):
        grammar = evidence_grammar(part_count, sentence_count, grouped=grouped)
        compiled = self.compiler.compile_grammar(grammar)
        # Compiled grammars are cached by the compiler. A matcher consumes one response.
        return {"logits_processor": [self.processor(compiled)]}
