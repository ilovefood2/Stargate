"""Project-local model choices. No model files are written or copied."""
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import pipeline as g
import image_models as images
from pipeline import ROOT, MODELS, require

RT = g.RUNTIME
WEIGHTS = RT/"weights"
CONFIG = RT/"model-paths.json"
FL_BASE = MODELS/"FL2VA"
VIG = "viggle_remake_swap_comfyui.safetensors"
RELAY = "relayvsr_x2_lightx2v_int8_convrot.safetensors"
DEC = "relayvsr_flash_vae_x2_fp32.safetensors"
T4 = "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"
T8 = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
DEFAULTS = {
    "image": images.STOCK,
    "fl2va": FL_BASE/"transformer/model.gguf",
    "ref2va": MODELS/"Ref2VA/transformer/model.safetensors",
    "clip": FL_BASE/"text_encoder/model.gguf",
    "video": FL_BASE/"video_vae/source/model.safetensors",
    "audio": FL_BASE/"audio_vae/model.safetensors",
    "turbo4": WEIGHTS/T4, "turbo8": WEIGHTS/T8,
    "viggle": WEIGHTS/VIG, "relay": WEIGHTS/RELAY, "decoder": WEIGHTS/DEC,
}
MAIN = ("fl2va", "ref2va")
REF4 = "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
REF8 = "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors"
PIKA = "pika_h3_flex_ref2va_v1_bf16.safetensors"
REMIX = "FeiHou_MiniMax-H3_Remix_Animate_v2_pruned.safetensors"
from video_models import DEFAULTS as VIDEO_MODELS
PRECISIONS={
    "h3_ref_bf16":"minimax_h3_ref2va_pruned_bf16.safetensors",
    "h3_clip_bf16":"qwen3vl_32b_minimax_h3_bf16.safetensors",
    "sulphur_fl_bf16":"sulphur3_bf16.safetensors",
    "sulphur_ref_bf16":"sulphur3_ref2va_bf16.safetensors",
}
OPTIONAL = {"magi2":Path(os.environ.get("STARGATE_MAGI_MODELS","/Volumes/Data/models/MAGI-2")).expanduser().resolve(),
            **{slot:WEIGHTS/name for slot,name in PRECISIONS.items()},**VIDEO_MODELS,"moss":Path("/Volumes/Data/models/MOSS-Image-SFT-MLX-8bit"),"ref4": WEIGHTS/REF4, "ref8": WEIGHTS/REF8, "pika": WEIGHTS/PIKA,
            "remix": WEIGHTS/REMIX, "h3image": MODELS/"H3-Image",
            "depth": MODELS/"Depth-Anything-V2-Large",
            "control": WEIGHTS/"minimax_h3_fun_controlnet_union_2.0.safetensors",
            "seedvr2": MODELS/"SeedVR2", "swiftvr": MODELS/"SwiftVR",
            "latent2x": WEIGHTS/"minimax_h3_latent_upscaler_bf16.safetensors"}
VR_FOLDERS={"seedvr2":("config.json","transformer.safetensors","vae.safetensors","pos_emb.safetensors"),
            "swiftvr":("transformer/config.json","transformer/diffusion_pytorch_model.safetensors",
                       "reae.safetensors","prompt_embedding.safetensors")}
ACCEL = {T4:"turbo4", T8:"turbo8", REF4:"ref4", REF8:"ref8", PIKA:"pika"}


def is_extra_lora(name):
    """Only standalone adapters may be layered over an accelerator."""
    return not re.search(r"pika|turbo|pi[_-]?h3|viggle|[0-9]+[_ -]?step", name, re.I)


def slots():
    return {**DEFAULTS, **OPTIONAL}


