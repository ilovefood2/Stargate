"""Resolve the actual Stargate job, keep local-only steps here and send a data-only plan to CUDA."""
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import time
import zipfile

import cuda_optim
import pipeline as g
import ssh_node
import model_paths as mp
from pipeline import require

RES = Path(__file__).resolve().parent
CATALOG = json.loads((RES/"colab_models.json").read_text())
from optional_weights import SINGULARITY,SINGULAR_ROW
CATALOG[SINGULARITY]=SINGULAR_ROW
import video_models as vm
CATALOG[vm.SULPHUR]=vm.SULPHUR_LOCAL
CATALOG.update(vm.SULPHUR_BF16)
VIRTUAL = Path("/__stargate_colab__")
DEFAULTS = {"clip":"default_clip","video":"minimax_h3_video_vae_fp16.safetensors",
            "audio":"minimax_h3_audio_vae_fp32.safetensors","viggle":"viggle","relay":"relay","decoder":"decoder"}


def virtual(key):
    return VIRTUAL/key/Path(CATALOG[key]["file"]).name


def is_virtual(p):
    return Path(p).parent.parent==VIRTUAL and Path(p).parent.name in CATALOG


def default_file(slot):
    require(slot in DEFAULTS,"缺少可下载的模型 · "+slot)
    return virtual(DEFAULTS[slot])


def size(path):
    return CATALOG[path.parent.name]["size"]


def supplement(models,clips,vaes,loras):
    import jobs as j
    for k in [j.FL,j.REF,j.FL_INT8,j.REMIX_REF,SINGULARITY,*vm.SULPHUR_BF16,*[name for name in CATALOG if "hyperflow" in name]]:
        models.setdefault(k,virtual(k))
    for k in [j.PI2,j.PI4,mp.T4,mp.T8,j.REF_TURBO,j.FUSION8,mp.PIKA,*[name for name in CATALOG
            if "motion_transfer" in name or "character_swap" in name]]:
        loras.setdefault(k,virtual(k))
    clips.setdefault(j.CLIP,default_file("clip"))
    for key in vm.SULPHUR_MODELS:models[key]=virtual(key)
    models[j.REF_BF16]=virtual(j.REF_BF16)
    clips[j.CLIP_BF16]=virtual(j.CLIP_BF16)
    vaes.setdefault(j.VIDEO,default_file("video"))
    vaes.setdefault(j.AUDIO,default_file("audio"))


def source_for(file):
    p=Path(file)
    if is_virtual(p):
        return CATALOG[p.parent.name]
    # An explicit local mapping may point to a private derivative's public
    # release. Do not accept arbitrary URLs, shell commands or access tokens.
    mapping = g.RUNTIME/"colab-sources.json"
    if mapping.is_file():
        require(not mapping.is_symlink() and mapping.stat().st_size<=256*1024,"云端模型清单无效")
        custom=json.loads(mapping.read_text()).get(p.name)
        if custom:
            require(set(custom)=={"repo","revision","file","sha256"} and
                re.fullmatch(r"[\w.-]+/[\w.-]+",custom["repo"],re.ASCII) and
                re.fullmatch(r"[a-f0-9]{40}",custom["revision"]) and
                re.fullmatch(r"[a-f0-9]{64}",custom["sha256"]) and
                re.fullmatch(r"[\w./-]+\.(?:gguf|safetensors)",custom["file"],re.ASCII) and
                all(x not in ("",".","..") for x in (custom["repo"]+"/"+custom["file"]).split("/")),
                "自定义下载来源无效")
            return dict(custom,size=p.stat().st_size)
    candidates=[row for row in CATALOG.values() if row["size"]==p.stat().st_size and "sha256" in row]
    if len(candidates)>1 and p==mp.DEFAULTS["ref2va"].resolve():
        import jobs
        return CATALOG[jobs.REF]
    if len(candidates)>1:
        named=[x for x in candidates if Path(x.get("file","")).name==p.name]
        if named:candidates=named
        elif "ref2va" in p.name.lower():candidates=[x for x in candidates if "ref2va" in x.get("file","")]
        elif "fl2va" in p.name.lower():candidates=[x for x in candidates if "fl2va" in x.get("file","")]
    require(len(candidates)==1,"没有匹配的云端下载来源 · "+p.name+"。请配置 colab-sources.json 或选择本机。")
    return candidates[0]


def models(s):
    import image_models as im
    selected,local={},{}
    def add(field,p):
        item=source_for(p)
        if str(item.get("repo","")).lower() in ("sulphurai/sulphur-3","abiray/sulphur-3-gguf"):
            require(field=="base" and s.get("sulphur") and s.get("model_license")==vm.LICENSE_SCOPE["sulphur"],"Sulphur-3 只能通过专用模型选项和许可确认下载")
        selected[field]=item
        if not is_virtual(p):local[str(p)]=item["sha256"]
    mode=s["mode"]
    if mode=="image" and s["image_engine"]=="moss":
        import moss_image
        return moss_image.weights(),{}
    if mode=="image" and s["image_engine"]!="h3":
        require(Path(s["model"]).resolve()==im.STOCK.resolve(),"自定义 MLX 图片模型没有对应的 CUDA 权重，请切换到原版 Qwen-Image 2.1 或本地 Mac")
        selected["qwen"]=CATALOG["qwen"]
    elif mode=="metal_scale":
        if s["slot"]=="seedvr2":selected.update(base=CATALOG["seed"],video=CATALOG["seed_vae"])
        else:selected["swift"]=CATALOG["swift"]
    elif mode=="viggle_2x":
        add("base",s["relay"])
        add("video",s["decoder"])
    elif mode=="image":
        import h3_stills
        root=Path(s["model"])
        if not root.is_dir():
            selected.update(base=CATALOG["h3_still"],video=CATALOG["h3_still_vae"])
        elif (root/"transformer").is_dir():
            for field,part in (("base","transformer"),("video","vae")):
                choices=list((root/part).glob("*.safetensors"))
                require(len(choices)==1,"H3 Image 需要可识别的单文件权重或 ComfyUI 模型目录")
                add(field,choices[0])
        else:
            dit,vae,_=h3_stills.comfy_parts(root)
            add("base",dit)
            add("video",vae)
        clip=Path(s["clip"])
        if clip.is_dir():
            choices=[*clip.glob("*.gguf"),*clip.glob("*.safetensors")]
            require(len(choices)==1,"H3 Image 编码器需要单文件格式")
            clip=choices[0]
        add("clip",clip if clip.exists() else default_file("clip"))
    else:
        for key,field in (("model","base"),("clip","clip"),("vae","video"),("audio_vae","audio"),
                          ("lora","adapter"),("viggle","viggle")):
            if s.get(key):add(field,s[key])
        for i,(p,_) in enumerate(s.get("extra_loras",[])):add("extra%d"%i,p)
        if s.get("control"):
            p=s["control"]["model"]
            add("control",p if Path(p).is_file() else virtual("control"))
        if s.get("refine"):
            p=s["refine"]["weights"]
            add("refine",p if Path(p).is_file() else virtual("latent2x"))
    for field,item in list(selected.items()):
        if item.get("merge"):
            for key in item["merge"]:selected[key]=CATALOG[key]
    return selected,local


