"""Offline Qwen-Image 2.1 for Apple Silicon. Only data files come from the model folder."""
from pathlib import Path
import functools
import json
import os
import re
import struct
import tempfile

import pipeline as g
from pipeline import ROOT, require, GIB, HISTORY

RUNTIME = g.RUNTIME
HERETIC = RUNTIME/"image-models/Qwen-Image-2.1-Heretic-mlx-4bit"
H3_HERETIC = RUNTIME/"encoders/Qwen3-VL-32B-Ultra-Heretic-H3-IQ2_XXS-vision.gguf"
MFLUX = Path.home()/".local/share/uv/tools/mflux/bin"
ENTRY = MFLUX/"mflux-generate-qwen-2.1-edit"
STOCK = Path.home()/".cache/huggingface/hub/models--Qwen--Qwen-Image-2.1/snapshots/d26bb61231c349cf6b7896fa83353113880e1ba3"
if not STOCK.is_dir():
    STOCK=next((p.parent for p in sorted(STOCK.parent.glob("*/model_index.json"))),STOCK)

def json_file(p):
    require(p.is_file() and 0 < p.stat().st_size <= 4*1024**2, "缺少或无法读取 "+p.parent.name+"/"+p.name)
    return json.loads(p.read_text(encoding="utf-8"))

@functools.lru_cache(maxsize=96)
def weight_header(p,fingerprint):
    expected=fingerprint[2]
    with p.open("rb") as f:
        n=struct.unpack("<Q",f.read(8))[0]
        require(4<=n<=16*1024**2, "无效的图片权重")
        rows=json.loads(f.read(n))
    meta=rows.pop("__metadata__",{})
    require(rows and max(r["data_offsets"][1] for r in rows.values())+8+n==expected,"图片权重文件不完整")
    return frozenset(rows),meta.get("quantization_level")

def inspect_folder(root):
    try:
        require(root.is_dir(),"请选择完整的 Qwen-Image 2.1 文件夹")
        for name in ("tokenizer.json","tokenizer_config.json","preprocessor_config.json"):
            require((root/"processor"/name).is_file(),"图片模型缺少 processor/"+name)
        tr=json_file(root/"transformer/config.json")
        vae=json_file(root/"vae/config.json")
        te=json_file(root/"text_encoder/config.json")
        require(tr.get("_class_name")=="QwenImage21Transformer2DModel" and tr.get("context_in_dim")==4096
                and vae.get("_class_name")=="AutoencoderKLQwenImage21" and te.get("model_type")=="qwen3_vl"
                and te["text_config"]["hidden_size"]==4096 and te["text_config"]["num_hidden_layers"]==36,
                "需要 Qwen-Image 2.1 和它的 8B 编码器")
        total=0
        bits=set()
        for part in ("text_encoder","transformer","vae"):
            sub=root/part
            files={p.name:p for p in sub.glob("*.safetensors")}
            indexes=list(sub.glob("*.safetensors.index.json"))
            require(1<=len(files)<=64 and len(indexes)<=1,"请检查图片模型分片 "+part)
            index=json_file(indexes[0])["weight_map"] if indexes else None
            require((index and set(index.values())==set(files)) or (not indexes and len(files)==1),
                    "图片模型分片缺失或混用 "+part)
            for name,p in files.items():
                st=p.stat()
                keys,q=weight_header(p,(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns))
                if index:require({k for k,v in index.items() if v==name}<=keys,"权重和索引不匹配 "+name)
                if part!="vae" and q is not None:bits.add(int(q))
                total+=st.st_size
        require(len(bits)<=1 and bits<={4,6,8} and total>5*GIB, "请选择完整的原版或 mflux 格式图片模型")
        return total,next(iter(bits),None)
    except (OSError,KeyError,IndexError,TypeError,AttributeError,struct.error,json.JSONDecodeError) as e:
        raise ValueError("图片模型目录无效，请检查配置、分片和访问权限") from e

