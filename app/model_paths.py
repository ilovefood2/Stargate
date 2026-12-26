"""Project-local model choices. No model files are written or copied."""
import functools
import hashlib
import json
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


def read():
    if not CONFIG.exists():
        return {}
    try:
        require(not CONFIG.is_symlink() and CONFIG.stat().st_size < 131072, "无效的模型配置文件")
        cfg = json.loads(CONFIG.read_text())
        require(cfg["version"] == 1 and isinstance(cfg["slots"], dict), "模型配置版本不匹配")
        for k, v in cfg["slots"].items():
            require(k in DEFAULTS and Path(v["path"]).is_absolute() and type(v["flash"]) is bool,
                    "模型配置包含无效路径")
        return cfg["slots"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("无法读取模型路径设置，请在模型路径中恢复默认。") from exc


def path(cfg, slot):
    return Path(cfg[slot]["path"]) if slot in cfg else DEFAULTS[slot]


def custom_id(slot, item):
    # Stable even for two files with the same basename on different volumes.
    token = hashlib.sha256(os.fsencode(item["path"])).hexdigest()[:16]
    return "stargate_"+slot+("_hyperflow_" if item["flash"] else "_")+token+Path(item["path"]).suffix.lower()


def safe_header(p):
    with p.open("rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        require(2 < n <= 16*1024**2, "无效的 Safetensors 文件头")
        rows = json.loads(f.read(n))
    meta = rows.pop("__metadata__", {})
    end = p.stat().st_size - 8 - n
    require(end > 0 and rows and max(x["data_offsets"][1] for x in rows.values()) == end,
            "文件不完整，请检查权重大小")
    return rows, meta


@functools.lru_cache(maxsize=64)
def _inspect(slot, p, fingerprint):
    if slot in MAIN or slot == "clip":
        exe = g.BIN if g.BIN.is_file() else ROOT/"Stargate.app/Contents/MacOS/StargateRender"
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
        require("minimax_h3_"+slot+"_vae" in meta,
                "需要 MiniMax-H3 "+("视频" if slot=="video" else "音频")+" VAE")
    elif slot == "decoder":
        require(meta.get("format","").startswith("relayvsr-flash-x2"), "需要 RelayVSR Flash 2× 解码器")
    elif slot == "relay":
        config = json.loads(meta.get("config","{}"))
        require("patch_embedding.weight" in rows and "blocks.0.cross_attn.k.weight" in rows
                and config.get("in_channels")==48 and "lq_proj_hidden_dim1" in config,
                "需要 RelayVSR 2× 模型")
    else:
        require("diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight" in rows,
                "需要 ComfyUI 格式的 H3 LoRA")
        if slot.startswith("turbo"):
            steps = re.search(r"(\d+)step", p.name.lower())
            require(not steps or steps[1] == slot[-1], "LoRA 步数与此项不一致")
            require("ref2v" not in p.name.lower() and "viggle" not in p.name.lower()
                    and any("token_refiner" in key for key in rows), "需要 FL2V Turbo LoRA")
        else:
            require("turbo" not in p.name.lower() and not any("token_refiner" in key for key in rows),
                    "需要 Viggle Remake 换人 LoRA")
    return False


def inspect(slot, p):
    if slot=="image":
        images.inspect_folder(p)
        return False
    allowed = (".gguf",".safetensors") if slot in MAIN else ((".gguf",) if slot=="clip" else (".safetensors",))
    require(p.suffix.lower() in allowed, "请选择 "+" 或 ".join(allowed)+" 文件")
    require(p.is_file(), "文件不可用，请检查路径或外置盘是否已连接")
    st = p.stat()
    try:
        return _inspect(slot, p, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, KeyError, AttributeError, struct.error, IndexError) as exc:
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            raise
        raise ValueError("无法验证模型，请检查文件格式、完整性和访问权限") from exc


def describe(cfg):
    items = {}
    for key, default in DEFAULTS.items():
        p = path(cfg, key)
        try:
            size = p.stat().st_size if p.is_file() else 0
        except OSError:
            size = 0
        items[key] = dict(path=str(p), default=str(default), custom=key in cfg,
                          bytes=size, flash=cfg.get(key,{}).get("flash",False))
    image=path(cfg,"image")
    items["image"].update(images.info(image),label=images.label(image),folder=True)
    for key,alternate in (("image",images.HERETIC),("clip",images.H3_HERETIC)):
        if alternate.exists():items[key]["heretic"]=str(alternate)
    return items


def save(raw):
    require(isinstance(raw,dict) and set(raw)==set(DEFAULTS), "请检查模型设置的项目")
    selected = {}
    for slot, default in DEFAULTS.items():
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
        temp.write_text(json.dumps(dict(version=1,slots=selected), ensure_ascii=False,indent=2)+"\n")
        temp.chmod(0o600)
        os.replace(temp,CONFIG)
    return selected