def resolve(data,cfg):
    import jobs,swap
    p=data["params"]
    if p.get("image_engine")=="moss":
        require(p.get("mode")=="image" and cfg.get("provider") in ("colab","runpod","modal",*ssh_node.PROVIDERS)
                and not cfg.get("tela") and not p.get("character_sheet"),"MOSS-Image 需要标准 CUDA 节点")
        require(cfg.get("gpu")!="T4","请选择 L4 或更高规格的 BF16 显卡")
    if data.get("model") in vm.SULPHUR_MODELS:
        require(cfg["provider"] in ("colab","runpod","modal",*ssh_node.PROVIDERS) and not cfg.get("tela"),
                "Sulphur-3 请选择标准 CUDA 节点")
        if data["model"] in vm.SULPHUR_BF16:
            require(cfg["gpu"] in ("A100","H100","H200") and not cfg.get("fallback"),"Sulphur-3 BF16 需要固定 80 GB 级 GPU")
    if data.get("model")==jobs.REF_BF16:
        require(cfg["provider"] in ("colab","runpod","modal",*ssh_node.PROVIDERS) and not cfg.get("tela") and cfg["gpu"]!="T4","BF16 高清需要支持 BF16 的标准 CUDA 节点")
    require(p["mode"] in ("t2v","i2v","flf2v","ref2v","viggle","image","viggle_2x","metal_scale"),
            "预览和本机工具请直接在工作台执行")
    if p["mode"]=="viggle":require(p.get("swap_engine") in ("metal","viggle"),"请重新选择人物替换引擎")
    sheet=bool(p.get("character_sheet"))
    sheet_license=None
    if sheet:
        import character_sheet
        sheet_license=character_sheet.cloud_config(p,cfg)
        require(g.BIN.with_name("StargateSheetCheck").is_file(),"缺少人物视角检查工具，请检查 Stargate 安装")
    s=jobs.resolve(dict(params=p,model=data.get("model",""),hosted=cfg["provider"]=="deepinfra"),
                   remote=True,cloud_sheet=sheet)
    local=s["backend"]
    if sheet_license:s["model_license"]=sheet_license
    if s["mode"]=="viggle":
        n=s["swap"]["count"]
        s.update(width=s["swap"]["width"],height=s["swap"]["height"],frames=n+(5-n)%17,
                 steps=6,sampler="euler",sounds=[],videos=[])
    if s["mode"]=="viggle_2x":
        info,length,track=g.relay_probe(s["source"])
        require(length<=120 and info and info["width"]*info["height"]<=1920*1080,"RelayVSR 最长 120 秒，成片上限 4K")
        s.update(width=2*info["width"],height=2*info["height"],frames=round(length*24),
                 fps="24",seconds=length,audio=track,slot="relay")
    if s["mode"]=="metal_scale":s["seed"]=42
    if s.get("swap") and s["mode"]!="viggle":
        count=len(list(swap.windows(s["swap"]["count"],s["swap"]["window"])))
    else:count=len(s["longform"]["parts"]) if s.get("longform") else 1
    if cfg["provider"]=="deepinfra":
        import deepinfra
        weights,local_files=deepinfra.plan(s,data)
    else:weights,local_files=models(s)
    names={k:Path(row["file"]).name if "file" in row else row.get("repo",Path(s["clip"]).name if s.get("clip") else k)
           for k,row in weights.items()}
    if "adapter" in weights:
        for pi in (jobs.PI2,jobs.PI4):
            if weights["adapter"]["sha256"]==CATALOG[pi]["sha256"]:
                s["pi"]=2 if pi==jobs.PI2 else 4
                names["adapter"]=pi
    if cfg["provider"] in ("colab","runpod","modal",*ssh_node.PROVIDERS):
        s["cuda"]=cuda_optim.for_gpu(cuda_optim.plan(s,p,weights,count),cfg["gpu"])
    spec=dict(s,backend="cloud",local_backend=local,cloud=cfg,workbench=True,weights=weights,
                weight_names=names,local_files=local_files,windows=count,auto_relay=bool(data.get("auto_relay")))
    if spec.get("sheet_resume"):
        import sheet_recovery
        spec["sheet_recovery"]=sheet_recovery.resolve(spec,spec["sheet_resume"])
    return spec


