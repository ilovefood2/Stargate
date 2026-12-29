"""Bounded read-only discovery. Store relative names, never copy or rename weights."""
import hashlib
import os
from pathlib import Path
import re
import struct
import time
import model_paths as mp
from pipeline import require

LIMIT = 256
# These are visibly identified but never offered as usable H3 video weights.
UNSUPPORTED = ("seedvr2_raw", "h3_image")
CATALOG = {"dials", "extra_ref2v", "extra_fl2v", "fl2va", "ref2va", "clip"}
NAMES = {"text_encoder":"clip", "video_vae":"video", "audio_vae":"audio"}


def root_path(raw):
    require(isinstance(raw,str) and 0<len(raw)<=4096 and "\0" not in raw
            and raw.startswith(("/","~/")), "请选择模型文件夹")
    try:
        root = Path(raw).expanduser().resolve(strict=True)
        require(root.is_dir() and root.parent!=root and root!=Path.home(),
                "请选择具体的模型目录")
    except (RuntimeError,OSError) as exc:
        raise ValueError("无法读取模型目录，请检查路径和权限") from exc
    return root


def classify(relative):
    file = relative.name.lower().replace("-","_")
    parts = [p.lower().replace("-","_") for p in relative.parts[:-1]]
    ident = "/".join(parts+[file])
    if "dials" in parts or re.search(r"(^|_)dial(_|\.)",file):
        return "dials"
    if "controlnet" in file or ("model_patches" in parts and ("h3" in file or "minimax" in file)):
        return "control"
    if "seedvr2" in file:
        return "seedvr2_raw"
    if re.search(r"latent_?(upscal|resizer)",ident):
        return "latent2x"
    for key in UNSUPPORTED:
        if key in ident:
            return key
    if "relayvsr" in file:
        return "decoder" if "vae" in file else "relay"
    if "viggle" in file:
        return "viggle"
    if "remix" in file and re.search("animate_?v2",file):
        return "remix"
    if "pika" in file and "ref2v" in file:
        return "pika"
    if "pika" in file or "pi_h3" in file:
        return None
    if "turbo" in file and "remix" not in file:
        m=re.search(r"([48])[_ ]?step",file)
        if m and ("ref2v" in file or "fl2v" in file):
            return ("ref" if "ref2v" in file else "turbo")+m[1]
    if ("loras" in parts or "lora" in file or "motion_transfer" in file
            or "character_swap" in file):
        if "ref2v" in ident or "motion_transfer" in file or "character_swap" in file:
            return "extra_ref2v"
        if "fl2v" in ident:
            return "extra_fl2v"
        return "uncertain" if ("h3" in ident or "minimax" in file) else None
    if "qwen3" in file or any(s in parts for s in ("clip","text_encoders")):
        return "clip"
    for key,target in NAMES.items():
        if key in parts or key in file:
            return target
    if "ref2v" in ident or "remix_hsa" in file:
        return "ref2va"
    if "fl2v" in ident:
        return "fl2va"
    if "vae" in parts and file.endswith(".safetensors"):
        return "vae"
    return "uncertain" if "h3" in file or "minimax" in file else None


def identify(root,relative):
    slot=classify(relative)
    # A directory selected directly may be named dials or contain renamed small vectors.
    if relative.suffix.lower()==".safetensors" and slot in (None,"uncertain") and ".." not in relative.parts:
        path=root/relative
        try:
            if path.resolve()==path and path.is_file() and path.stat().st_size<=262144:
                if root.name.lower()=="dials" or any(key in mp.DIAL_NAMES for key in mp.safe_header(path)[0]):
                    return "dials"
        except (OSError,RuntimeError,ValueError,KeyError,TypeError,AttributeError,struct.error):
            pass
    return slot


def checked(slot, p):
    if slot=="vae":
        _,meta=mp.safe_header(p)
        slot=next((s for s in ("video","audio") if "minimax_h3_"+s+"_vae" in meta), "")
        require(slot, "需要 MiniMax-H3 视频或音频 VAE")
    flash=mp.inspect("extra" if slot.startswith("extra_") else slot,p)
    return slot,flash