def info(folder):
    try:
        size,q=inspect_folder(folder)
        return dict(bytes=size,bits=q,error="")
    except (OSError,ValueError) as exc:
        return dict(bytes=0,bits=None,error=str(exc))

def label(folder):
    if folder==HERETIC:return "Qwen-Image 2.1 · Heretic · MLX 4-bit"
    if folder==STOCK:return "Qwen-Image 2.1 · 原版"
    return folder.name

def resolve(folder,params,seed,media):
    require(ENTRY.is_file() and (MFLUX/"python").is_file(),"图片推理需要本机 mflux")
    _,bits=inspect_folder(folder)
    text=params.get("prompt","").strip()
    require(0<len(text)<=5000 and "\0" not in text,"请输入 1–5000 字的图片提示词")
    w,h,steps=[int(params[x]) for x in ("width","height","steps")]
    require(256<=w<=2048 and 256<=h<=2048 and w%32==h%32==0 and w*h<=2400000,
            "请使用 256–2048 范围内的 32 的倍数，最多 240 万像素")
    require(1<=steps<=80,"图片步数需在 1–80 之间")
    source=params.get("source")
    if source:
        require(str(source).lower().endswith((".jpeg",".jpg",".webp",".png")), "参考图支持 PNG、JPEG 或 WebP")
        source=media(source)
    return dict(mode="image",backend="mlx",model=str(folder),bits=bits,source=source,seed=seed,
                width=w,height=h,steps=steps,prompt=text)

def command(s,txt,out):
    cmd=[MFLUX/"python","-IBu",ENTRY,"--model",s["model"],"--prompt-file",txt,"--seed",str(s["seed"]),
         "--width",str(s["width"]),"--height",str(s["height"]),"--steps",str(s["steps"]),
         "--low-ram","--output",out]
    if not s["bits"]:cmd+=["--quantize","4"]
    if s["source"]:cmd+=["--image-paths",s["source"]]
    return cmd

def render(spec,dest):
    from resource_guard import Budget
    g.room(dest,12*GIB)
    with g.model_lock(),tempfile.TemporaryDirectory(dir=dest,prefix=".image-") as scratch:
        txt=Path(scratch)/"prompt.txt"
        out=Path(scratch)/"image.png"
        txt.write_text(spec["prompt"],encoding="utf-8")
        g.say("STAGE MLX · 载入 "+label(Path(spec["model"])))
        budget=Budget(ROOT)
        g.run(command(spec,txt,out),{"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
              "TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1","MFLUX_QWEN21_W8A8":""},budget)
        g.check_stop()
        require(out.is_file() and not out.is_symlink(),"图片生成未完成，未产生 PNG 文件")
        with out.open("rb") as fp:
            header=fp.read(24)
            require(header[:8]==b"\x89PNG\r\n\x1a\n" and struct.unpack(">II",header[16:])==(spec["width"],spec["height"]),
                    "输出的图片格式或尺寸不符")
        os.replace(out,dest/"image.png")
        g.say("PROGRESS 图片已保存 1/1")

def image_file(name):
    require(isinstance(name,str) and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.png",name),"图片名无效")
    folder=HISTORY/name[:-4]
    p=folder/"image.png"
    require(not folder.is_symlink() and not p.is_symlink() and p.is_file() and p.resolve().parent==folder,
            "图片文件不可用")
    return p

def gallery():
    photos=[]
    for p in sorted(HISTORY.glob("*/image.png"),reverse=True):
        try:
            name=p.parent.name+".png"
            image_file(name)
            meta=p.with_name("job.json")
            if meta.is_symlink():continue
            data=json_file(meta)
            if data.get("mode")!="image":continue
            photos.append(dict(name=name,**{k:data.get(k) for k in ("width","height","seed","steps","prompt","image_label")}))
        except (OSError,ValueError,KeyError,AttributeError):continue
    return photos
