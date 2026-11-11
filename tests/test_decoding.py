import pytest


@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_cpu_grammar_mask_preserves_device_and_rejects_forbidden_token(device):
    torch = pytest.importorskip("torch")
    xgrammar = pytest.importorskip("xgrammar")
    if device == "cuda" and not torch.cuda.is_available():
        pytest.skip("CUDA unavailable")
    from xgrammar.contrib.hf import LogitsProcessor

    from clue.decoding import CpuMaskLogitsProcessor

    compiler = xgrammar.GrammarCompiler(
        xgrammar.TokenizerInfo([b"a", b"b", b"<eos>"], stop_token_ids=[2])
    )
    grammar = compiler.compile_grammar('root ::= "ab"')
    processor = CpuMaskLogitsProcessor(LogitsProcessor(grammar))
    ids = torch.tensor([[0]], device=device)
    scores = torch.tensor([[1.0, 100.0, 100.0]], device=device)
    masked = processor(ids, scores)
    assert masked.device == scores.device and masked.dtype == scores.dtype
    assert masked.argmax(-1).item() == 0
    assert torch.isneginf(masked[0, 1:]).all()
    # A second generation step must consume the previous token, not reset grammar state.
    masked = processor(torch.tensor([[0, 0]], device=device), torch.ones_like(scores))
    assert masked.argmax(-1).item() == 1
    assert torch.isneginf(masked[0, [0, 2]]).all()
