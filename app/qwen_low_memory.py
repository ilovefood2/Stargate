"""Single-image Qwen 2.1 runner for Stargate's low-memory option.

Only the disposable mflux child sees these classes. Its CLI still owns model
loading, quantization, sampling and output. No changes to the user's install.
"""
import gc
from pathlib import Path
import runpy
import sys


class LastUse:
    """Evaluate one encoder layer and let its weights go before the next."""
    def __init__(self, layer, evaluate):
        self.layer = layer
        self.evaluate = evaluate

    def __call__(self, *args, **kwargs):
        if self.layer is None:
            raise RuntimeError("编码层已释放，当前 mflux 需要重复编码。请关闭低内存模式。")
        result = self.layer(*args, **kwargs)
        # Vision returns a tensor. The language stack returns (hidden, cache)
        # and ignores cache for the final prompt pass.
        self.evaluate(result[0] if isinstance(result, tuple) else result)
        self.layer = None
        return result


def release_as_used(layers, evaluate):
    for i, layer in enumerate(layers):
        layers[i] = LastUse(layer, evaluate)


def load_block(block, mx):
    """Recreate mflux's runtime quantization for just one checkpoint block."""
    installed = []
    for shard, keys in block.shard_keys.items():
        loaded = mx.load(shard)
        for key in keys:
            name = key[len(block.prefix):]
            raw = loaded[key]
            parent, _, leaf = name.rpartition(".")
            if leaf == "weight" and parent + ".scales" in block.names and raw.dtype != mx.uint32:
                layer = block.module
                for part in parent.split("."):
                    layer = layer[int(part)] if part.isdigit() else getattr(layer, part)
                parts = mx.quantize(raw, group_size=layer.group_size, bits=layer.bits, mode=layer.mode)
                for suffix, value in zip(("weight", "scales", "biases"), parts):
                    installed.append(block.installable(parent + "." + suffix, value))
            else:
                installed.append(block.installable(name, raw))
    if {name for name, _ in installed} != block.names:
        raise RuntimeError("低内存模式无法匹配采样权重，请检查模型或关闭低内存模式。")
    mx.async_eval([value for _, value in installed])
    return installed


def stream_transformer(transformer, root, mx):
    # mflux's normal streamer expects weights to be pre-quantized on disk.
    # Keep only the current and prefetched blocks, without writing a second model.
    from mflux.models.common.ssd_stream.streamer import Streamer
    from mlx.utils import tree_unflatten

    class QuantizedStreamer(Streamer):
        def read(self, block):
            return load_block(block, mx)

    streamer = QuantizedStreamer(cycle=True)
    streamer.wrap(transformer.transformer_blocks, root / "transformer", "transformer_blocks.",
                  methods=("text_forward", "image_forward", "forward_reference"))
    for block in streamer.blocks:
        # Also drop scales and biases created in memory, absent from a BF16 shard.
        block.empty = tree_unflatten([(name, block.placeholder()) for name in block.names])
        block.module.update(block.empty, strict=False)
    transformer.use_packed_projections = False
    transformer.compile_steps = False


def low_memory_model(base, mx):
    class SingleImage(base):
        def generate_image(self, *args, **kwargs):
            # With CFG mflux also encodes a negative prompt. Auto-mask may
            # use the encoder before _encode_prompt, so never alter it earlier.
            self._remaining_prompts = 2 if kwargs.get("guidance", 1) > 1 else 1
            return super().generate_image(*args, **kwargs)

        def _encode_prompt(self, *args, **kwargs):
            self._remaining_prompts -= 1
            last = self._remaining_prompts == 0
            print("STAGE 编码提示词和参考图", flush=True)
            if last:
                encoder = self.text_encoder
                language = getattr(encoder, "language_model", encoder)
                release_as_used(language.layers, mx.eval)
                if hasattr(encoder, "visual"):
                    release_as_used(encoder.visual.blocks, mx.eval)
                del encoder, language
            result = super()._encode_prompt(*args, **kwargs)
            mx.eval(*result)
            if last:
                self.text_encoder = None
                root = Path(sys.argv[sys.argv.index("--model") + 1])
                stream_transformer(self.transformer, root, mx)
                gc.collect()
                mx.clear_cache()
                print("STAGE 准备采样输入", flush=True)
            return result

    return SingleImage


def main():
    entry = Path(sys.argv[1])
    import mlx.core as mx
    mx.set_cache_limit(256 * 1024**2)
    if entry.name == "mflux-generate-qwen-2.1-edit":
        from mflux.models.qwen21.cli import qwen21_edit_generate as cli
        cli.QwenImage21Edit = low_memory_model(cli.QwenImage21Edit, mx)
    elif entry.name == "mflux-generate-qwen-2.1":
        from mflux.models.qwen21.cli import qwen21_generate as cli
        cli.QwenImage21 = low_memory_model(cli.QwenImage21, mx)
    else:
        raise ValueError("不支持的图片命令")
    sys.argv = sys.argv[1:]
    runpy.run_path(str(entry), run_name="__main__")


if __name__ == "__main__":
    main()