def discover(root):
    rows=[]
    incomplete=False
    unreadable=[]
    seen=set()
    count=0
    # A dedicated user action runs this walk. Catalog refreshes use a snapshot.
    start=time.monotonic()
    for directory,children,files in os.walk(root,followlinks=False,onerror=unreadable.append):
        base=Path(directory)
        count+=len(children)+len(files)+1
        if count>50000 or len(rows)>=LIMIT or time.monotonic()-start>18:
            incomplete=True
            break
        children[:]=sorted(n for n in children if not n.startswith(".") and
                           n not in ("__pycache__","node_modules","venv") and
                           not (base/n).is_symlink())
        if len(base.relative_to(root).parts)>12:
            incomplete=True
            children.clear()
            continue
        image={"processor","text_encoder","transformer","vae"}<=set(children)
        h3image=(not image and {"transformer","vae"}<=set(children)
                 and (base/"vae/config.json").is_file() and not (base/"processor").is_dir())
        comfy={"diffusion_models","vae"}<=set(children) and any(
            re.search("h3[_ -]?(image|t2i)",f.name,re.I)
            for f in (base/"diffusion_models").glob("*.safetensors"))
        if h3image:
            children[:]=[c for c in children if c not in ("transformer","vae")]
        h3image=h3image or comfy
        vr=next((key for key,expected in mp.VR_FOLDERS.items() if expected[-1] in files),None)
        if vr:
            children[:]=[c for c in children if c!="transformer"]
            files=[n for n in files if n not in mp.VR_FOLDERS[vr]]
        if image:
            children[:]=[c for c in children if c not in ("processor","text_encoder","transformer","vae")]
        for name in ([""] if image or h3image or vr else [])+sorted(files):
            if len(rows)>=LIMIT or time.monotonic()-start>18:
                incomplete=True
                break
            p=base/name
            rel=p.relative_to(root)
            if name and (name.startswith(".") or p.suffix.lower() not in (".gguf",".safetensors")):
                continue
            slot=identify(root,rel) if name else vr or ("h3image" if h3image else "image")
            if not slot:
                continue
            item={"slot":slot,"relative":str(rel),"path":str(p),"bytes":0,"valid":False}
            try:
                if p.is_symlink() or (name and not p.is_file()):
                    unreadable.append(None)
                    continue
                st=p.stat()
                inode=(st.st_dev,st.st_ino)
                if inode in seen:
                    continue
                seen.add(inode)
                item["bytes"]=st.st_size
                if slot in UNSUPPORTED or slot=="uncertain":
                    item["reason"]="pair" if slot=="h3_image" else "unsupported" if slot in UNSUPPORTED else "uncertain"
                else:
                    slot,flash=checked(slot,p)
                    item.update(slot=slot,valid=True,flash=flash)
                    if slot in mp.VR_FOLDERS:
                        item["bytes"]=mp.vr_folder(slot,p)
                    if slot=="image":
                        item["bytes"]=mp.images.info(p)["bytes"]
                    if slot=="h3image":
                        item["bytes"]=mp.h3_folder(p)
            except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,struct.error) as exc:
                item.update(valid=False,reason="invalid",detail=str(exc)[:200])
            rows.append(item)
    if unreadable and not rows:
        require(os.access(root,os.R_OK|os.X_OK),"无法读取模型目录，请检查路径和权限")
    return dict(root=str(root),items=rows,truncated=incomplete,skipped=len(unreadable))


def snapshot(raw):
    root=root_path(raw)
    result=discover(root)
    require(any(x["valid"] for x in result["items"]), "models|未找到可用的模型，请检查目录或清空目录设置")
    return dict(path=str(root),flash=False,files=[x["relative"] for x in result["items"]
                                                if x["valid"] and x["slot"] in CATALOG])


def entries(cfg,dials=False):
    """Revalidate snapshot files at load, including replacements on external drives."""
    library=cfg.get("models")
    if not library:
        return
    root=Path(library["path"])
    choices=library.get("files",[])
    if not isinstance(choices,list) or len(choices)>LIMIT:
        return
    for name in choices:
        if not isinstance(name,str) or not name or "\0" in name:
            continue
        rel=Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            continue
        slot=identify(root,rel)
        if slot not in CATALOG or (slot=="dials")!=dials:
            continue
        p=root/rel
        try:
            if p.resolve()!=p or not p.is_file():
                continue
            _,flash=checked(slot,p)
        except (OSError,RuntimeError,ValueError):
            continue
        token=hashlib.sha256(os.fsencode(p)).hexdigest()[:16]
        key="library_"+slot+("_hyperflow_" if flash else "_")+token+p.suffix.lower()
        yield slot,key,p


def active():
    cfg=mp.read()
    items=[]
    for slot in mp.slots():
        p=mp.path(cfg,slot)
        item={"slot":slot,"path":str(p),"relative":p.name,"valid":False,"bytes":0}
        try:
            if p.exists():
                item["bytes"]=mp.images.info(p)["bytes"] if slot=="image" else p.stat().st_size
                if slot in mp.VR_FOLDERS:
                    item["bytes"]=mp.vr_folder(slot,p)
                if slot=="h3image":
                    item["bytes"]=mp.h3_folder(p)
                _,flash=checked(slot,p)
                item.update(valid=True,flash=flash)
            else:
                item["reason"]="missing"
        except (ValueError,OSError) as exc:
            item.update(valid=False,reason="invalid",detail=str(exc)[:200])
        items.append(item)
    valid={i["slot"] for i in items if i["valid"]}
    if (mp.FL_BASE/"tokenizer/tokenizer.json").is_file():
        valid.add("tokenizer")
    shared=["fl2va","clip","video","audio","tokenizer"]
    plans={"fl":shared,"ref":shared+["ref2va"],"remix":shared+["remix","pika"],
           "viggle":["ref2va","clip","video","audio","viggle"],"relay":["relay","decoder"],"image":["image"],
           "h3image":["h3image"],"control":shared+["control"],
           "seedvr2":["seedvr2"],"swiftvr":["swiftvr"],"latent2x":["latent2x","video","audio"]}
    missing={mode:[k for k in need if k not in valid] for mode,need in plans.items()}
    if "h3image" in valid:
        for key,folder in (("clip","text_encoder"),("tokenizer","tokenizer")):
            if key not in valid and not (mp.path(cfg,"h3image")/folder).is_dir():
                missing["h3image"].append(key)
    if "ref2va" in valid and (mp.path(cfg,"ref2va").suffix.lower()!=".safetensors"
                              or cfg.get("ref2va",{}).get("flash")):
        missing["viggle"].append("Ref2VA INT8")
    return dict(items=items, missing=missing)


def scan(data):
    require(isinstance(data,dict) and isinstance(data.get("path"),str),"请选择模型文件夹")
    return discover(root_path(data["path"])) if data["path"] else active()
