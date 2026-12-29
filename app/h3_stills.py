"""Standalone Metal still-image jobs. Leave the Qwen setup untouched."""
from pathlib import Path
import tempfile
import math
import json
import struct
import re
import model_paths as mp
import image_models as im
import pipeline as g
from pipeline import require

def _stats(path, rows, meta):
    """Convert the 48 ComfyUI VAE normalization values to the native format."""
    reason="H3 Image VAE 缺少有效的 24 通道均值和标准差"
    result={}
    with path.open("rb") as f:
        offset=8+struct.unpack("<Q",f.read(8))[0]
        for key in ("latents_mean","latents_std"):
            if key in rows:
                row=rows[key]
                kind={"F16":"e","F32":"f","BF16":"H"}.get(row["dtype"])
                a,b=row["data_offsets"]
                require(kind and row["shape"]==[24] and b-a==24*struct.calcsize(kind),reason)
                f.seek(offset+a)
                vals=struct.unpack("<24"+kind,f.read(b-a))
                if kind=="H":
                    vals=[struct.unpack("<f",struct.pack("<I",n<<16))[0] for n in vals]
            else:
                config=json.loads(meta.get("minimax_h3_image_vae",meta.get("config","{}")))
                vals=config.get(key)
            require(isinstance(vals,(tuple,list)) and len(vals)==24 and
                    all(type(n) in (float,int) and math.isfinite(n) and
                        (key=="latents_mean" or n>0) for n in vals),reason)
            result[key]=vals
    return result


def _component(root,part):
    base=root/part
    choices=[]
    require(base.is_dir() and not base.is_symlink(),"请选择 ComfyUI 的 models 目录")
    for i,p in enumerate(base.rglob("*.safetensors")):
        require(i<4096,"模型目录过大，请选择较小的子目录")
        if (re.search(r"h3[_ -]?(?:image|t2i)",p.name,re.I)
            and p.resolve()==p and p.is_file()):
            choices.append(p)
    require(len(choices)==1,"ComfyUI 目录需要一份 H3 Image 主模型和一份同系列图片 VAE")
    return choices[0]


def comfy_parts(root):
    """Map an unambiguous local pair without touching ComfyUI's files."""
    dit=_component(root,"diffusion_models")
    vae=_component(root,"vae")
    reason="H3 Image 权重格式不匹配"
    try:
        rows,_=mp.safe_header(dit)
        require({"video_patch_proj.weight","final_layer.video_out.weight"}<=rows.keys()
                and "audio_patch_proj.weight" not in rows,reason)
        rows,meta=mp.safe_header(vae)
        embed=rows["decoder.x_embedder.weight"]["shape"]
        require(len(embed)==2 and embed[1]==24 and
                rows["decoder.proj_out.weight"]["shape"]==[768,embed[0]] and
                "decoder.transformer_blocks.0.ff.w2.weight" in rows,reason)
        return dit,vae,_stats(vae,rows,meta)
    except (KeyError,IndexError,TypeError,OverflowError,AttributeError,struct.error,json.JSONDecodeError) as exc:
        raise ValueError(reason) from exc


def _prepare(base,work,clip):
    if (base/"transformer").is_dir():
        for key in ("transformer","vae"):
            (work/key).symlink_to(base/key,target_is_directory=True)
    else:
        dit,vae,stats=comfy_parts(base)
        for key,source in (("transformer",dit),("vae",vae)):
            (work/key).mkdir()
            (work/key/"model.safetensors").symlink_to(source)
        (work/"vae/config.json").write_text(json.dumps(stats))
    tokenizer=base/"tokenizer"
    if not tokenizer.is_dir():tokenizer=mp.FL_BASE/"tokenizer"
    require(tokenizer.is_dir(),"缺少 tokenizer")
    (work/"tokenizer").symlink_to(tokenizer,target_is_directory=True)
    if (base/"text_encoder").is_dir():
        (work/"text_encoder").symlink_to(base/"text_encoder",target_is_directory=True)
    else:
        encoder=Path(g.local(clip))
        (work/"text_encoder").mkdir()
        (work/"text_encoder"/("model"+encoder.suffix.lower())).symlink_to(encoder)


def resolve(cfg, params, seed, media, *, remote=False):
    path = mp.path(cfg, "h3image")
    if not remote or "h3image" in cfg:mp.inspect("h3image", path)
    w,h=params.get("width"),params.get("height")
    require(all(type(n) is int and 256<=n<=2048 and n%32==0 for n in (w,h)) and w*h<=2400000,
            "H3 Image 画布需要 256–2048 像素、32 的倍数，最多 240 万像素")
    text=params["prompt"].strip()
    require(0<len(text)<=5000 and "\x00" not in text, "请检查提示词")
    inputs=params.get("sources",[])
    require(isinstance(inputs,list) and len(inputs)<=10, "H3 Image 最多支持 10 张参考图")
    refs=[media(n) for n in inputs]
    require(all(Path(s).suffix.lower() in (".jpg",".jpeg",".webp",".png") for s in refs),"请选图片")
    strength=None
    if params.get("image_strength") is not None:
        strength=params["image_strength"]
        require(len(refs)==1 and type(strength) in (int,float) and .05<=strength<=1,"图生图需要一张底图，重绘强度为 0.05–1")
    require(params.get("steps",6)==6, "H3 Image 采用 6 步时间表")
    return dict(mode="image", backend="h3_image", model=str(path), width=w,height=h,seed=seed,
                prompt=text, images=refs, image_strength=strength, steps=6, image_engine="h3",
                composite=im.manual_mask(params,refs,media),
                clip=str(mp.path(cfg,"clip")) if not (path/"text_encoder").is_dir() else str(path/"text_encoder"))

def render(s, dest):
    from resource_guard import Budget
    g.room(dest, 12*g.GIB)
    base=Path(s["model"])
    helper=g.BIN.with_name("StargateMedia")
    with g.model_lock(), tempfile.TemporaryDirectory(dir=dest) as folder:
        work=Path(folder)
        prepared=im.prepare_mask(s,work)
        _prepare(base,work,s["clip"])
        g.say("STAGE MiniMax H3 Image · Metal · "+("最多 6 步" if s.get("image_strength") is not None else "6 步"))
        output=work/"output.png"
        g.run([helper,"image",work,output,s["prompt"],str(s["width"]),str(s["height"]),str(s["seed"]),
               str(s["image_strength"] or "edit"),helper.parent.parent/"Resources",*s["images"]],
              budget=Budget(g.ROOT,report=im.memory_report,image=True))
        g.check_stop()
        require(output.is_file() and output.stat().st_size, "图片生成失败")
        im.composite_mask(output,s,prepared).rename(dest/"image.png")
        g.say("RESULT "+str(dest/"image.png"))
