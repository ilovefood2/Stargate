"""Invoked only through the dedicated, offline moss-mlx Python environment."""
import json
from pathlib import Path
import sys


def main(folder, request, output):
    import mlx.core as mx
    from PIL import Image
    from moss_image_mlx.pipeline import MOSSImagePipeline, Request
    params = json.loads(Path(request).read_text("utf-8"))
    req = Request(**params)
    # Bound reusable buffers and let the pinned pipeline release the text
    # encoder before denoising and the transformer before decoding.
    mx.set_cache_limit(128 << 20)
    pipeline = MOSSImagePipeline(folder, low_memory=True, cache_dir=False)
    def progress(index, steps):
        print(f"PROGRESS 图片采样 {index+1}/{steps}", flush=True)
        if index+1 == steps:
            print("STAGE MOSS-Image · VAE 解码", flush=True)
    frame = pipeline(req,on_step=progress)
    Image.fromarray(frame).save(output,format="PNG")
    with Image.open(output) as result:
        result.verify()


if __name__ == "__main__":
    main(*sys.argv[1:])
