"""Keep grammar constraints available without a CUDA masking kernel on Windows."""


class CpuMaskLogitsProcessor:
    def __init__(self, processor):
        self.processor = processor

    def __call__(self, input_ids, scores):
        # Keep the same stateful grammar processor for every generated token.
        # Only logits move to CPU; the model and its KV cache stay on their device.
        masked = self.processor(input_ids, scores.to("cpu"))
        return masked.to(device=scores.device, dtype=scores.dtype)