def stamp(s):
    # A reviewed choice includes the resolved files, even when the media ID
    # or human-readable name stays the same. Never serialize paths to CUDA.
    seen={}
    def add(path):
        if path and not is_virtual(path):
            p=Path(path)
            st=p.stat()
            seen[str(p)]=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]
    for p in s["local_files"]:add(p)
    for p in s.get("sheet_recovery",{}).get("paths",[]):add(p)
    for key in ("first","last","source","source_movie","soundtrack"):add(s.get(key))
    for key in ("images","sources","sounds"):
        for p in s.get(key,[]):add(p)
    for pair in s.get("videos",[]):
        for p in pair:add(p)
    for key in ("source","mask"):add(s.get("swap",{}).get(key))
    for key in ("source","hint","mask"):add(s.get("control",{}).get(key))
    for item in s.get("guides",[])+s.get("dials",[]):add(item["path"])
    for p,_,_ in s.get("refmods",[]):add(p)
    add((s.get("composite") or {}).get("path"))
    if s.get("state") and s["tela"]["phase"]=="resume":add(s["state"])
    result=dict(files=seen,weights=s["weights"],cuda=s.get("cuda"),tela=s.get("tela"))
    if s.get("model_license"):result["model_license"]=s["model_license"]
    if s.get("magi"):
        from magi_fetch import VARIANTS
        result["magi_manifest"]=VARIANTS[s["model"]].digest
    return result