def read():
    if not CONFIG.exists():
        return {}
    try:
        require(not CONFIG.is_symlink() and CONFIG.stat().st_size < 131072, "无效的模型配置文件")
        cfg = json.loads(CONFIG.read_text())
        require(cfg["version"] == 1 and isinstance(cfg["slots"], dict), "模型配置版本不匹配")
        for k, v in cfg["slots"].items():
            require((k in slots() or k=="models") and Path(v["path"]).is_absolute() and type(v["flash"]) is bool,
                    "模型配置包含无效路径")
        return cfg["slots"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("无法读取模型路径设置，请在模型路径中恢复默认。") from exc


def path(cfg, slot):
    return Path(cfg[slot]["path"]) if slot in cfg else slots()[slot]


def custom_id(slot, item):
    # Stable even for two files with the same basename on different volumes.
    token = hashlib.sha256(os.fsencode(item["path"])).hexdigest()[:16]
    return "stargate_"+slot+("_hyperflow_" if item["flash"] else "_")+token+Path(item["path"]).suffix.lower()


def safe_header(p, *, mlx=False):
    with p.open("rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        require(2 < n <= 16*1024**2, "无效的 Safetensors 文件头")
        rows = json.loads(f.read(n))
    require(isinstance(rows,dict), "无效的 Safetensors 文件头")
    meta = rows.pop("__metadata__", {})
    # The MLX SeedVR2 export serializes absent metadata as JSON null.
    if mlx and meta is None:meta={}
    end = p.stat().st_size - 8 - n
    require(isinstance(meta,dict) and end > 0 and rows, "无效的 Safetensors 文件头")
    previous = 0
    for a,b in sorted(x["data_offsets"] for x in rows.values()):
        require(type(a) is int and type(b) is int and previous==a<=b<=end,
                "文件不完整，请检查权重大小")
        previous = b
    require(previous == end,
            "文件不完整，请检查权重大小")
    return rows, meta


def fusion_base_matches(path, expected):
    # The adapter was projected onto a specific 8-dimensional time table.
    # A different Ref2VA checkpoint can have the same shape but a different basis.
    rows,_=safe_header(path)
    table=rows.get("adaln_t_table",{})
    if table.get("dtype")!="F32" or table.get("shape")!=[1025,8]:return False
    a,b=table["data_offsets"]
    if b-a!=1025*8*4:return False
    with path.open("rb") as f:
        header_size=int.from_bytes(f.read(8),"little")
        f.seek(8+header_size+a)
        return hashlib.sha256(f.read(b-a)).hexdigest()==expected


def _int8_encoder(rows):
    """Match the aliases and dimensions accepted by h3_text_encoder and h3_vision_encoder."""
    reason = "需要 H3 的 50 层 Qwen3-VL 32B INT8 编码器和完整视觉模块"
    base = next((s for s in ("model.","model.language_model.","language_model.model.")
                 if s+"embed_tokens.weight" in rows), None)
    vision = next((s for s in ("visual.","model.visual.","vision_tower.")
                   if s+"patch_embed.proj.bias" in rows), None)
    require(base and vision and "text_connector.proj.weight" not in rows, reason)
    embed = rows[base+"embed_tokens.weight"]
    require(embed["shape"]==[151936,5120] and embed["dtype"] in ("BF16","F16","F32"), reason)
    for i in range(50):
        prefix = base+f"layers.{i}."
        require(rows.get(prefix+"self_attn.q_proj.weight",{}).get("shape")==[8192,5120] and
                all(prefix+part+".weight" in rows for part in (
                    "input_layernorm","post_attention_layernorm","self_attn.k_proj","self_attn.v_proj",
                    "self_attn.q_norm","self_attn.k_norm","self_attn.o_proj","mlp.gate_proj",
                    "mlp.up_proj","mlp.down_proj")), reason)
    require(vision+"patch_embed.proj.weight" in rows and
            rows.get(vision+"merger.linear_fc2.weight",{}).get("shape",[0])[0]==5120 and
            all(vision+f"blocks.{i}.norm1.weight" in rows for i in range(27)), reason)
    require(any(t["dtype"]=="I8" for t in rows.values()),reason)
    for key, t in rows.items():
        require(t["dtype"] in ("I8","U8","F32","BF16","F16"),reason)
        if t["dtype"]!="I8":
            continue
        dims=t["shape"]
        scale=rows.get(key+"_scale",{})
        quant=rows.get(key[:-6]+"comfy_quant",{})
        require(key.endswith(".weight") and len(dims)==2 and
                math.prod(dims)==t["data_offsets"][1]-t["data_offsets"][0] and
                scale.get("dtype")=="F32" and math.prod(scale["shape"]) in (1,dims[0]) and
                quant.get("dtype")=="U8" and 0<math.prod(quant["shape"])<1024,reason)


def renderer():
    return g.BIN if g.BIN.is_file() else ROOT/"Stargate.app/Contents/MacOS/StargateRender"


@functools.lru_cache(maxsize=320)
def _inspect(slot, p, fingerprint):
    if slot=="clip" and p.suffix.lower()==".safetensors":
        _int8_encoder(safe_header(p)[0])
        return False
    if slot=="remix":
        require(re.search("remix.*animate[_ -]?v2",p.name,re.I) and not inspect("ref2va",p),
                "需要 Remix Animate v2 INT8")
        return False
    if slot in MAIN or slot == "clip":
        exe = renderer()
        r = subprocess.run([exe,"describe",p],capture_output=True,env=g.CLEAN,timeout=15)
        require(r.returncode == 0, "无法读取，请使用完整的 H3 GGUF 或 ComfyUI INT8 权重")
        d = json.loads(r.stdout)
        if slot == "clip":
            require(d["encoder"] and d["layers"] >= 50 and d["vision"], "需要含视觉模块的 H3 Qwen3-VL GGUF 编码器")
            return False
        require(d["dit"] and not d["image"], "请选择 MiniMax-H3 视频主模型，不能使用编码器或图片模型")
        flash = bool(d["flash"])
        expected = (47 if slot == "fl2va" else 49) if flash else 50
        require(d["blocks"] == expected, "模型层数与 "+slot.upper()+" 不符")
        # The two non-Flash checkpoints may have identical tensor shapes.
        names = p.name.lower() if p.stem.lower() != "model" else "/".join(p.parts[-3:]).lower()
        other = "ref2va" if slot == "fl2va" else "fl2va"
        require(d["both"] or other not in names or slot in names,
                "路径标出了 "+other.upper()+"，请检查所选模型类型")
        return flash
    rows, meta = safe_header(p)
    if slot in ("audio", "video"):
        require("minimax_h3_"+slot+"_vae" in meta and
                all(rows.get(k,{}).get("shape")==[24 if slot=="video" else 32]
                    for k in ("latents_mean","latents_std")),
                "需要 MiniMax-H3 "+("视频" if slot=="video" else "音频")+" VAE")
    elif slot == "decoder":
        require(meta.get("format","").startswith("relayvsr-flash-x2"), "需要 RelayVSR Flash 2× 解码器")
    elif slot == "relay":
        config = json.loads(meta.get("config","{}"))
        require("patch_embedding.weight" in rows and "blocks.0.cross_attn.k.weight" in rows
                and config.get("in_channels")==48 and "lq_proj_hidden_dim1" in config,
                "需要 RelayVSR 2× 模型")
    elif slot=="control":
        reason="需要 MiniMax-H3 Fun ControlNet Union 2.0 权重"
        require(rows.get("control_proj_in.weight",{}).get("shape")==[5376,196] and
                "control_blocks.0.before_proj.weight" in rows and
                all(f"control_blocks.{i}.{part}.weight" in rows for i in range(10)
                    for part in ("adaln_proj.linear","after_proj","attn.qkv_proj","attn.q_norm","mlp.fc1"))
                and "control_blocks.10.after_proj.weight" not in rows,reason)
        places=json.loads(meta.get("control_blocks_places","[0,5,10,15,20,25,30,35,40,45]"))
        require(isinstance(places,list) and len(places)==10 and places[0]==0
                and all(type(n) is int and 0<=n<50 for n in places)
                and sorted(set(places))==places,reason)
    elif slot=="latent2x":
        expected={"conv_in.weight":[512,24,3,3,3],"conv_out.weight":[24,512,3,3,3],
                  "conv_in.bias":[512],"conv_out.bias":[24],
                  "norm_out.weight":[512],"norm_out.bias":[512],
                  "embed.0.weight":[64,1],"embed.0.bias":[64],
                  "embed.2.weight":[64,64],"embed.2.bias":[64]}
        require(all(rows.get(k,{}).get("shape")==v for k,v in expected.items()) and
                all(any(f"{side}_blocks.0.{part}.weight" in rows
                        for part in ("dwconv","in_layers.0")) for side in ("in","out")) and
                all(t["dtype"] in ("F32","BF16","F16") and
                    math.prod(t["shape"])*(4 if t["dtype"]=="F32" else 2)==
                    t["data_offsets"][1]-t["data_offsets"][0] for t in rows.values()),
                "需要 24 通道 MiniMax-H3 LatentResizer3D 权重")
    elif slot=="extra":
        require(is_extra_lora(p.name),"需要非加速型 H3 LoRA")
        r=subprocess.run([renderer(),"inspect",p],capture_output=True,env=g.CLEAN,timeout=15)
        require(r.returncode==0 and b" 0 ignored " in r.stdout,"此 LoRA 无法完整映射到 H3")
    else:
        require("diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight" in rows,
                "需要 ComfyUI 格式的 H3 LoRA")
        if slot=="pika":
            require("pika" in p.name.lower() and len(rows)==416 and
                    all(v["dtype"]=="BF16" and (384 if ".attn.qkv_proj." in k else 128)
                        in v["shape"] for k,v in rows.items()),"需要 Pika H3 Flex Ref2VA BF16")
        elif slot.startswith(("turbo","ref")):
            steps = re.search(r"(\d+)[_ -]?step", p.name.lower())
            require(steps and steps[1] == slot[-1], "LoRA 步数与此项不一致")
            require(("ref2v" in p.name.lower())==slot.startswith("ref") and
                    "turbo" in p.name.lower() and any("token_refiner" in key for key in rows),
                    "需要对应的 FL2V 或 Ref2V Turbo LoRA")
        else:
            require("turbo" not in p.name.lower() and not any("token_refiner" in key for key in rows),
                    "需要 Viggle Remake 换人 LoRA")
    return False


def h3_folder(p,verify=False):
    reason="请选择包含 transformer、vae 和 vae/config.json 的 H3-Image 目录"
    require(p.is_dir(),reason)
    if (p/"diffusion_models").is_dir() and not (p/"transformer").is_dir():
        import h3_stills
        dit,vae,_=h3_stills.comfy_parts(p)
        return dit.stat().st_size+vae.stat().st_size
    require((p/"vae/config.json").is_file(),reason)
    files=[]
    for part in ("transformer","vae"):
        entries=list((p/part).glob("*.safetensors"))
        require(entries and all(f.is_file() and f.stat().st_size>0 for f in entries),reason)
        files.extend(entries)
    if verify:
        try:
            keys={part:set() for part in ("transformer","vae")}
            for f in files:keys[f.parent.name].update(safe_header(f)[0])
            require({"video_patch_proj.weight","final_layer.video_out.weight"}<=keys["transformer"]
                    and not "audio_patch_proj.weight" in keys["transformer"] and
                    {"decoder.x_embedder.weight","decoder.proj_out.weight"}<=keys["vae"],reason)
            meta=p/"vae/config.json"
            require(meta.stat().st_size<1048576,reason)
            cfg=json.loads(meta.read_text())
            for k in ("latents_mean","latents_std"):
                require(isinstance(cfg[k],list) and len(cfg[k])==24 and
                        all(type(n) in (int,float) and math.isfinite(n) and
                            (k=="latents_mean" or n>0) for n in cfg[k]),reason)
        except (KeyError,IndexError,AttributeError,TypeError,ValueError,OverflowError,struct.error) as exc:
            raise ValueError(reason) from exc
    return sum(f.stat().st_size for f in files)


def vr_folder(slot,p,verify=False):
    files=VR_FOLDERS[slot]
    reason="需要完整的 "+("SeedVR2-3B-MLX" if slot=="seedvr2" else "SwiftVR")+" 模型目录"
    require(p.is_dir() and all((p/f).is_file() and (p/f).stat().st_size>0 for f in files),reason)
    if verify:
        try:
            config=p/files[0]
            require(config.stat().st_size<1048576 and isinstance(json.loads(config.read_text()),dict),reason)
            for weight in files[1:]:
                safe_header(p/weight,mlx=slot=="seedvr2")
        except (KeyError,IndexError,AttributeError,TypeError,ValueError,struct.error) as exc:
            raise ValueError(reason) from exc
    return sum((p/f).stat().st_size for f in files)


def depth_folder(p):
    reason="请选择包含 config.json 和 model.safetensors 的 Depth Anything V2 目录"
    config=p/"config.json"
    weights=p/"model.safetensors"
    try:
        require(config.is_file() and config.stat().st_size<=1048576 and weights.is_file(),reason)
        data=json.loads(config.read_text(encoding="utf8"))
        require(data.get("model_type")=="depth_anything" and data.get("patch_size",14)==14
                and data.get("depth_estimation_type","relative")=="relative",reason)
        rows,_=safe_header(weights)
        require("head.conv3.weight" in rows and any(k.startswith("backbone.") for k in rows)
                and any(k.startswith("neck.") for k in rows),reason)
        return weights.stat().st_size+config.stat().st_size
    except (KeyError,AttributeError,TypeError,ValueError,struct.error,OSError,RecursionError) as exc:
        raise ValueError(reason) from exc


@functools.lru_cache(maxsize=10)
def _verified_precision(path,stamp,digest):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while block:=f.read(8<<20):
            g.check_stop()
            h.update(block)
    return h.hexdigest()==digest and precision_stamp(path)==stamp

def precision_stamp(path):
    info=path.stat()
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns

def precision_file(slot,path,verify=False):
    from colab_workbench import CATALOG
    key=PRECISIONS[slot]
    row=CATALOG[key]
    require(path.is_file() and path.stat().st_size==row["size"],f"缺少固定版本 {key} · {path}")
    if verify:
        require(_verified_precision(path,precision_stamp(path),row["sha256"]),f"权重校验失败 · {key}")
    return path

def inspect(slot, p):
    if slot=="magi2":
        require(p.is_dir() and (p/"diffusion_models").is_dir(),"请选择含 diffusion_models 的 MAGI-2 根目录")
        return False
    if slot in PRECISIONS:
        precision_file(slot,p,True)
        return False
    if slot=="moss":
        import moss_image
        moss_image.check_files(p)
        return False
    if slot in VIDEO_MODELS and slot!="sulphur3":
        import video_models as v
        amount,verified=v.snapshot_state(slot,p)
        require(amount==v.total(v.MODELS[slot]),"需要完整固定版本 Diffusers 模型目录")
        return False
    if slot=="sulphur3":
        import video_models as v
        v.sulphur_file(p,verify=True)
        return False
    if slot=="depth":
        depth_folder(p)
        return False
    if slot=="dials":
        dial_vector(p)
        return False
    if slot in VR_FOLDERS:
        vr_folder(slot,p,True)
        return False
    if slot=="h3image":
        h3_folder(p,True)
        return False
    if slot=="image":
        images.inspect_folder(p)
        return False
    allowed = (".gguf",".safetensors") if slot in MAIN or slot=="clip" else (".safetensors",)
    require(p.suffix.lower() in allowed, "请选择 "+" 或 ".join(allowed)+" 文件")
    require(p.is_file(), "文件不可用，请检查路径或外置盘是否已连接")
    st = p.stat()
    try:
        return _inspect(slot, p, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, KeyError, AttributeError, struct.error, IndexError, RecursionError, OverflowError) as exc:
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            raise
        raise ValueError("无法验证模型，请检查文件格式、完整性和访问权限") from exc


def describe(cfg):
    items = {}
    for key, default in slots().items():
        p = path(cfg, key)
        try:
            size = p.stat().st_size if p.is_file() else 0
        except OSError:
            size = 0
        items[key] = dict(path=str(p), default=str(default), custom=key in cfg,
                          bytes=size, flash=cfg.get(key,{}).get("flash",False))
    for slot in PRECISIONS:
        try:precision_file(slot,path(cfg,slot))
        except (ValueError,OSError):items[slot]["bytes"]=0
    root=path(cfg,"magi2")
    items["magi2"].update(folder=True,root_ready=(root/"diffusion_models").is_dir())
    items["models"]=dict(path=cfg.get("models",{}).get("path",""),default="",folder=True)
    import video_models as v
    for slot in v.LOCAL_MODELS:
        amount,verified=v.snapshot_state(slot,path(cfg,slot))
        items[slot].update(folder=True,bytes=amount if verified else 0,received=amount,verified=verified,
                           total=v.total(v.MODELS[slot]))
    # The pinned download becomes selectable only after an exact-length file.
    if items["sulphur3"]["bytes"]!=v.SULPHUR_LOCAL["size"]:items["sulphur3"]["bytes"]=0
    for slot in ("relay","decoder"):
        if items[slot]["bytes"]:
            try:inspect(slot,path(cfg,slot))
            except (OSError,ValueError):items[slot]["bytes"]=0
    for slot in VR_FOLDERS:
        items[slot]["folder"]=True
        try:items[slot]["bytes"]=vr_folder(slot,path(cfg,slot),verify=True)
        except (OSError,ValueError):items[slot]["bytes"]=0
    items["models"]["dials"]=list(dial_options(cfg).values())
    items["depth"]["folder"]=True
    try:items["depth"]["bytes"]=depth_folder(path(cfg,"depth"))
    except (OSError,ValueError):items["depth"]["bytes"]=0
    import moss_image
    items["moss"].update(moss_image.info(path(cfg,"moss")))
    items["h3image"]["folder"]=True
    try:items["h3image"]["bytes"]=h3_folder(path(cfg,"h3image"))
    except (OSError,ValueError):pass
    image=path(cfg,"image")
    items["image"].update(images.info(image),label=images.label(image),folder=True,
                          cuda_stock=image.resolve()==images.STOCK.resolve())
    for key,alternate in (("image",images.HERETIC),("clip",images.H3_HERETIC)):
        if alternate.exists():items[key]["heretic"]=str(alternate)
    return items


def save(raw):
    require(isinstance(raw,dict) and set(DEFAULTS)<=set(raw)<=set(slots())|{"models"}, "请检查模型设置的项目")
    # Older clients only send the original slots.
    omitted=(set(OPTIONAL)|{"models"})-raw.keys()
    selected = {k:v for k,v in read().items() if k in omitted} if omitted else {}
    if raw.get("models"):
        import model_scan
        selected["models"]=model_scan.snapshot(raw["models"])
    for slot, default in slots().items():
        if slot not in raw:
            continue
        value = raw[slot]
        require(isinstance(value,str) and len(value)<=4096 and "\0" not in value, "无效的路径")
        if not value or value == str(default):
            continue
        try:
            require(value.startswith(("/","~/")), "请输入绝对路径或使用选择按钮")
            p = Path(value).expanduser().resolve()
            if p == default.resolve():
                continue
            selected[slot] = dict(path=str(p), flash=inspect(slot,p))
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(slot+"|"+str(exc)) from exc
    if not selected and not CONFIG.exists():
        return selected
    require(not CONFIG.is_symlink() and RT.resolve()==RT, "模型设置存储目录无效")
    with tempfile.TemporaryDirectory(dir=RT,prefix=".config-") as scratch:
        temp = Path(scratch)/"settings.json"
        body=json.dumps(dict(version=1,slots=selected), ensure_ascii=False,indent=2)+"\n"
        require(len(body.encode())<131072, "模型目录过大，请选择较小的子目录")
        temp.write_text(body)
        temp.chmod(0o600)
        os.replace(temp,CONFIG)
    return selected


DIAL_NAMES={"diffusion_model.condition_proj.diff_b":"pre",
            "diffusion_model.token_refiner.dials_shift":"post"}


def dial_vector(path):
    """Read one MiniMax H3 steering vector without importing the PyTorch runtime."""
    reason="请选择 MiniMax H3 的 5376 维 Dial 向量"
    try:
        require(path.is_file() and not path.is_symlink() and path.stat().st_size<=262144,reason)
        rows,meta=safe_header(path)
        check=meta.get("model_family","MiniMax H3")
        require(check=="MiniMax H3" and len(rows)==1,reason)
        key,tensor=next(iter(rows.items()))
        require(key in DIAL_NAMES and tensor["shape"]==[5376],reason)
        kind={"BF16":"H","F16":"e","F32":"f"}.get(tensor["dtype"])
        require(kind and tensor["data_offsets"]==[0,5376*struct.calcsize(kind)],reason)
        with path.open("rb") as stream:
            stream.seek(-tensor["data_offsets"][1],2)
            data=stream.read(tensor["data_offsets"][1])
        if kind=="H":
            floats=bytearray(5376*4)
            floats[2::4],floats[3::4]=data[::2],data[1::2]
            data,kind=floats,"f"
        vector=struct.unpack("<5376"+kind,data)
        require(all(math.isfinite(n) for n in vector) and any(vector),reason)
        return DIAL_NAMES[key],vector
    except (TypeError,KeyError,AttributeError,struct.error,IndexError,ValueError,OverflowError,RecursionError) as exc:
        raise ValueError(reason) from exc


def dial_options(cfg):
    """Expose only validated candidates by stable, opaque UI IDs."""
    import model_scan
    choices={}
    def add(path):
        if len(choices)>=256:return
        try:
            if path.resolve()!=path:return
            mode,_=dial_vector(path)
        except (OSError,RuntimeError,ValueError):return
        key=hashlib.sha256(os.fsencode(path)).hexdigest()[:20]
        choices[key]=dict(id=key,label=path.stem,mode=mode,path=str(path))
    for folder in (WEIGHTS/"dials", ROOT/"loras/dials", MODELS/"dials"):
        if folder.is_dir() and not folder.is_symlink():
            for path in sorted(folder.glob("*.safetensors"))[:256]:
                add(path)
    for _,_,path in model_scan.entries(cfg,dials=True):
        add(path)
    return choices
