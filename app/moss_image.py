"""OpenMOSS SFT, with distinct pinned MLX and CUDA representations."""
import json
import math
import os
from pathlib import Path
import struct
import tempfile

import pipeline as g
from pipeline import require
from video_models import manifest_state, total, verify_manifest

LABEL = "MOSS-Image SFT · MLX 8-bit"
MODEL = json.loads(Path(__file__).with_suffix(".json").read_text("utf-8"))
CUDA = json.loads(Path(__file__).with_name("moss_cuda.json").read_text("utf-8"))
CUDA_LABEL = "MOSS-Image SFT · CUDA BF16"


def weights():
    return dict(moss=dict(repo=CUDA["repo"],revision=CUDA["revision"],size=total(CUDA),exact_files=True,
                          files={n:sha for n,(_,sha) in CUDA["files"].items()}))


PY = g.RUNTIME / "moss-mlx/bin/python"
WORKER = Path(__file__).with_name("moss_worker.py")


def check_files(folder):
    amount, verified = manifest_state(MODEL, folder)
    require(amount == total(MODEL), "MOSS-Image 模型不完整，请连接 Data 盘或检查模型目录")
    return verified


def info(folder):
    amount, verified = manifest_state(MODEL, folder)
    return dict(label=LABEL, path=str(folder), folder=True, received=amount, verified=verified,
                bytes=amount if amount == total(MODEL) else 0, runtime=PY.is_file())


def resolve(folder, params, seed, *, remote=False):
    require(not any(params.get(k) for k in ("sources", "source", "refs", "manual_mask", "auto_mask",
            "character_sheet", "image_strength", "edit_strength", "lora_name", "extra_loras")),
            "MOSS-Image 仅支持文生图，请移除参考图和蒙版或切换图片模型")
    prompt, negative = params.get("prompt"), params.get("negative_prompt", "")
    require(isinstance(prompt,str) and prompt.strip() and len(prompt)<=5000 and "\0" not in prompt,
            "MOSS-Image 提示词长度应为 1–5000 字")
    require(isinstance(negative,str) and len(negative)<=5000 and "\0" not in negative, "负面提示词无效")
    w,h = params.get("width"),params.get("height")
    require(all(type(n) is int and 256<=n<=2048 and n%16==0 for n in (w,h)) and w*h<=2400000,
            "MOSS-Image 宽高须为 256–2048 的 16 倍数，画布最多 240 万像素")
    steps = params.get("steps",50)
    cfg = params.get("guidance",3.0)
    require(type(steps) is int and 2<=steps<=80 and type(seed) is int and 0<=seed<2**31,
            "请检查 MOSS-Image 步数和种子")
    require(type(cfg) in (int,float) and math.isfinite(cfg) and 1<=cfg<=20, "MOSS-Image 引导强度须为 1–20")
    require(cfg>1 or not negative.strip(), "使用负面提示词时请将 CFG 设为大于 1")
    if remote:
        return dict(mode="image",backend="moss_cuda",image_engine="moss",model=CUDA["repo"],image_label=CUDA_LABEL,
                    width=w,height=h,prompt=prompt.strip(),negative_prompt=negative.strip(),seed=seed,steps=steps,
                    guidance=cfg,low_ram=True,compute_precision="bfloat16")
    check_files(folder)
    require(PY.is_file(),"缺少 MOSS-Image MLX 环境，请运行 setup_moss.sh")
    return dict(mode="image", backend="moss_mlx", image_engine="moss", model=str(folder),
                image_label=LABEL, width=w, height=h, prompt=prompt.strip(), negative_prompt=negative.strip(),
                seed=seed, steps=steps, guidance=cfg, quantize=8, low_ram=True)


def render(spec, dest):
    from image_models import memory_report
    from resource_guard import Budget
    g.room(dest, 3*g.GIB)
    folder = Path(spec["model"])
    with g.model_lock(), tempfile.TemporaryDirectory(dir=dest,prefix=".moss-") as tmp:
        g.say("STAGE MOSS-Image · 校验本地权重")
        verify_manifest(MODEL,folder)
        g.check_stop()
        request = Path(tmp)/"request.json"
        request.write_text(json.dumps({k:spec[k] for k in ("prompt","negative_prompt","width","height",
                                                           "steps","guidance","seed")}),encoding="utf-8")
        out = Path(tmp)/"image.png"
        g.say("STAGE MOSS-Image · MLX 8-bit · 加载文本编码器")
        budget = Budget(g.ROOT,report=memory_report,image=True)
        g.run([PY,"-IBu",WORKER,folder,request,out],
              {"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
               "TOKENIZERS_PARALLELISM":"false"},budget,live_progress=True)
        g.check_stop()
        require(out.is_file() and not out.is_symlink(),"MOSS-Image 未生成图片")
        with out.open("rb") as f:
            header=f.read(24)
        require(len(header)==24 and header[:8]==b"\x89PNG\r\n\x1a\n" and
                struct.unpack(">II",header[16:])==(spec["width"],spec["height"]),"MOSS-Image 输出尺寸或格式无效")
        os.replace(out,dest/"image.png")
        g.say("PROGRESS 图片已保存 1/1")