def review(s):
    if s.get("magi"):
        from magi_fetch import manifest
        download=round(sum(row["size"] for row in manifest(s["model"]))/1e9,2)
        extra=s["settings"]
        return dict(workbench=True,model=s["weight_names"]["base"],weights=s["weight_names"],seed=s["seed"],
                    seconds=s["seconds"],mode=s["mode"],width=s["width"],height=s["height"],steps=s["steps"],
                    windows=1,sampler="Euler",prompt=s["prompt"],negative="",download=download,loras=[extra["lora"]],
                    photos=[Path(p).name for p in s["images"]],
                    uploads=[f'图片 {len(s["images"])} · 参考视频 {len(s["videos"])} · 音频 {len(s["sounds"])}'],
                    notes=[f'MAGI-2 · {s["fps"]} fps · LoRA {extra["lora"]} · '+("二采 1.5×" if extra["second"] else "单次采样"),
                           f"确认后节点按需下载，首次约 {download:.2f} GB，另需运行环境和临时空间。不会上传 Mac 权重或关闭实例。",
                           "校验并复用所选环境的 MAGI-2 权重缓存。" if s["cloud"]["cache"]
                           else "模型缓存关闭，使用任务临时目录。",
                           "参考视频含音轨" if extra["video_audio"] and s["videos"] else "不传参考视频内嵌音轨"])
    swap=s.get("swap")
    photos=[Path(p).name for p in [s.get("first"),s.get("last"),*s.get("images",[]),
            *s.get("sources",[]),*[i["path"] for i in s.get("guides",[])]] if p]
    uploads=[]
    notes=[]
    if s.get("sulphur"):
        if s["weight_names"].get("base")==vm.SULPHUR_BF16[vm.SULPHUR_REF]["file"]:
            notes.append("Sulphur-3 BF16 · Ref2VA · 未单独训练的参考变体 / Reference variant, not trained separately.")
        elif s["weight_names"].get("base")==vm.SULPHUR_REMOTE["file"]:
            notes.append("Sulphur-3 BF16 · FL2VA")
        notes.append("Sulphur-3 · MiniMax H3 Community License · 实际使用地、运行节点地域及许可用途已确认。 / Actual user location, node and licensed use confirmed; EU, UK, South Korea and US excluded.")
    if s["weight_names"].get("base")=="minimax_h3_ref2va_pruned_bf16.safetensors":
        notes.append("H3 Ref2VA BF16 · Qwen3-VL BF16 · 视频 FP16 · 音频 FP32 · 无加速 LoRA")
        notes.append("编码与采样分阶段加载。基础权重 97.55 GB，附加模型另计。")
    if swap:
        uploads.append(f"源片选区 / Source · {swap['start']:.3f}–{swap['start']+swap['count']/24:.3f} s")
        if swap.get("face_crop"):uploads.append("仅跟踪裁切画面 / Tracked crop only")
        if swap["audio"]=="source":uploads.append("选区原声用于模型同步 / Selected audio for sync")
    if s.get("source") and not swap:uploads.append("待放大视频（无声） / Video without audio")
    if s.get("magi_refine"):
        uploads.append("MAGI-2 原片画面 · 不上传原声 / Silent source footage")
        notes.append(f'H3 精修 · {s["magi_refine"]:.2f} · 24 fps · 原声在本机合入 / Original audio restored locally')
    if s.get("finish_op")=="extend":
        uploads.append("衔接片尾和声音 / Tail video and audio")
        if s.get("extend_only"):notes.append(f"承接 {s['overlap']} 帧，只保留新增画面和声音 / Save new footage only")
        if s.get("join_size"):
            jw,jh=s["join_size"]
            notes.append(f"本机拼接 {jw} × {jh} / Joined on Mac at {jw} × {jh}")
    vids=s.get("videos",[])[1 if swap else 0:]
    if vids:uploads.append("参考视频 / Video × "+str(len(vids)))
    tracks=len(s.get("sounds",[]))+sum(bool(a) for _,a in vids)+bool(s.get("soundtrack"))
    if tracks:uploads.append("参考或同步音轨 / Audio × "+str(tracks))
    if s.get("control"):uploads.append("ControlNet · 引导素材及所选蒙版 / Controls and selected masks")
    if s.get("refmods"):uploads.append("RefMod · 选中成员的潜变量 / Selected latents")
    if s.get("dials"):uploads.append("Dial · 合成偏移向量 / Combined offsets")
    if s.get("auto_relay"):uploads.append("另运行一次 RelayVSR，上传生成视频 / Additional RelayVSR job to upscale the result")
    if s.get("character_sheet"):
        resume=len(s.get("sheet_recovery",{}).get("data",{}).get("accepted",[]))
        if resume:
            notes.append(f"仅续用 {resume} 张已通过分栏，生成剩余 {4-resume} 栏（最多 {3*(4-resume)} 次）。新任务重新确认节点、上传及费用；已有通过视角不重复生成。 / Reuse {resume} approved views; only {4-resume} missing views, up to {3*(4-resume)} renders. New cloud approval includes previously accepted panels used as references.")
        if s["local_backend"]=="h3_image":
            notes.append("MiniMax H3 Image · 6 步/视角 · 许可地区与使用条款已确认。 / Six-step H3 Image per view; permitted locations and model use confirmed.")
        uploads.append("四个视角 · 原参考图及通过检查的生成分栏 / Four views · selected references and approved generated panels")
        if s.get("sheet_reference_roles"):
            roles={"identity":"脸部身份 / Identity","front":"正面 / Front","left":"左侧 / Left","back":"背面 / Back","wardrobe":"服装 / Wardrobe"}
            uploads.append("参考角色 / Reference roles · "+", ".join(f"{i+1}: {roles[r]}" for i,r in enumerate(s["sheet_reference_roles"])))
        notes.append("全身图使用更宽的竖幅工作画布，保留原始人体轮廓并安全裁切，原图和裁切图分别检查。像素增加可能延长单次生成；不填补已裁掉的人体。 / Full-body views render on a wider portrait canvas, then use an aspect-preserving crop. Raw and cropped pixels are checked. More pixels may increase time; no missing anatomy is padded.")
        if s.get("sheet_auto_fit"):
            notes.append("已启用自动适配；如宽体角色无法放入普通分栏，Mac 可将最终版式调整为 2048×864 或 2048×640，并使用中性灰留白完整适配原画幅。仅本机合成，不重新生成已通过视角。 / Auto-fit enabled: broad subjects may use a final 2048×864 or 2048×640 layout and neutral gray margins, preserving the entire source frame. Local assembly only; no re-render of approved views.")
        notes.append("只保留人物与服装描述中的单视角信息；已识别多视图排版指令移除，原提示词保留。 / Recognized multi-view layout directions are removed from individual render prompts; original text stays intact.")
        notes.append(f"每栏最多重试 2 次，本次最多 {3*(4-resume)} 次生成；若多参考造成重复人物，可在已确认的重试次数内改用单个指定参考。Mac 逐栏检查并合成，失败或超时停止，不发布不完整设定图。 / Up to 2 quality retries per view, {3*(4-resume)} renders total. A duplicate-person retry may use one designated reference. The Mac checks and assembles the views; stop on failure or timeout, no incomplete sheet.")
        notes.append(f"总时限 {s['cloud']['minutes']} 分钟，涵盖上传、下载、检查及重试；超时不发起后续生成，清理可能额外用时；同一已租用节点，不申请新 GPU，整机租费仍按租期计算。 / {s['cloud']['minutes']} min budget for transfer, checks and retries; cleanup may take extra time. Same rented node; no new GPU allocation; node rental continues independently.")
    labels=s["weight_names"]
    title=labels.get("base",labels.get("qwen",labels.get("swift")))
    acceleration=None
    if s.get("image_engine")=="moss":
        title=s["image_label"]
        notes.append("MOSS-Image SFT · CUDA BF16 · CFG "+str(s["guidance"])+" · 仅发送文本参数，节点按需下载并校验权重。 / Text only. Node downloads and verifies the weights.")
    if s.get("tela"):
        t=s["tela"]
        title="tela 0.6.3 · "+title
        notes.append("Linux CUDA · "+t["quant"]+" · "+t["text"]+" · Spark "+t["spark"]+
                     " · DnA "+t["refs"]+" · "+t["tokens"]+" · Step "+t["steps"]+" · Spectral "+t["spectral"])
        if s["cloud"]["gpu"] in ("A100","H100","H200"):
            notes.append(s["cloud"]["gpu"]+" 实验版 · 编译与自检占用计费时间，失败也可能收费 / Experimental build and tests use billed time, even on failure")
        else:notes.append("首次下载引擎 / Engine download ≤ 640 MB · GPU "+s["cloud"]["gpu"])
        if t.get("warm")=="90":
            notes.append("专用节点 · 模型和任务数据可能在显存或内存保留至空闲 90 秒 / Dedicated node · weights and job data may stay in memory for 90s idle")
        if t.get("window"):notes.append(f'{t["window"]} f · {t["overlap"]} overlap · {t["blend"]} · {t["rope"]}')
        if s.get("composite"):uploads.append("手动蒙版 / Manual mask")
        if s["mode"]=="image" and t.get("image")=="ideogram":
            notes.append("Ideogram 4.6 dev · 原权重非商业许可或单独授权；远端预置权重，确认前核对，推理前再次验证 SHA-256。不会上传本机权重或绕过访问限制。 / Non-commercial model license or separate authorization; preloaded remote files checked before review, SHA-256 verified before inference. No automatic local-weight upload or access bypass.")
        if t["facefix"]=="on" or t["diffusion"]!="auto":
            notes.append("FaceFix "+t["facefix"]+" · Differential diffusion "+t["diffusion"])
        if t["checkpoint"]:
            if t["phase"]=="resume":uploads.append("本机断点 / Local checkpoint · step "+str(t["checkpoint"]))
            else:notes.append("仅计算至断点并保存预览 / Preview only · step "+str(t["checkpoint"]))
    if "cuda" in s:
        acceleration={lang:cuda_optim.describe(s["cuda"],s.get("steps"),lang=="en") for lang in ("en","zh")}
    if s["mode"]=="metal_scale" and s["slot"]=="seedvr2":
        notes.append("SeedVR2 7B Sharp" if s.get("tela",{}).get("upscale")=="seed7" else "SeedVR2 3B")
    if s.get("live_preview") and s["cloud"]["provider"]=="colab":
        notes.append("逐步预览将通过 Colab 日志回传缩略图 / Previews appear in Colab session logs")
    return dict(workbench=True,acceleration=acceleration,model=title,weights=labels,seconds=s.get("seconds"),seed=s.get("seed"),
                width=s["width"],height=s["height"],sampler=s.get("sampler"),steps=s.get("steps"),
                mode=s["mode"],windows=s["windows"],sheet_views=4 if s.get("character_sheet") else None,
                sheet_resume_count=len(s.get("sheet_recovery",{}).get("data",{}).get("accepted",[])),uploads=uploads,photos=photos,notes=notes,
                download=round(sum(r["size"] for r in s["weights"].values() if not r.get("merge"))/1e9,2),
                prompt=s.get("prompt",""),negative=s.get("negative_prompt",""),
                loras=[s.get("strength")]+[v for _,v in s.get("extra_loras",[])])


