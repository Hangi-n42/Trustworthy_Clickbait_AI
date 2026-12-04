"""Load the text path of the two pinned compressed-tensors W4A16 checkpoints.

Their original 4-bit codes and group-128 scales are preserved. The text model is
the upstream Transformers class. Multimodal and speculative heads are unused.
"""

from pathlib import Path


def load_text_weights(directory):
    import torch
    from accelerate import init_empty_weights
    from safetensors import safe_open
    from transformers import AutoConfig, AutoModelForCausalLM, GenerationConfig

    config = AutoConfig.from_pretrained(directory, local_files_only=True)
    scheme, = config.quantization_config["config_groups"].values()
    weights = scheme["weights"]
    if (scheme["format"], weights["num_bits"], weights["group_size"], weights["strategy"]) != (
        "pack-quantized", 4, 128, "group"
    ):
        raise ValueError("unexpected W4A16 checkpoint format")
    text_config = config.get_text_config()
    text_config.dtype = torch.bfloat16
    with init_empty_weights():
        model = AutoModelForCausalLM.from_config(
            text_config, dtype=torch.bfloat16, attn_implementation="sdpa"
        )
    keys = set(model.state_dict())
    index = {}

    def text_key(key):
        if key.startswith("model.language_model."):
            return "model." + key.removeprefix("model.language_model.")
        if key.startswith("lm_head."):
            return key
        return None

    for path in sorted(Path(directory).glob("*.safetensors")):
        if "mtp" in path.name:
            continue
        with safe_open(path, framework="pt", device="cpu") as shard:
            for key in shard.keys():
                new = text_key(key)
                if new:
                    if new in index:
                        raise ValueError("duplicate checkpoint tensor")
                    index[new] = path, key

    def read(key):
        path, original = index[key]
        with safe_open(path, framework="pt", device="cpu") as shard:
            return shard.get_tensor(original).to("cuda")

    def nibbles(packed):
        byte = packed.contiguous().view(torch.uint8)
        return torch.stack((byte & 15, byte >> 4), dim=-1).flatten(1)

    class PackedLinear(torch.nn.Module):
        def __init__(self, prefix, layer):
            super().__init__()
            self.prefix = prefix
            self.check_reference = False
            shape = tuple(read(prefix + ".weight_shape").tolist())
            if shape != (layer.out_features, layer.in_features) or shape[1] % 128:
                raise ValueError("packed linear shape differs from official model")
            self.width = shape[1]
            packed = read(prefix + ".weight_packed")
            q = nibbles(packed)[:, :self.width]
            scales = read(prefix + ".weight_scale").to(torch.bfloat16)
            zero_key = prefix + ".weight_zero_point"
            if weights["symmetric"]:
                if zero_key in index:
                    raise ValueError("unexpected asymmetric zero")
                zero = torch.zeros_like(scales)
            else:
                # compressed-tensors packs the signed zero across output rows.
                zero = (nibbles(read(zero_key).T).T[:shape[0]].float() - 8).to(scales)
            if scales.shape != (shape[0], shape[1] // 128) or zero.shape != scales.shape:
                raise ValueError("packed group/zero shape")
            self.fused = False
            self.bias = None if layer.bias is None else torch.nn.Parameter(
                read(prefix + ".bias"), requires_grad=False
            )
            # tinygemm accepts a BF16 *additive* offset. AWQ stores an integer
            # zero point. Folding it into a rounded bias can change a weight
            # even before a dot product. Keep such layers in the checked path.
            exact_offset = -zero.float() * scales.float()
            self.offset_needs_dense = not torch.equal(
                exact_offset, exact_offset.to(torch.bfloat16).float()
            )
            if shape[0] % 16 == 0 and not self.offset_needs_dense:
                try:
                    packed_kernel = torch.ops.aten._convert_weight_to_int4pack(
                        ((q[:, ::2] << 4) | q[:, 1::2]).contiguous(), 8
                    )
                    scale_zero = torch.stack((scales, exact_offset.to(scales)), dim=-1).transpose(0, 1).contiguous()
                    # A basis-vector probe checks codes, sign, adjacent nibble
                    # order and zero/scale grouping on the actual checkpoint.
                    columns = sorted({0, 1, 7, 8, 127, 128, self.width - 1})
                    x = torch.zeros(len(columns), self.width, dtype=torch.bfloat16, device="cuda")
                    x[range(len(columns)), columns] = 1
                    actual = torch.ops.aten._weight_int4pack_mm(x, packed_kernel, 128, scale_zero).T
                    expected = (q[:, columns].float() - 8 - zero[:, [j // 128 for j in columns]].float())
                    expected *= scales[:, [j // 128 for j in columns]].float()
                    if torch.allclose(actual.float(), expected, rtol=0.025, atol=0.00013):
                        self.register_buffer("codes", packed_kernel)
                        self.register_buffer("scale_zero", scale_zero)
                        self.fused = True
                except (NotImplementedError, RuntimeError) as exc:
                    if not any(s in str(exc).lower() for s in ("not available", "not implemented", "not compiled", "no kernel image")):
                        raise
            if not self.fused:
                self.register_buffer("codes", packed)
                self.register_buffer("scale", scales)
                self.register_buffer("zero", zero)

        def forward(self, x):
            if self.check_reference:
                # Independent dense BF16 path from the serialized signed nibbles.
                packed = read(self.prefix + ".weight_packed")
                scales = read(self.prefix + ".weight_scale").float()
                shifts = torch.arange(0, 32, 4, device="cuda", dtype=torch.int32)
                q = (((packed.unsqueeze(-1) >> shifts) & 15) - 8).flatten(1)
                if weights["symmetric"]:
                    z = torch.zeros_like(scales)
                else:
                    encoded = read(self.prefix + ".weight_zero_point").T.contiguous()
                    z = ((((encoded.unsqueeze(-1) >> shifts) & 15) - 8).flatten(1).T).float()
                w = ((q.reshape(*scales.shape, 128).float() - z.unsqueeze(-1)) * scales.unsqueeze(-1))
                y = torch.nn.functional.linear(x.to(torch.bfloat16), w.reshape(-1, self.width).to(torch.bfloat16))
            elif self.fused:
                shape = x.shape[:-1]
                y = torch.ops.aten._weight_int4pack_mm(
                    x.reshape(-1, self.width).to(torch.bfloat16).contiguous(),
                    self.codes, 128, self.scale_zero,
                ).reshape(*shape, -1)
            else:
                q = nibbles(self.codes)[:, :self.width].reshape(*self.scale.shape, 128)
                w = ((q.float() - 8 - self.zero.float().unsqueeze(-1)) * self.scale.float().unsqueeze(-1))
                y = torch.nn.functional.linear(x.to(torch.bfloat16), w.reshape(-1, self.width).to(torch.bfloat16))
            return y if self.bias is None else y + self.bias

    count = fused = 0
    for name, layer in list(model.named_modules()):
        if name + ".weight_packed" in index:
            if not isinstance(layer, torch.nn.Linear):
                raise ValueError("unknown packed module " + name)
            obj = PackedLinear(name, layer)
            parent, _, child = name.rpartition(".")
            setattr(model.get_submodule(parent), child, obj)
            keys.remove(name + ".weight")
            if layer.bias is not None:
                keys.remove(name + ".bias")
            count += 1
            fused += int(obj.fused)
    if not count:
        raise ValueError("no checkpoint quantized layers loaded")
    for key in sorted(keys):
        tensor = read(key)
        parent, _, child = key.rpartition(".")
        module = model.get_submodule(parent)
        if child in module._parameters:
            setattr(module, child, torch.nn.Parameter(tensor, requires_grad=False))
        elif child in module._buffers:
            setattr(module, child, tensor)
        else:
            raise ValueError("missing model state " + key)
    if set(index) - keys - {
        name + suffix for name, layer in model.named_modules() if isinstance(layer, PackedLinear)
        for suffix in (".weight_shape", ".weight_packed", ".weight_scale", ".weight_zero_point", ".bias")
    }:
        raise ValueError("unused text checkpoint tensors")
    model = model.eval().to("cuda")
    model.generation_config = GenerationConfig.from_pretrained(directory, local_files_only=True)
    torch.cuda.empty_cache()
    # A non-article prompt tests the *whole* text path. On excessive drift the
    # same stored checkpoint runs through layerwise dense BF16. No re-quantizing.
    probe = torch.tensor([[17, 23, 29, 31, 37, 41]], device="cuda")
    modules = [layer for layer in model.modules() if isinstance(layer, PackedLinear)]
    with torch.inference_mode():
        actual = model(input_ids=probe, use_cache=False, logits_to_keep=1).logits.float()
        for layer in modules:
            layer.check_reference = True
        expected = model(input_ids=probe, use_cache=False, logits_to_keep=1).logits.float()
    relative = ((actual - expected).norm() / expected.norm().clamp_min(1.e-8)).item()
    same_top = bool(actual.argmax(-1).equal(expected.argmax(-1)))
    if not torch.isfinite(actual).all() or not torch.isfinite(expected).all():
        raise ValueError("nonfinite full-model reference probe")
    validation_fallback = relative > 0.025 or not same_top
    if not validation_fallback:
        for layer in modules:
            layer.check_reference = False
    else:
        # Store packed tensors on the device and use the checked BF16 formula;
        # the reference mode used for the check rereads tensors from disk.
        for layer in modules:
            prefix = layer.prefix
            layer.codes = read(prefix + ".weight_packed")
            layer.scale = read(prefix + ".weight_scale").to(torch.bfloat16)
            layer.zero = (torch.zeros_like(layer.scale) if weights["symmetric"] else
                          (nibbles(read(prefix + ".weight_zero_point").T).T.float() - 8).to(layer.scale))
            layer.fused = layer.check_reference = False
        fused = 0
        with torch.inference_mode():
            retried = model(input_ids=probe, use_cache=False, logits_to_keep=1).logits.float()
        if not torch.equal(retried, expected):
            raise ValueError("unpacked runtime does not reproduce dense reference")
    torch.cuda.empty_cache()
    return model, dict(packed_layers=count, native_int4_layers=fused, activation="bfloat16",
                       exact_offset_required_dense_layers=sum(layer.offset_needs_dense for layer in modules),
                       dense_probe_relative_l2=relative, dense_probe_same_top=same_top,
                       fallback_to_dense=validation_fallback, final_probe_relative_l2=0.0 if validation_fallback else relative,
                       group_size=128, model_class=type(model).__name__)