def verify_weights(s):
    index=g.RUNTIME/"colab-verified.json"
    try:
        info=json.loads(index.read_text()) if not index.is_symlink() else {}
        if not isinstance(info,dict):info={}
    except (ValueError,OSError):info={}
    for path,expected in s["local_files"].items():
        key=hashlib.sha256(os.fsencode(path)).hexdigest()
        st=Path(path).stat()
        record=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,expected]
        if info.get(key)==record:continue
        g.say("STAGE 本机校验权重 · "+Path(path).name)
        digest=hashlib.sha256()
        with open(path,"rb") as f:
            while True:
                g.check_stop()
                block=f.read(8<<20)
                if not block:break
                digest.update(block)
        require(digest.hexdigest()==expected,"模型和公开来源不一致，未启动 GPU · "+Path(path).name)
        info[key]=record
    try:
        with tempfile.NamedTemporaryFile("w",dir=g.RUNTIME,delete=False) as f:json.dump(info,f)
        os.replace(f.name,index)
    except OSError:pass


def comparison(job,assets,tmp,quality):
    # Local-only matching. The engines may use different encoders and
    # optimizations even when the supplied inputs are identical.
    parts=[{k:v for k,v in p.items() if k!="cuda"} for p in job["parts"]]
    fingerprint=hashlib.sha256(json.dumps([parts,quality],sort_keys=True,allow_nan=False).encode())
    for name in sorted(assets):
        src=tmp/name
        fingerprint.update(json.dumps([name,src.stat().st_size]).encode())
        with src.open("rb") as data:
            while block:=data.read(4<<20):
                g.check_stop()
                fingerprint.update(block)
    weights=hashlib.sha256(json.dumps(job["weights"],sort_keys=True).encode()).hexdigest()
    return dict(inputs=fingerprint.hexdigest(),weights=weights)


class Packet:
    """Only normalized assets, pinned download descriptors and bundled worker code."""
    def __init__(self,s,tmp,expected):
        self.s,self.tmp,self.expected=s,tmp,expected
        self.assets={}
        self.outputs=[]
        self.parts=[]

    def asset(self,src,kind,limit=None,cap=0):
        import jobs
        if not src:return None
        key=(str(src),kind,limit,cap)
        if key in self.assets:return self.assets[key]
        name=f"input{len(self.assets)}"
        if kind=="auto":kind="image" if Path(src).suffix.lower() in (".jpg",".jpeg",".png",".webp",".bmp") else "video"
        name+=dict(image=".png",video=".mp4",clip=".mp4",vace=".mp4",source=".mp4",audio=".wav",force=".wav",tail=".mp4",
                   movie=".mp4",movie_audio=".mp4",sound=".wav",refine_source=".mp4")[kind]
        out=self.tmp/name
        args=["-protocol_whitelist","file,pipe"]
        if kind=="tail":args+=["-sseof",str(-limit/24)]
        args+=["-i",src,"-map_metadata","-1","-map_chapters","-1","-sn","-dn"]
        if kind=="image":
            vf="format=rgba"
            if self.s.get("family")=="ltx25_distilled_22b":
                w,h=self.s["width"],self.s["height"]
                ow,oh=self.s["output_width"],self.s["output_height"]
                vf=g.fit_timeline_anchor(w,h,ow,oh)
            elif self.s.get("portable_timeline"):
                x=self.s["portable_timeline"]
                vf=g.fit_timeline_anchor(self.s["width"],self.s["height"],x["width"],x["height"])
            args+=["-map","0:v:0","-frames:v","1","-an","-vf",vf]
        elif kind=="sound":
            args+=["-map","0:a:0","-vn","-ac","2","-ar","44100","-c:a","pcm_s16le"]
        elif kind in ("force","audio"):
            args+=["-map","0:a:0","-vn","-ac","2","-ar","32000","-c:a","pcm_s16le"]
            if kind=="audio":
                args+=["-af",f"aresample=32000,apad,atrim=end_sample={limit}"]
            else:args+=["-t",str(limit/24+.1)]
        elif kind=="clip":
            args+=["-map","0:v:0","-c:v","copy","-an"]
        else:
            args+=["-map","0:v:0","-c:v","libx264","-preset","fast","-crf","12","-pix_fmt","yuv420p"]
            if kind=="video":
                n=min(limit,jobs._visual_frames(src))
                args+=["-frames:v",str(n),"-vf",jobs._reference_filter(cap)]
            if kind=="source":
                if self.s["mode"]=="viggle_2x":
                    args+=["-vf","fps=24,tpad=stop_mode=clone:stop=2","-frames:v",str(self.s["frames"])]
                else:args+=["-fps_mode","passthrough"]
            if kind=="vace":
                w,h=self.s["width"],self.s["height"]
                # Pad locally to the sampler stride without sending unreviewed frames.
                take=round(self.s["seconds"]*16)
                args+=["-vf",f"fps=16,trim=end_frame={take},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop={limit}","-frames:v",str(limit)]
            if kind=="refine_source":
                w,h=self.s["width"],self.s["height"]
                args+=["-vf",f"fps=24,scale={w}:{h}:flags=lanczos:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop=22","-frames:v",str(limit)]
            if kind=="movie_audio":
                args+=["-map","0:a:0?","-c:a","aac","-b:a","192k","-ar","44100"]
            elif kind=="tail":
                args+=["-vf","fps=24,tpad=stop_mode=clone:stop=2","-frames:v",str(limit),"-t",str(limit/24),
                       "-map","0:a:0?","-c:a","aac","-ar","48000"]
            else:args+=["-an"]
        g.ff(*args,out)
        self.assets[key]=name
        return name

    def member(self,path,index,strength):
        import refmods
        # A RefMod is a user asset. Send the selected latent only, never its
        # bundle, filenames, source metadata or other members.
        key=(path,index,"latent")
        info=refmods.inspect(Path(path))[index]
        name=self.assets.get(key)
        with open(path,"rb") as f:
            n=int.from_bytes(f.read(8),"little")
            require(2<n<=16*1024**2,"RefMod 文件头无效")
            table=json.loads(f.read(n))
            row=table["latent" if index<0 else "ref_"+str(index)]
            a,b=row["data_offsets"]
            require(0<=a<b and b-a<=256*1024**2 and row["dtype"] in ("F32","BF16","F16"),"RefMod 数据无效")
            if not name:
                f.seek(8+n+a)
                raw=f.read(b-a)
                require(len(raw)==b-a,"RefMod 已改变")
                name=f"input{len(self.assets)}.latent"
                (self.tmp/name).write_bytes(raw)
                self.assets[key]=name
        return dict(file=name,shape=row["shape"],dtype=row["dtype"],kind=info["kind"],strength=strength)

    def __call__(self,s,dest,work):
        import jobs,image_models as im
        keys=("mode","seed","width","height","frames","steps","prompt","cfg","negative_prompt",
              "sampler","strength","full_ref","prompt_only_images","pi","flash","pika","sigmas",
              "audio_shift","short_edge","overlap","slot","fps","window","live_preview")
        part={k:s[k] for k in keys if k in s}
        if "cuda" in s:part["cuda"]=s["cuda"]
        part["images"]=[self.asset(v,"image") for v in s.get("sources",s.get("images",[]))]
        n=s.get("frames")
        if s.get("magi_refine"):
            part.update(magi_refine=s["magi_refine"],magi_input=self.asset(s["source_movie"],"refine_source",n))
        if s["mode"]=="image":
            part.update({k:s[k] for k in im.IMAGE_FIELDS if k in s})
        elif s["mode"] in ("metal_scale","viggle_2x"):
            part["source"]=self.asset(s["source"],"source")
        elif s["mode"]=="viggle":
            part["pins"]=s["swap"]["pins"]
            part["source"]=self.asset(s["source"],"clip")
            if s["swap"]["audio"]=="source":part["forced"]=self.asset(s["source"],"force",n)
        else:
            for field in ("first","last"):
                if s.get(field):part[field]=self.asset(s[field],"image")
            if s.get("finish_op")=="extend":
                part["tail"]=self.asset(s["source_movie"],"tail",s["overlap"])
            def sound(p,k):
                if p:return self.asset(p,"audio",min(jobs._audio_limit(n),s.get("reference_samples",{}).get(k,jobs._audio_limit(n))))
            part["videos"]=[]
            for i,(movie,a) in enumerate(s["videos"]):
                cap=s["video_caps"][i] if s.get("video_caps") else 0
                src=self.asset(movie,"clip" if s.get("swap") and not i else "video",n,cap)
                part["videos"].append([src,sound(a,"BOUND"+str(i))])
            part["sounds"]=[sound(a,"SOUND"+str(i)) for i,a in enumerate(s["sounds"])]
            if s.get("soundtrack"):part["forced"]=self.asset(s["soundtrack"],"force",n)
            part["extras"]=[strength for _,strength in s.get("extra_loras",[])]
            part["refmods"]=[self.member(*x) for x in s.get("refmods",[])]
            part["guides"]=[[x["frame"],self.asset(x["path"],"image")] for x in s.get("guides",[])]
            if s.get("dials"):
                import advanced
                part["offsets"]=dict(advanced.dial_shifts(s["dials"]))
            if s.get("control"):
                ctrl=s["control"]
                part["control"]={k:ctrl[k] for k in ("strength","start","end","edges")}
                for k in ("mask","hint","source"):
                    if k in ctrl:part["control"][k]=self.asset(ctrl[k],"auto",n)
            if s.get("refine"):
                part["refine"]={k:s["refine"][k] for k in ("width","height","strength")}
        self.parts.append(part)
        self.outputs.append(dest/("generated.png" if s["mode"]=="image" else "native.mp4"))

    def write(self):
        job=dict(schema=2,gpu=self.s["cloud"]["gpu"],weights=self.s["weights"],parts=self.parts)
        if self.s.get("model_license"):job["model_license"]=self.s["model_license"]
        if self.s.get("video_diffusers"):job["video_diffusers"]=True
        if self.s.get("magi"):
            job["magi2"]=True
            job["parts"]=[dict(part,magi_model=self.s["model"]) for part in self.parts]
        if self.s.get("tela"):
            job["tela"]=self.s["tela"]
            job["resume"]=bool(self.s.get("state") and job["tela"]["phase"]=="resume")
            if job["resume"]:self.assets["resume"]="state.safetensors"
        if self.s["cloud"].get("backups"):
            job["backups"]=self.s["cloud"]["backups"]
        require(self.parts and len(self.parts)==self.s["windows"],"窗口计数不一致")
        require(stamp(self.s)==self.expected,"素材或权重在准备期间改变，请重新确认")
        with zipfile.ZipFile(self.tmp/"input.zip","x",allowZip64=True) as z:
            z.writestr("job.json",json.dumps(job,ensure_ascii=False,allow_nan=False))
            if "tela" in job:
                z.write(RES/"tela_worker.py","tela_worker.py")
                if job["tela"].get("warm")=="90":z.write(RES/"tela_session.py","tela_session.py")
                if job["gpu"] in ("A100","H100","H200"):z.write(RES/"tela_sm80.py","tela_sm80.py")
            if self.s.get("magi"):
                from magi_fetch import manifest
                z.write(RES/"magi_worker.py","worker.py")
                z.writestr("magi_files.json",json.dumps(manifest(self.s["model"])))
                for filename in ("magi_fetch.py","magi_install.sh","cuda_diagnostics.py"):
                    z.write(RES/filename,filename)
            else:
                for filename in ("cuda_worker.py","cuda_workbench.py","cuda_media.py","cuda_weights.py","cuda_optim.py","cuda_reuse.py","encoder_merge.py","cuda_diagnostics.py"):
                    z.write(RES/filename,"worker.py" if filename=="cuda_worker.py" else filename)
                if self.s.get("image_engine")=="moss":z.write(RES/"moss_cuda.py","moss_cuda.py")
                if self.s.get("video_diffusers"):z.write(RES/"video_worker.py","video_worker.py")
                if self.s.get("family")=="ltx25_distilled_22b":z.write(RES/"ltx25_worker.py","ltx25_worker.py")
            for name in self.assets.values():
                g.check_stop()
                z.write(self.s["state"] if name=="state.safetensors" else self.tmp/name,name)
        settings=self.s["cloud"].copy()
        if self.s.get("magi") and settings["provider"] in ("runpod","modal"):
            settings["magi_model"]=self.s["model"]
        if settings["provider"] in ssh_node.PROVIDERS:
            settings["link"]=ssh_node.lookup(settings)
            settings["storage"]=ssh_node.storage_kind(self.s)
            if settings["storage"]=="workspace":
                import ssh_runner
                settings["capacity"]=ssh_runner.capacity_manifest(job["weights"])
            if any(row.get("gated") for row in job["weights"].values()):
                import ssh_runner
                settings["licensed"]=ssh_runner.licensed_manifest(job["weights"])
                if self.s.get("family")=="ltx25_distilled_22b":settings["licensed_offload"]=self.s["ltx25_offload"]
            if (job["gpu"] in ("H100","H200") and self.s["mode"] in ("t2v","ref2v","i2v","flf2v","viggle")
                    and not self.s.get("state") and not self.s.get("finish_op")):
                settings["comparison"]=comparison(job,self.assets.values(),self.tmp,self.s.get("quality"))
        (self.tmp/"options.json").write_text(json.dumps(settings))

    def finish(self, *, deadline=None):
        import cloud
        self.write()
        if deadline is not None:
            # Recheck after packaging so normalization/ZIP time cannot
            # silently extend the approved remote time budget.
            settings=json.loads((self.tmp/"options.json").read_text())
            remaining=min(settings["minutes"],int((deadline-time.monotonic())//60))
            require(remaining>=5,"云端设定图剩余时限不足 5 分钟，请重新确认后再试")
            settings["minutes"]=remaining
            (self.tmp/"options.json").write_text(json.dumps(settings))
        provider=self.s["cloud"]["provider"]
        platform=ssh_node.LABELS.get(provider,provider)
        g.say(f"STAGE {platform} · {len(self.parts)} 个窗口 · {(self.tmp/'input.zip').stat().st_size/1024**2:.1f} MiB")
        g.run([cloud.BIN/"python","-IBu",RES/"cloud_bridge.py",self.tmp])
        with zipfile.ZipFile(self.tmp/"result.zip") as z:
            preview=self.s.get("state") and self.s["tela"]["phase"]=="preview"
            require(len(z.infolist())==len(self.parts)+int(bool(preview)),"云端返回窗口数量不符")
            for i,(part,target) in enumerate(zip(self.parts,self.outputs)):
                g.check_stop()
                file=z.getinfo(f"result{i}"+target.suffix)
                require(0<file.file_size<8*g.GIB and file.compress_type==zipfile.ZIP_STORED,"云端返回包格式无效")
                g.room(self.tmp,file.file_size+g.GIB)
                with z.open(file) as src,target.open("xb") as dst:shutil.copyfileobj(src,dst)
                video,seconds,sound=g.probe(target)
                dims=part.get("refine",part)
                require((video.get("width"),video.get("height"))==(dims["width"],dims["height"]),"远端返回的画布尺寸不符")
                if target.suffix==".png":
                    require(target.read_bytes()[:8]==b"\x89PNG\r\n\x1a\n","云端返回的图片无效")
                    continue
                from fractions import Fraction
                require(int(video["nb_frames"])==part["frames"] and
                        Fraction(video["avg_frame_rate"])==Fraction(part.get("fps",24)),"云端视频的帧数或帧率不符")
                if part["mode"] not in ("metal_scale","viggle_2x","viggle","diffusers_video") and not preview:require(sound,"缺少云端音轨")
            if preview:
                state=Path(self.s["state"])
                state.parent.mkdir(mode=0o700,exist_ok=True)
                require(not state.parent.is_symlink(),"断点目录无效")
                entry=z.getinfo("state.safetensors")
                require(8<entry.file_size<2*g.GIB and entry.compress_type==zipfile.ZIP_STORED,"断点格式无效")
                import tela
                with tempfile.TemporaryDirectory(dir=state.parent) as temp:
                    pending=Path(temp)/"state"
                    with z.open(entry) as src,pending.open("xb") as dst:
                        shutil.copyfileobj(src,dst)
                    tela.validate_state(pending)
                    os.replace(pending,state)
                g.say("STAGE tela · 已保存本机断点 · "+str(self.s["tela"]["checkpoint"]))


def render_cloud_sheet(s,expected,dest):
    """One consent/queue item, bounded ordinary SSH image packets, Mac validation.
    Generated reference images are confined to the current four-view scratch.
    Never repeat a failed transport or switch to a new node/provider.
    """
    import character_sheet
    cfg=s["cloud"]
    backend=s["local_backend"]
    from video_models import LICENSE_SCOPE
    qwen=backend=="mlx" and s["image_engine"] in ("generate","edit") and "qwen" in s["weights"]
    h3=(backend=="h3_image" and s["image_engine"]=="h3" and s["steps"]==6
        and s.get("image_strength") is None and {"base","video","clip"}<=s["weights"].keys()
        and s.get("model_license")==LICENSE_SCOPE["h3image"])
    require(cfg["provider"] in ssh_node.PROVIDERS and cfg["cache"] and not s.get("tela")
            and (qwen or h3),"不支持的云端人物设定图")
    source_key="sources" if qwen else "images"
    start=time.monotonic()
    deadline=start+60*cfg["minutes"]
    reports=[]
    originals={Path(p).resolve() for p in s[source_key]}
    def usage():
        elapsed=max(0,time.monotonic()-start)
        result=dict(provider=cfg["provider"],gpu=cfg["gpu"],engine="CUDA",elapsed_sec=round(elapsed,2),
                    node_rate_usd_h=cfg["rate"],sheet_attempts=len(reports),
                    remote_cleanup="confirmed" if reports and all(reports) else "unknown")
        if cfg["rate"]:
            result.update(estimate=round(elapsed*cfg["rate"]/3600,4),unit="USD")
        # Atomic report also survives errors, timeouts and cancelled subrenders.
        with tempfile.NamedTemporaryFile(mode="w",dir=dest,prefix=".sheet-usage-",delete=False) as f:
            json.dump(result,f)
            pending=Path(f.name)
        try:pending.replace(dest/"cloud-usage.json")
        finally:pending.unlink(missing_ok=True)
    def render_one(piece,work):
        g.check_stop()
        count=4-len(s.get("sheet_recovery",{}).get("data",{}).get("accepted",[]))
        require(len(reports)<3*count,"超过人物设定图生成次数限制")
        remaining=int((deadline-time.monotonic())//60)
        require(remaining>=5,"云端设定图剩余时限不足 5 分钟，请重新确认后再试")
        require(stamp(s)==expected,"确认后原参考素材已变化，请重新确认")
        for src in piece[source_key]:
            path=Path(src)
            if path.resolve() not in originals:
                require(path.is_file() and not path.is_symlink()
                        and path.parent.parent.resolve()==work.parent.resolve()
                        and path.name in ("image.png","portrait.png")
                        and path.parent!=work,"设定图引用文件不属于当前任务")
        part=dict(piece,backend="cloud",windows=1,cloud=dict(cfg,minutes=remaining))
        part["cuda"]=cuda_optim.for_gpu(cuda_optim.plan(part,part,part["weights"],1),cfg["gpu"])
        tmp=work/"packet"
        tmp.mkdir(mode=0o700)
        batch=Packet(part,tmp,stamp(part))
        batch(part,work,tmp)
        reports.append(False)
        usage()
        try:
            batch.finish(deadline=deadline)
            g.check_stop()
            require(time.monotonic()<deadline,"云端人物设定图已达总时限")
            require(stamp(s)==expected,"确认后原参考素材已变化，请重新确认")
            (work/"generated.png").replace(work/"image.png")
        finally:
            try:
                log=work/"cloud-usage.json"
                if log.is_file() and log.stat().st_size<64*1024:
                    report=json.loads(log.read_text())
                    reports[-1]=report.get("remote_cleanup")=="confirmed"
            except (OSError,ValueError,AttributeError):pass
            usage()
    # Use precisely the same model-specific reference contract as its local
    # sheet implementation. Only the per-view renderer is remote.
    base=dict(s,backend=backend)
    # No remote transport retry: only the established local pose-quality checker
    # may request the next independently seeded render within the approved limit.
    try:
        character_sheet.render(base,dest,render_one,check=lambda:
                               require(time.monotonic()<deadline,"云端人物设定图已达总时限"))
    finally:
        if reports:usage()


def render(s,expected,dest):
    import swap,longform,image_models as im,finishing
    require(stamp(s)==expected,"素材或权重已变化，请重新确认")
    verify_weights(s)
    g.check_stop()
    g.room(dest,4*g.GIB)
    if s.get("character_sheet"):return render_cloud_sheet(s,expected,dest)
    with tempfile.TemporaryDirectory(dir=dest,prefix=".cloud-") as scratch:
        tmp=Path(scratch)
        batch=Packet(s,tmp,expected)
        mode=s["mode"]
        if mode=="image":
            mask=im.prepare_mask(s,tmp)
            batch(s,tmp,tmp)
            if mask and s.get("tela"):
                png=tmp/"tela-mask.png"
                g.ff("-f","rawvideo","-pixel_format","gray","-video_size",f'{s["width"]}x{s["height"]}',"-i",mask[1],"-frames:v","1",png)
                batch.parts[0]["mask"]=batch.asset(png,"image")
            batch.finish()
            im.composite_mask(tmp/"generated.png",s,mask).replace(dest/"image.png")
            g.say("RESULT "+str(dest/"image.png"))
            return
        if mode in ("viggle_2x","metal_scale"):
            batch(s,tmp,tmp)
            batch.finish()
            out=tmp/"restored.mp4"
            # External clips may carry PCM or other audio unsuitable for MP4.
            audio_args=["-c:a","copy"]
            if mode=="viggle_2x" and s["audio"] and Path(s["source"]).name!="video.mp4":
                audio_args=["-af","asetpts=PTS-STARTPTS,apad","-c:a","aac","-b:a","256k","-t",str(s["frames"]/24)]
            size=s.get("relay_size")
            video_args=g.relay_video_args(size) if size and size!=[s["width"],s["height"]] else ["-c:v","copy"]
            g.ff("-i",tmp/"native.mp4","-i",s["source"],"-map","0:v:0","-map","1:a:0?",
                 *video_args,*audio_args,"-movflags","+faststart",out)
            info,duration,sound=g.probe(out)
            require(not size or [info["width"],info["height"]]==size,"超分导出尺寸不符")
            require(abs(duration-s["seconds"])<.065 and sound==s["audio"],"放大结果时长或声音不符")
            out.replace(dest/"video.mp4")
            return
        if mode=="viggle":
            guide=swap.prepare_source(s["swap"],tmp)
            batch(dict(s,source=guide),tmp,tmp)
            batch.finish()
            swap.join(s["swap"],[(tmp/"native.mp4",s["swap"]["count"],0)],guide,dest/"native.mp4")
        elif s.get("swap"):
            swap.render(s,dest,tmp,batch,collect=True)
        elif s.get("longform"):
            longform.render(s,dest,tmp,batch,collect=True)
        else:
            batch(s,dest,tmp)
            batch.finish()
        g.check_stop()
        finishing.complete(s,dest,tmp)
        src=dest/"native.mp4"
        if s.get("dub_copy"):os.link(src,dest/"video.mp4")
        else:g.export(src,dest/"video.mp4",s["quality"],s["seconds"],s["source_movie"] if s.get("magi_refine") else s.get("soundtrack"),
                      mute=s.get("mute",False),crf=s["crf"],keep_end=mode=="flf2v" and not s.get("longform"),timeline=bool(s.get("portable_timeline")))
