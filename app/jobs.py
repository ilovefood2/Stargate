"""Resolve only local catalog entries and private media IDs into worker inputs."""
from pathlib import Path
import sys, re, os, json, secrets, math, tempfile, signal, subprocess, stat, threading, shutil
from contextlib import nullcontext
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as g
import swap
import refmods
import advanced
from pipeline import ROOT, MODELS, HISTORY, require, local, say, ff, GIB
import model_paths as mp
import model_scan
from optional_weights import FILES, PIKA, REMIX, SINGULARITY
import video_models as vm
import image_models as images_backend
from model_paths import RT, WEIGHTS, VIG, RELAY, DEC
UPLOADS=RT/"uploads"
PY=Path(os.environ.get("STARGATE_PYTHON",str(RT/".venv/bin/python")))
FL="minimax_h3_fl2va_Q4_K.gguf"
REF="minimax_h3_ref2va_pruned_int8_convrot.safetensors"
REF_BF16="minimax_h3_ref2va_pruned_bf16.safetensors"
CLIP_BF16="qwen3vl_32b_minimax_h3_bf16.safetensors"
FL_INT8="minimax_h3_fl2va_pruned_int8_convrot.safetensors"
REMIX_REF="minimax_h3_ref2va_remix_animate_v2.safetensors"
FUSION8="minimax_h3_ref2v_turbo_fusion_8step_v1.0_pruned_comfyui.safetensors"
FUSION_TABLE="c02a6c11888297688c1e6278185ea1f947023acfc69f9003bbcdcec9a229a8e7"
REF_TURBO="minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
CLIP="Qwen3-VL-32B-H3-L0-49-Q4_K_M.gguf"
ORIGINAL_CLIP="stargate_default_"+CLIP
PI4="pi_h3_1_5_4step_adapter.safetensors"
PI2="pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors"
VIDEO="minimax_h3_video_vae_fp16.safetensors"
AUDIO="minimax_h3_audio_vae_fp32.safetensors"
BASE=MODELS/"FL2VA"
SAMPLERS="euler res_multistep euler_ancestral heun dpmpp_2m dpmpp_2m_sde dpmpp_3m_sde uni_pc ddpm lcm".split()
def catalog(cfg=None):
    if cfg is None:cfg=mp.read()
    models={FL:mp.DEFAULTS["fl2va"],REF:mp.DEFAULTS["ref2va"]}
    clips={CLIP:mp.DEFAULTS["clip"]}
    vaes={VIDEO:mp.DEFAULTS["video"],AUDIO:mp.DEFAULTS["audio"]}
    loras={PI4:MODELS/"pi_h3_1_5_4step_adapter/diffusion_pytorch_model.safetensors",PI2:MODELS/PI2}
    for p in sorted((ROOT/"loras").glob("*.safetensors")):
        if not re.fullmatch(r'[\w .-]+',p.name) or p.name.lower().startswith("pika_"):continue
        if mp.is_extra_lora(p.name):
            try:mp.inspect("extra",p)
            except (OSError,ValueError):continue
        loras[p.name]=p
    for filename,group,key in ((SINGULARITY,models,SINGULARITY),(PIKA,loras,PIKA),(REMIX,models,REMIX_REF)):
        file=WEIGHTS/filename
        if file.is_file() and not file.is_symlink() and file.stat().st_size==FILES[filename][-2]:
            group[key]=file
    # Keep this adapter out of the flat directory scanned by legacy renderers.
    fusion=WEIGHTS/"LightX2V"/FUSION8
    if fusion.is_file() and not fusion.is_symlink() and fusion.stat().st_size==5220193444:
        try:mp.inspect("ref8",fusion)
        except (OSError,ValueError):pass
        else:loras[FUSION8]=fusion
    for p in sorted(WEIGHTS.glob("*")):
        if not p.is_file() or not re.fullmatch(r'[\w .-]+\.(gguf|safetensors)',p.name):continue
        n=p.name.lower()
        if n.startswith("qwen3") and "h3" in n and n.endswith("gguf"):clips[p.name]=p
        if n.startswith("minimax_h3_") and ("hyperflow" in n or "fl2va_pruned" in n):models[p.name]=p
        if n.startswith("minimax_h3_") and "turbo" in n:
            slot=model_scan.classify(Path(n))
            if slot in mp.ACCEL.values():
                try:mp.inspect(slot,p)
                except (OSError,ValueError):continue
                loras[p.name]=p
    sulphur=mp.path(cfg,"sulphur3")
    try:
        if sulphur.is_file() and not sulphur.is_symlink() and sulphur.stat().st_size==vm.SULPHUR_LOCAL["size"]:
            models[vm.SULPHUR]=sulphur
    except OSError:pass
    for group in (models,clips,vaes,loras):
        for k in list(group):
            if not group[k].is_file():del group[k]
    # Keep offline overrides visible, so they cannot silently fall back.
    for slot in mp.MAIN:
        if slot in cfg:models[mp.custom_id(slot,cfg[slot])]=mp.path(cfg,slot)
    if "clip" in cfg and CLIP in clips:clips[ORIGINAL_CLIP]=clips[CLIP]
    for slot,group,key in (("clip",clips,CLIP),("video",vaes,VIDEO),("audio",vaes,AUDIO),
                           ("remix",models,REMIX_REF)):
        if slot in cfg:group[key]=mp.path(cfg,slot)
    for key,slot in mp.ACCEL.items():
        if slot in cfg:loras[key]=mp.path(cfg,slot)
    for slot,key,p in model_scan.entries(cfg):
        group=clips if slot=="clip" else models if slot in mp.MAIN else loras
        if p not in group.values():group[key]=p
    for slot,key in mp.PRECISIONS.items():
        try:file=mp.precision_file(slot,mp.path(cfg,slot))
        except (ValueError,OSError):continue
        (clips if key==CLIP_BF16 else models)[key]=file
    return models,clips,vaes,loras

def catalog_ui(remote=False):
    cfg=mp.read()
    models,clips,vaes,loras=catalog(cfg)
    if remote:
        import colab_workbench
        colab_workbench.supplement(models,clips,vaes,loras)
    # Show the same identities on either target, even before installation.
    for slot,key in mp.PRECISIONS.items():
        (clips if key==CLIP_BF16 else models).setdefault(key,mp.path(cfg,slot))
    def info(k,v):
        if k in vm.SULPHUR_BF16 or k==REF_BF16:
            from colab_workbench import CATALOG
            row=CATALOG[k]
            ready=remote or (v.is_file() and v.stat().st_size==row["size"])
            if k==REF_BF16 and not remote:
                ready=ready and clips[CLIP_BF16].is_file() and clips[CLIP_BF16].stat().st_size==CATALOG[CLIP_BF16]["size"]
            return dict(name=k,format="safetensors",path="CUDA · "+row["file"] if remote else str(v),
                        available=ready,sulphur_bf16=k in vm.SULPHUR_BF16,size_gb=round(row["size"]/GIB,2))
        try:size=v.stat().st_size
        except OSError:size=0
        if remote and colab_workbench.is_virtual(v):
            return dict(name=k,format=v.suffix[1:].lower(),path="CUDA · "+k,available=True,size_gb=round(colab_workbench.size(v)/GIB,2))
        return dict(name=k,format=v.suffix[1:].lower(),path=str(v),available=size>0,size_gb=round(size/GIB,2))
    def lora(k,v):
        if k==FUSION8:return dict(**info(k,v),label="LightX2V Turbo Fusion · Full",steps=8,variant="ref2v",fusion=True)
        if k==PIKA:return dict(**info(k,v),label=FILES[PIKA][0],steps=6,variant="ref2v",pika=True)
        match=re.search(r"(\d+)[_ -]?step",k,re.I)
        return dict(**info(k,v),label=v.name if k.startswith("library_") else k,
                    steps=int(match[1]) if match else None,variant="ref2v" if "ref2v" in k.lower() else "fl2v",
                    extra=mp.is_extra_lora(k))
    preferred={mp.custom_id(slot,cfg[slot]) for slot in mp.MAIN if slot in cfg}
    if CLIP in clips:clips={CLIP:clips[CLIP],**clips}
    return dict(models=[dict(**info(k,v),preferred=k in preferred,remix=k==REMIX_REF,singularity=k==SINGULARITY,fusion_base=k==REF,
                             label="Sulphur-3 · H3 FL2VA · Q4_K_M" if k==vm.SULPHUR else "Sulphur-3 · H3 Ref2VA · BF16" if k==vm.SULPHUR_REF else "Sulphur-3 · H3 FL2VA · BF16" if k==vm.SULPHUR_CLOUD else "H3 Ref2VA · BF16 · Pruned" if k==REF_BF16 else FILES[SINGULARITY][0] if k==SINGULARITY else FILES[REMIX][0] if k==REMIX_REF else v.name if k in preferred or k.startswith("library_") else k,
                             family="hyperflow" if "hyperflow" in k.lower() else "minimax-h3",
                             variant="ref2va" if "ref2va" in k.lower() else "fl2va",sulphur=k in vm.SULPHUR_MODELS) for k,v in models.items()]+vm.catalog(cfg,remote),
                loras=[lora(k,v) for k,v in loras.items()],text_encoders=list(clips),
                encoder_paths={k:str(v) for k,v in clips.items()},vae=list(vaes))
def location(name,folder):
    p=folder/name
    require(not p.is_symlink() and p.resolve().parent==folder.resolve(),"文件路径无效")
    return local(p)
def media(name):
    require(isinstance(name,str) and re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{2,6}",name),"找不到上传的素材")
    return location(name,UPLOADS)
def relay_source(name):
    # Gallery IDs remain separate from managed uploads. Never open a client path.
    if isinstance(name,str) and re.fullmatch(r"[0-9a-f]{32}\.(mp4|mov|m4v|webm|mkv|avi)",name):
        path=media(name)
        g.relay_probe(path)
        return path
    return video_file(name)

def video_file(name):
    require(isinstance(name,str) and re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}\.mp4",name),"作品名无效")
    folder=HISTORY/name[:-4]
    require(not folder.is_symlink(),"无效作品目录")
    return location("video.mp4",folder)
METAL_AREA = 1344*768

def fit_canvas(w,h):
    """Round the sampling canvas to 32px blocks without changing the delivery target."""
    if w*h<=METAL_AREA:return w,h
    scale=math.sqrt(METAL_AREA/(w*h))
    a,b=[max(128,round(n*scale/32)*32) for n in (w,h)]
    while a*b>METAL_AREA:
        if a/w>=b/h:a-=32
        else:b-=32
    return a,b

def resolve(data, *, remote=False, cloud_sheet=False):
    if "take_edit" in data:
        require(not remote and "cloud" not in data and (data["params"].get("longform") or {}).get("chain")
                and data["params"].get("mode") in ("t2v","ref2v","i2v","flf2v"),"镜头操作仅支持本机长视频")
    if "take_import" in data:
        require(not remote and "cloud" not in data and "take_edit" not in data,"仅支持本地导入")
    if "sheet_resume" in data.get("params",{}):
        require(data["params"].get("character_sheet") is True and data["params"].get("mode")=="image","仅可续用人物设定图分栏")
    if data.get("params",{}).get("character_sheet"):
        require(data["params"].get("mode")=="image" and (not remote or cloud_sheet),
                "人物设定图请使用本机图片或受支持的 Hyperstack CUDA 环境")
    if "cloud" in data:
        import cloud
        return cloud.resolve(data,media)
    p=data["params"]
    mode=p["mode"]
    bf16=data.get("model")==REF_BF16
    if bf16 or p.get("clip_name")==CLIP_BF16:
        require(bf16 and p.get("clip_name")==CLIP_BF16 and
                (mode=="ref2v" or (mode=="viggle" and p.get("swap_engine")=="metal")),
                "请为 H3 参考生成或换人匹配 BF16 主模型和编码器")
        require(not any(p.get(k) for k in ("lora_name","reuse","swap_pins"))
                and p.get("sampler_name")=="euler" and p.get("steps") in (20,25)
                and p.get("metal_mode","quality")=="quality",
                "BF16 高清使用 Euler 20 或 25 步，请关闭加速 LoRA 和采样复用并选择质量模式")
    if "magi_refine_source" in p:
        import magi
        require(not remote,"精修请求需要独立核对")
        return magi.refine(data,None)
    if mode=="diffusers_video":
        require(not remote,"请通过已配置的云端确认提交")
        return vm.resolve(data,media)
    if mode=="magi2":
        import magi
        require(not remote,"请通过标准 CUDA 工作台提交 MAGI-2")
        return magi.resolve(data,media)
    if mode=="face_preview":
        return swap.preview_plan(p,media)
    cfg={} if remote and mode=="image" and p.get("image_engine")=="moss" else mp.read()
    def weight(path):
        if remote:
            import colab_workbench as wb
            if wb.is_virtual(path):return str(path)
        return local(path)
    def chosen(slot):
        v=mp.path(cfg,slot)
        if slot in cfg:
            try:require(mp.inspect(slot,v)==cfg[slot]["flash"],"文件已变化，请重新保存路径")
            except (ValueError,OSError) as exc:raise ValueError("请检查模型路径 "+slot+" · "+str(exc)) from exc
        if remote and slot not in cfg and not v.is_file():
            import colab_workbench as wb
            return str(wb.default_file(slot))
        return local(v)
    if "take_import" in data or (data.get("take_edit") or {}).get("action")=="export":
        import takes
        return takes.codec_plan(data,chosen)
    if mode=="test_viggle":
        native=not cfg.get('ref2va',{}).get('flash') and mp.path(cfg,'ref2va').suffix.lower()=='.safetensors'
        model=chosen('ref2va') if native else local(mp.DEFAULTS['ref2va'])
        return dict(mode='viggle',diagnostic=True,backend='mps',quality='native',short_edge=128,seed=42,model=model,clip=chosen('clip'),vae=chosen('video'),audio_vae=chosen('audio'),viggle=chosen('viggle'),prompt="Transfer the moving test pattern from <Video 1> using the colors of <Picture 1>.")
    if mode=="metal_scale":
        import scale
        return scale.resolve(p,video_file,remote=remote)
    require(mode in ("t2v","i2v","flf2v","ref2v","viggle","viggle_2x","image"),"未知任务")
    if mode=="image":
        require(type(p.get("seed",-1)) is int and p.get("seed",-1)>=-1,"图片种子应为 -1 或非负整数")
    seed=int(p.get("seed",-1))
    if seed<0:seed=secrets.randbelow(2**31)
    require(seed<2**31,"种子超出范围")
    p["seed"]=seed
    if mode=="image":
        if p.get("image_engine")=="moss":
            import moss_image
            return moss_image.resolve(None if remote else mp.path(cfg,"moss"),p,seed,remote=remote)
        if p.get("image_engine")=="ideogram":
            import local_extras
            return local_extras.image_spec(p,seed,remote)
        if p.get("image_engine")=="h3":
            import h3_stills
            result=h3_stills.resolve(cfg,p,seed,media,remote=remote)
        else:
            result=images_backend.resolve(mp.path(cfg,"image"),p,seed,media,remote=remote)
        if p.get("character_sheet"):
            import character_sheet
            if "sheet_reference_roles" in p:result["sheet_reference_roles"]=p["sheet_reference_roles"]
            if "sheet_auto_fit" in p:result["sheet_auto_fit"]=p["sheet_auto_fit"]
            result=character_sheet.configure(result,remote=remote)
            if "sheet_resume" in p:
                require(isinstance(p["sheet_resume"],str),"设定图恢复编号无效")
                result["sheet_resume"]=p["sheet_resume"]
                if not remote:
                    import sheet_recovery
                    result["sheet_recovery"]=sheet_recovery.resolve(result,result["sheet_resume"])
            return result
        return result
    quality=p.get("quality","native")
    require(quality in ("native","1080","60","4k","fit24","fit60"),"未知导出选项")
    crf=p.get("crf",14)
    require(type(crf) is int and crf in (0,8,12,14,16,20),"成片 CRF 无效")
    spec=dict(mode=mode,seed=seed,quality=quality,crf=crf)
    if mode=="viggle_2x":
        source=relay_source(p["source_video"])
        if "relay_resume" in p:
            require(not remote and isinstance(p["relay_resume"],str) and
                    re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",p["relay_resume"]),"请在本机恢复超分任务")
            spec["relay_resume"]=p["relay_resume"]
        if "relay_output" in p:
            info,_,_=g.relay_probe(source)
            spec["relay_size"]=g.relay_size(p["relay_output"],info["width"],info["height"])
        return dict(spec,backend="mps",source=source,relay=chosen("relay"),decoder=chosen("decoder"))
    models,clips,vaes,loras=catalog(cfg)
    if remote:
        import colab_workbench as wb
        wb.supplement(models,clips,vaes,loras)
    name=data["model"]
    if not remote and (bf16 or name in vm.SULPHUR_BF16):
        for slot,key in mp.PRECISIONS.items():
            if key==name or bf16 and key==CLIP_BF16:
                mp.precision_file(slot,mp.path(cfg,slot),verify=True)
    ref=mode in ("ref2v","viggle")
    flash="hyperflow" in name.lower()
    expected="Ref2VA" if ref else "FL2VA"
    require(isinstance(name,str) and name in models,
            f"所选模型不在当前计算平台的列表中，请重新选择 {expected} 模型")
    require(("ref2va" in name.lower())==ref,
            f"当前模式需要 {expected}，请重新选择对应模型")
    slot="ref2va" if ref else "fl2va"
    custom=slot in cfg and name==mp.custom_id(slot,cfg[slot])
    if vm.known_sulphur(models[name]):
        require(name in vm.SULPHUR_MODELS and not remote,"已识别 Sulphur-3 权重；请从专用 Sulphur-3 选项生成并确认许可，不要使用通用模型路径")
    if name in vm.SULPHUR_MODELS:
        spec["model_license"]=vm.license_scope(p,"sulphur",remote)
        if name==vm.SULPHUR_REF:
            require(mode=="ref2v" or (mode=="viggle" and p.get("swap_engine")=="metal"),
                    "Sulphur-3 Ref2VA 请选择参考生成或 H3 换人引擎")
        else:
            require(mode in ("t2v","i2v","flf2v"),"Sulphur-3 FL2VA 仅支持文生视频、首帧和首尾帧")
        if name==vm.SULPHUR and not remote:
            vm.sulphur_file(models[name],verify=True)
    prompt=p["prompt"].strip()
    multi=(mode=="viggle" and p.get("swap_engine")=="metal") or p.get("longform")
    require(0<len(prompt)<=(100000 if multi else 8000) and "\0" not in prompt and
            all(len(part.strip())<=8000 for part in prompt.split("||")),"请输入提示词，每窗最多 8000 字")
    clip=p.get("clip_name") or CLIP
    require(clip in clips,"找不到文本编码器")
    if clip not in (CLIP,CLIP_BF16) and not (remote and wb.is_virtual(clips[clip])):mp.inspect("clip",clips[clip])
    if name==REMIX_REF and "remix" in cfg:chosen("remix")
    spec.update(prompt=prompt,model=chosen(slot) if custom else weight(models[name]),
                clip=chosen("clip") if clip==CLIP else weight(clips[clip]),
                vae=str(wb.default_file("video")) if bf16 and remote else chosen("video"),
                audio_vae=str(wb.default_file("audio")) if bf16 and remote else chosen("audio"),flash=flash)
    if name in vm.SULPHUR_MODELS:spec["sulphur"]=True
    if p.get("dials"):
        require(mode!="viggle" and name!=REMIX_REF and not p.get("extra_loras") and
                p.get("lora_name") not in (PIKA,PI2,PI4),
                "Dial 需要普通 H3 和 MPS，请关闭换人、Pika、Pi-H3 及附加 LoRA")
    if mode=="viggle" and "swap_engine" in p:
        require(not flash,"换人请选择 MiniMax-H3 或 Remix Animate v2")
        plan=swap.plan(p,media)
        spec.update(swap=plan,seconds=plan["count"]/24,mute=plan["audio"]=="mute")
        if p["swap_engine"]=="metal":
            mode=spec["mode"]="ref2v"
            p=dict(p,refs=dict(images=p["ref_images"],videos=[dict(video=p["source_video"]), *[dict(video=x) for x in p.get("swap_videos",[])]],audios=p.get("swap_sounds",[])))
    if name==REMIX_REF:
        require(mode=="ref2v" and ((remote and wb.is_virtual(models[name])) or not mp.inspect("ref2va",models[name])),"Remix Animate v2 仅支持参考生成")
    if p.get("swap_preset")=="fusion8":
        require(p.get("lora_name")==FUSION8,"Turbo Fusion · 8 需要匹配的 LoRA")
    if p.get("lora_name")==FUSION8:
        require(name==REF and mode=="ref2v","Turbo Fusion · 8 需要原版 MiniMax-H3 Ref2VA INT8")
        require(p.get("swap_preset") in (None,"fusion8") and not p.get("tela_curve"),
                "Turbo Fusion · 8 请使用独立采样方案")
    if p.get("lora_name")==PIKA:require(mode=="ref2v","Pika Ref2VA 仅支持参考生成")
    if mode=="viggle":
        require(not p.get("prompt_only_images"),"仅提示词参考图需要 Metal 换人")
        se=int(p["short_edge"])
        require(se in (480,576,736) and not flash and spec["model"].lower().endswith(".safetensors"),"需要原生 Ref2VA INT8 和支持的尺寸")
        require(1<=len(p["ref_images"])<=4,"换人需要 1–4 张参考图")
        return dict(spec,backend="mps",source=media(p["source_video"]),images=[media(i) for i in p["ref_images"]],short_edge=se,viggle=chosen("viggle"))
    w,h=int(p["width"]),int(p["height"])
    seconds=float(p.get("seconds",p.get("length",124)/24))
    require(0.2<=seconds<=(120 if "swap" in spec else 600 if p.get("longform") else 20 if p.get("finish_op")=="extend" and not remote else 15.1) and 128<=w<=2048 and 128<=h<=2048 and w%32==h%32==0 and w*h<=2100000,"请检查时长和分辨率")
    frames=max(5,round(24*seconds))
    steps=int(p["steps"])
    require(1<=steps<=40 and (not flash or steps in (4,6,8)),"请检查步数，HyperFlow 支持 4/6/8 步")
    method=p["sampler_name"]
    require(method in SAMPLERS,"采样器无效")
    lora=p.get("lora_name")
    strength=float(p.get("lora_strength",1.))
    require(math.isfinite(strength) and -3<=strength<=3,"LoRA 强度无效")
    if lora:
        require(not flash and lora in loras and ("ref2v" in lora.lower())==ref,"LoRA 与模型不匹配")
        if lora==PIKA:
            require(steps==6 and -1<=strength<=2 and method in ("euler","lcm"),
                    "Pika 需要 6 步、强度 −1 至 2 以及 LCM 或 Euler 采样器")
            rows=None if remote and wb.is_virtual(loras[lora]) else mp.safe_header(loras[lora])[0]
            # The fused Q/K/V matrices pack three separate rank-128 projections.
            require(rows is None or len(rows)==416 and all(row.get("dtype")=="BF16" and
                (384 if ".attn.qkv_proj." in key else 128) in row["shape"] for key,row in rows.items()),
                    "Pika 权重应为 H3 Flex Ref2VA rank 128 BF16")
            spec["pika"]=method
        if lora==FUSION8:
            require(steps==8 and method=="euler","Turbo Fusion 需要 Euler 8 步")
            if not (remote and wb.is_virtual(models[name])):
                require(mp.fusion_base_matches(models[name],FUSION_TABLE),
                        "Turbo Fusion · 8 需要原版 MiniMax-H3 Ref2VA INT8")
            if not (remote and wb.is_virtual(loras[lora])):
                _,meta=mp.safe_header(loras[lora])
                require(meta.get("pruned_table_sha256")==FUSION_TABLE,"Turbo Fusion · 8 需要匹配的 LoRA")
        if lora==REF_TURBO:require(steps==4,"Ref2V Turbo 需要 4 步。如需原生采样，请取消 LoRA。")
        if lora in (PI2,PI4):require(steps==(2 if lora==PI2 else 4),"Pi-H3 适配器与步数不匹配，请更换适配器或取消 LoRA")
        turbo=re.search(r"turbo[_ -]?(\d+)[_ -]?step",lora,re.I)
        if turbo:require(steps==int(turbo[1]),"LoRA 步数与此项不一致")
        role=mp.ACCEL.get(lora)
        spec.update(lora=chosen(role) if role in cfg else weight(loras[lora]),strength=strength)
    spec.update(width=w,height=h,steps=steps,seconds=frames/24,frames=5+17*math.ceil((frames-5)/17),sampler=method,images=[],videos=[],sounds=[])
    if mode=="i2v" or (mode=="flf2v" and p.get("image_path")):spec["first"]=media(p.get("image_path"))
    if mode=="flf2v":spec["last"]=media(p.get("last_image_path"))
    if ref:
        r=p["refs"]
        images,videos,sounds=r["images"],r["videos"],r["audios"]
        require(len(images)<=9 and len(videos)<=4 and len(sounds)<=3 and (images or videos or sounds),"参考素材数量不符")
        spec.update(images=[media(x) for x in images],videos=[(media(v["video"]),media(v["audio"]) if v.get("audio") else None) for v in videos],sounds=[media(x) for x in sounds])
    if p.get("soundtrack") and not spec.get("swap"):
        spec["soundtrack"]=media(p["soundtrack"])
        require(g.probe(spec["soundtrack"])[2],"所选文件没有音轨")
    if not spec.get("swap"):spec["mute"]=bool(p.get("mute",False))
    native=(method=="euler" or lora==PIKA) and (name in (FL,FL_INT8,REF,REF_BF16,REMIX_REF,SINGULARITY,*vm.SULPHUR_MODELS) or
               ((custom or name.startswith("library_")) and not flash) or
               (flash and name.lower().endswith(".gguf")))
    if advanced.configure(p,spec,cfg,media,remote=remote):native=False
    single=not remote and mode in ("t2v","i2v","flf2v","ref2v") and not any(
        p.get(k) for k in ("longform","finish_op","refine","swap_engine"))
    if spec.get("guides") and not remote:
        require(single,"指定帧仅支持单段生成，不能与分窗或二采同时使用")
    if single and (p.get("local_render")=="mps" or
                   (spec.get("guides") and w*h>METAL_AREA and quality=="native")):
        native=False
    if single and native and w*h>METAL_AREA and quality in ("1080","60","fit24","fit60","4k"):
        spec["requested_canvas"]=[w,h]
        w,h=fit_canvas(w,h)
        spec.update(width=w,height=h)
    if ref and (not (images or videos) or len(images)+len(videos)+len(sounds)>12 or len(sounds)+sum(bool(v.get('audio')) for v in videos)>3):native=False
    if lora==FUSION8:require(native,"Turbo Fusion 需要原生 H3 Euler 采样")
    if name==vm.SULPHUR and not remote:require(native,"Sulphur-3 GGUF 本机使用原生 Metal Euler，请关闭不兼容高级采样")
    if not native and (lora==PIKA or name==REMIX_REF):
        raise ValueError("此组合需要原生 Metal 和默认 H3 编码器，至少一张图片或一条视频，最多 12 份参考素材。Remix 不带 Pika 时请用 Euler。")
    if not native and lora in (PI2,PI4):raise ValueError("Pi-H3 加速器需搭配原生 Metal 模型、Q4 编码器与 Euler，其他采样器请选择不使用 LoRA")
    if native:
        # The cloud workbench also uses the native H3 plan for continuation,
        # but CUDA renders it. The shared 2.1 MP / 2048 edge limit applies above.
        cloud_extend=remote and p.get("finish_op")=="extend"
        require(steps>=2 and (remote and bf16 or cloud_extend or w*h<=METAL_AREA),
                "Metal 最少 2 步，生成画布上限为 1344 × 768 像素总量")
    require(native or not spec.get("swap"),"此换人模式需要原生 Metal、默认 H3 编码器与匹配的采样器")
    if ref:require(native or len(videos)<=3,"4 条视频参考需要 Metal；最多 12 份素材和 3 条音轨")
    spec["backend"]="metal" if native else "mps"
    if single and native:
        # Decoder consumes a complete 22-frame chunk. Export trims to the requested duration.
        spec["frames"]=max(22,spec["frames"])
    if single and p.get("ref_pixels"):
        require(type(p["ref_pixels"]) is int and p["ref_pixels"] in (250000,500000) and
                native and ref and images and p.get("ref_size","match")=="match",
                "参考图像素优化需要 Metal 参考生成和匹配画布")
        spec["ref_pixels"]=p["ref_pixels"]
    if native:
        # Keep legacy jobs and scripts on their original arithmetic.
        metal_mode=p.get("metal_mode","original")
        require(metal_mode in ("original","quality","int8"),"Metal 视频加速选项无效")
        if not flash and lora not in (PI2,PI4) and spec["model"].lower().endswith(".safetensors"):
            spec["metal_mode"]=metal_mode
    if ref and "swap" not in spec:
        caps=[v.get("max_pixels",0) for v in videos]
        require(all(type(v) is int and v in (0,250000,500000) for v in caps),"参考视频像素上限无效")
        if any(caps):
            require(native,"参考视频像素上限需要 Metal")
            spec["video_caps"]=caps
        require(p.get("longform") or not any("windows" in v for v in videos),"按窗口分配参考视频需要启用长视频")
    spec["full_ref"]=p.get("ref_size","match")=="max"
    require(not spec["full_ref"] or (ref and native),"原尺寸参考图仅支持 Metal 参考生成")
    extras=p.get("extra_loras",[])
    require(isinstance(extras,list) and len(extras)<=7,"最多叠加 7 个附加 LoRA")
    require(not extras or (native and not flash),"叠加 LoRA 需要原生 Metal 模型")
    used={spec.get("lora")}
    for item in extras:
        require(isinstance(item,dict),"附加 LoRA 参数无效")
        key=item.get("name")
        require(isinstance(key,str) and key in loras and mp.is_extra_lora(key)
                and ("ref2v" in key.lower())==ref,"附加 LoRA 与模型不匹配")
        path=weight(loras[key])
        value=float(item.get("strength",1))
        require(path not in used and math.isfinite(value) and -3<=value<=3,"附加 LoRA 重复或强度无效")
        used.add(path)
        spec.setdefault("extra_loras",[]).append((path,value))
    refmods.configure(p,spec)
    prompt_only=p.get("prompt_only_images",[])
    require(isinstance(prompt_only,list) and
            all(type(i) is int and 1<=i<=len(spec["images"]) for i in prompt_only)
            and len(set(prompt_only))==len(prompt_only),"仅提示词参考图序号无效或重复")
    if prompt_only:
        require(ref and native,"仅提示词参考图需要 Metal 参考生成或换人")
        require(len(spec["images"])>len(prompt_only) or spec["videos"],"请保留至少一张普通参考图或一段参考视频")
        spec["prompt_only_images"]=prompt_only
    advanced.refine(p,spec,cfg,remote=remote)
    if p.get("sigmas") or p.get("audio_shift"):
        levels=p.get("sigmas",[])
        require(native and not spec.get("pika") and not flash and not spec.get("swap"),"自定义时间表需要原生 H3 Euler")
        require(isinstance(levels,list) and (not levels or len(levels)==steps+1),"时间表需比步数多一个数")
        if levels:
            require(all(type(v) in (int,float) and 0<=v<=1 for v in levels) and levels[-1]==0
                    and all(x>y for x,y in zip(levels,levels[1:])), "时间表应从不大于 1 的数递减至 0")
            spec["sigmas"]=",".join(str(x) for x in levels)
        shift=float(p.get("audio_shift",0))
        require(0<=shift<=100,"音频偏移范围为 0–100")
        if shift:spec["audio_shift"]=shift
    if p.get("finish_op"):
        require(not remote or p.get("finish_op")!="extend" or
                (p.get("overlap",39)!=90 and round(seconds*24)+p.get("overlap",39)<=362),
                "90 帧衔接和分窗续写仅支持本机 Metal")
        import finishing
        finishing.configure(spec,p)
    if p.get("longform"):
        import longform
        longform.configure(spec,p,allow_short="take_edit" in data)
        import takes
        takes.setup(spec,p,remote)
        if spec.get("chain"):takes.plan(spec,data)
    advanced.reuse(p,spec,remote=remote and not data.get("hosted"))
    if p.get("live_preview"):
        require(native and method=="euler","逐步预览需要 Metal Euler")
        spec["live_preview"]=True
    if p.get("tela_curve"):
        require(native and not flash and not spec.get("pika") and not spec.get("swap") and not spec.get("sigmas")
                and p["tela_curve"] in ("25","turbo8"),"请选择标准 25 步或 Turbo 8 步预设")
        spec["sigmas"]=swap.preset_curve(p["tela_curve"],steps)
        spec.setdefault("audio_shift",3)
    if p.get("save_steps") and not remote:
        require((single or spec.get("longform")) and not spec.get("chain") and native
                and (method=="euler" or spec.get("pika")) and not (flash or spec.get("reuse")
                or spec.get("soundtrack") or spec.get("refmods") or lora in (PI2,PI4) or spec.get("guides")),
                "本机断点支持 H3 Euler 或 Pika，请关闭镜头树、步复用、Pi、强制音轨、RefMod 和指定帧")
        spec["save_steps"]=True
    if not remote and native:
        if p.get("resident") and not spec.get("chain") and (single or spec.get("longform") or spec.get("swap")):
            spec["resident"]=True
        if p.get("reduce_tokens") and not (flash or spec.get("swap") or spec.get("pika") or lora in (PI2,PI4)):
            spec["reduce_tokens"]=True
    if not remote:
        import local_extras
        local_extras.configure(spec,p,native and not flash,single)
    if ref and native:spec["fl_base"]=str(mp.path(cfg,"fl2va"))
    if ref and native:validate_reference_audio(spec)
    if "portable_timeline" in p:
        x=p["portable_timeline"]
        require(type(x) is dict and set(x)=={"width","height"} and
                all(type(x[k]) is int and 0<x[k]<=spec[k] and x[k]%2==0 and spec[k]-x[k]<=64 for k in x)
                and spec["mode"] in ("flf2v","ref2v","i2v","t2v") and spec["quality"]=="native" and spec.get("mute")
                and not any(spec.get(k) for k in ("longform","refine","soundtrack","control","refmods","finish_op","reuse","state","swap")),
                "精确分镜仅支持无声原始导出、有限对齐裁剪及标准生成")
        spec["portable_timeline"]=x.copy()
    return spec


def _visual_frames(path):
    frames=max(5,round(g.probe(path)[1]*24))
    return frames+(5-frames)%17


def _audio_limit(frames):
    # A short visual window may still use a 2-second independent voice sample.
    return min(480000,max(64000,round(frames*32000/24)))


def validate_reference_audio(spec):
    """Preflight every native window before a long job occupies the GPU."""
    if not (spec["sounds"] or any(a for _,a in spec["videos"])):return
    windows=[spec["frames"]]
    timeline=spec.get("longform",{})
    if timeline:
        windows=[n for _,n,_,_ in timeline["parts"]]
    elif spec.get("swap"):
        plan=spec["swap"]
        windows=[n for _,n,_,_ in swap.windows(plan["count"],plan["window"])]
    active=timeline.get("video_slots")
    sizes={f"SOUND{i}":refmods.audio_samples(path) for i,path in enumerate(spec["sounds"])}
    for i,(video,audio) in enumerate(spec["videos"]):
        if not audio:continue
        follow=i==0 and timeline.get("follow")
        frames=_visual_frames(video)
        used=[n for k,n in enumerate(windows) if not active or i in active[k]]
        require(used and min(frames,min(used))>=56,
                "绑定音轨需要视频和每个生成窗口至少 56 帧，请调整窗口或改为独立音频")
        samples=refmods.audio_samples(audio)
        if follow:
            require(samples+1440>=round(spec["seconds"]*32000),"时间轴绑定音轨短于长视频时长")
            sizes[f"BOUND{i}"]=480000
        else:
            sizes[f"BOUND{i}"]=min(samples,_audio_limit(frames))
    # Different sets of bound tracks may be active in each window.
    for k,n in enumerate(windows):
        limit=_audio_limit(n)
        total=sum(min(limit,v) for key,v in sizes.items()
                  if not active or not key.startswith("BOUND") or int(key[5:]) in active[k])
        require(spec.get("refmod_audio_samples",0)+total<=480000,
                "每窗独立音频、视频绑定音轨和 RefMod 音频合计不能超过 15 秒")
    spec["reference_samples"]=sizes


def _reference_filter(cap):
    # Limit the area in the decoded orientation. Never enlarge small sources.
    scale="scale=w='min(iw,1344)':h='min(ih,1344)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    if cap:
        factor=f"min(min(1,1344/max(iw,ih)),sqrt({cap}/(iw*ih)))"
        scale=f"scale=w='max(2,2*trunc(iw*{factor}/2))':h='max(2,2*trunc(ih*{factor}/2))'"
    return "fps=24,tpad=stop_mode=clone:stop=18,"+scale


def metal_env(s,dest):
    env={"STARGATE_RENDER_"+k.upper():str(s[k]) for k in ("width","height","steps","seed","frames","first","last","lora","strength","pika","reuse","spark","dna","plato","donor","start_step","end_step","from_state","spectral_scale","sigma_file") if k in s}
    env.update(STARGATE_RENDER_SHADERS=str(g.BIN.parent.parent/"Resources"),STARGATE_RENDER_LOW_DISK=str(int(g.shutil.disk_usage(dest).free<8*GIB)))
    if s.get("metal_mode") in ("quality","int8"):
        env["STARGATE_RENDER_METAL_MODE"]=s["metal_mode"]
    if s.get("reduce_tokens"):env["STARGATE_RENDER_REDUCE"]="1"
    refmods.environment(s,env)
    env["STARGATE_RENDER_GUIDES"]=str(len(s.get("guides",[])))
    for i,guide in enumerate(s.get("guides",[])):
        env[f"STARGATE_RENDER_GUIDE_PATH{i}"]=guide["path"]
        env[f"STARGATE_RENDER_GUIDE_FRAME{i}"]=str(guide["frame"])
    if s.get("ref_pixels"):env["STARGATE_RENDER_REF_PIXELS"]=str(s["ref_pixels"])
    for index in s.get("prompt_only_images",[]):
        env[f"STARGATE_RENDER_PROMPT_ONLY{index-1}"]="1"
    if s.get("preview_file"):env["STARGATE_RENDER_PREVIEW"]=str(s["preview_file"])
    if s.get("full_ref"):env["STARGATE_RENDER_FULL_REF"]="1"
    if s.get("refine_amount"):
        env["STARGATE_RENDER_REFINE"]=str(s["refine_amount"])
    for key in ("save_latent","continue_latent","overlap","sigmas","audio_shift",
                "latent_only","suffix_latent","suffix_frames","initial"):
        if s.get(key):env["STARGATE_RENDER_"+key.upper()]=str(s[key])
    for i,(adapter,strength) in enumerate(s.get("extra_loras",[])):
        env[f"STARGATE_RENDER_EXTRA_LORA{i}"]=adapter
        env[f"STARGATE_RENDER_EXTRA_STRENGTH{i}"]=str(strength)
    return env


def video_plan(body):
    """Read the same model headers and image geometry as the renderer. No weights or queue."""
    import duration
    require(isinstance(body,dict) and set(body)<={"model","params","auto_face","auto_relay"}
            and isinstance(body.get("params"),dict),"请检查本机预检参数")
    p=body["params"]
    require(p.get("mode") in ("ref2v","t2v","i2v","flf2v") and not p.get("finish_op")
            and not p.get("longform"),"仅预检本机单段视频")
    duration.apply(p,media)
    s=resolve(body)
    info=dict(backend=s["backend"],canvas=[s["width"],s["height"]],quality=s["quality"],
              seconds=s["seconds"],images=len(s["images"]),guides=[v["frame"] for v in s.get("guides",[])],
              frames=s["frames"],steps=s["steps"],requested=[p["width"],p["height"]],
              ref_pixels=s.get("ref_pixels",0),ref_max=s.get("full_ref",False))
    if s["backend"]!="metal" or s["videos"] or s["sounds"] or s.get("soundtrack") or s.get("refine"):
        return info
    with tempfile.TemporaryDirectory(prefix="sg-plan-") as d:
        folder=Path(d)
        model=g.model_view(folder,s["mode"]=="ref2v",s)
        env=metal_env(s,ROOT)
        if s.get("live_preview"):env["STARGATE_RENDER_PREVIEW"]=str(folder/"preview.jpg")
        try:
            result=subprocess.run([g.BIN,"plan",model,folder/"check.mp4",s["prompt"],*s["images"]],
                                  env={**g.CLEAN,**env},capture_output=True,text=True,errors="replace",timeout=40)
        except subprocess.TimeoutExpired:
            raise ValueError("Metal 预检超时，请检查模型磁盘") from None
        line=next((line for line in result.stdout.splitlines() if line.startswith("BUDGET ")),None)
        if not line:
            raise ValueError((result.stderr.strip().splitlines() or ["Metal 预检失败"])[-1][:200])
        _,peak,ram,vision,tokens,refs,cost,level=line.split()
        require(result.returncode==0 or level=="2","Metal 预检失败")
        info.update(peak=round(int(peak)/GIB,1),ram=round(int(ram)/GIB,1),vision=int(vision),
                    tokens=int(tokens),ref_tokens=int(refs),cost=float(cost),level=int(level))
    return info


def pool_key(s):
    import hashlib
    models=[]
    for k in ("model","clip","vae","audio_vae","fl_base","lora","plato","donor"):
        if not s.get(k):continue
        path=Path(s[k])
        st=path.stat()
        models.append((k,str(path.resolve()),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns))
    for adapter,weight in s.get("extra_loras",[]):
        models.append((adapter,weight,Path(adapter).stat().st_mtime_ns))
    return hashlib.sha256(repr((models,s["mode"]=="ref2v",s.get("strength"),s.get("metal_mode"),s.get("spark"),s.get("spectral"),s.get("dna"))).encode()).hexdigest()


def borrowed_pool(s):
    """Only a compatible worker borrowing the server's actual resident pipes."""
    raw=os.environ.get("STARGATE_POOL")
    if not raw:return None
    try:
        key,pid,writer,reader,model,owner=json.loads(raw)
        require(s.get("resident") and s["backend"]=="metal" and key==pool_key(s) and owner==os.getppid(),"常驻模型已改变，请重试")
        require(pid>0 and writer!=reader and min(writer,reader)>2 and
                all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (writer,reader)),"常驻模型连接无效，请重试")
        return pid,writer,reader,model
    except (TypeError,ValueError,KeyError,OSError) as exc:
        raise ValueError("常驻模型连接无效，请重试") from exc


def local_resource_context(s):
    # The queue server owns the model lease from before renderer initialization
    # until renderer exit; POSIX locks cannot be transferred to the worker.
    return nullcontext() if borrowed_pool(s) else g.model_lock()


class QueueRenderer:
    """Single consumer. Retain pipes and the resource lease across compatible jobs."""
    def __init__(self):
        self.session=self.folder=self.key=self.lease=None
        self._guard=threading.RLock()

    def close(self):
        with self._guard:
            try:
                if self.session:self.session.__exit__()
            finally:
                self.session=None
                try:
                    if self.folder:self.folder.cleanup()
                finally:
                    self.folder=self.key=None
                    if self.lease:
                        lease,self.lease=self.lease,None
                        lease.__exit__(None,None,None)

    def prepare(self,body):
        with self._guard:
            if body.get("params",{}).get("resident") and not body.get("cloud"):
                s=resolve(body)
                if s.get("resident") and s["backend"]=="metal":
                    key=pool_key(s)
                    if not self.session or self.key!=key or self.session.proc.poll() is not None:
                        self.close()
                        lease=g.model_lock()
                        lease.__enter__()  # Before directory/model initialization or child launch.
                        self.lease=lease
                        try:
                            self.folder=tempfile.TemporaryDirectory(dir=RT,prefix=".metal-pool-")
                            self.session=MetalSession(s,Path(self.folder.name))
                            self.session.start()
                            self.key=key
                        except BaseException:
                            self.close()
                            raise
                    proc=self.session.proc
                    fds=(proc.stdin.fileno(),proc.stdout.fileno())
                    info=[key,proc.pid,*fds,str(self.session.model),os.getpid()]
                    return dict(env=dict(g.CLEAN,STARGATE_POOL=json.dumps(info)),pass_fds=fds)
            self.close()
            return dict(env=g.CLEAN)

class BorrowedRenderer:
    def __init__(self,pid,writer,reader):
        self.pid=pid
        self.stdin=os.fdopen(writer,"wb",buffering=0)
        self.stdout=os.fdopen(reader,"rb")
    def poll(self):return None
    def terminate(self):
        try:os.kill(self.pid,signal.SIGTERM)
        except ProcessLookupError:pass


class MetalSession:
    """Own a timeline renderer or borrow one from the serial queue."""
    def __init__(self,s,folder):
        self.spark=s.get("spark")
        pool=borrowed_pool(s)
        if pool:
            os.environ.pop("STARGATE_POOL",None)
            pid,writer,reader,model=pool
            self.model=Path(model)
            self.proc=BorrowedRenderer(pid,writer,reader)
            say(f"STAGE Metal · 队列常驻 · PID {pid}")
        else:
            self.model=g.model_view(folder,s["mode"]=="ref2v",s)
            self.proc=None

    def start(self):
        env=dict(g.CLEAN)
        if self.spark:env["STARGATE_RENDER_SPARK"]=str(self.spark)
        self.proc=subprocess.Popen([g.BIN,"batch",self.model],env=env,bufsize=0,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)

    def __enter__(self):return self

    def __exit__(self,*_):
        if self.proc is not None:
            proc=self.proc
            try:
                try:proc.stdin.close()
                except BrokenPipeError:pass
                if isinstance(proc,BorrowedRenderer):return
                try:proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            finally:proc.stdout.close()

    def run(self,argv,env):
        import struct
        g.check_stop()
        if self.proc is None:
            self.start()
            say(f"STAGE Metal · 同一任务跨窗口保留模型 · PID {self.proc.pid}")
        proc=g.child=self.proc
        try:
            fields=[str(x) for x in argv]+[k+"="+str(v) for k,v in env.items()]
            data=bytearray(struct.pack("<II",len(fields),len(argv)))
            for x in fields:
                b=x.encode("utf-8")
                require(len(b)<=524288 and b"\0" not in b,"渲染参数无效")
                data+=struct.pack("<I",len(b))+b
            pending=memoryview(data)
            while pending:
                sent=proc.stdin.write(pending)
                require(sent,"Metal 管道关闭")
                pending=pending[sent:]
            proc.stdin.flush()
            last=""
            for line in iter(proc.stdout.readline,b""):
                value=line.decode("utf8","replace").strip()
                if value.startswith("SG_DONE "):
                    g.check_stop()
                    require(value=="SG_DONE 0",last or "Metal 跨窗生成失败")
                    return
                if value:
                    if not value.startswith("METAL cache"):last=value[:380]
                    say(value)
            g.check_stop()
            raise ValueError(last or "Metal 进程已退出")
        finally:g.child=None


def step_path(s):
    import hashlib
    paths=[s.get(k) for k in ("model","clip","vae","audio_vae","lora","first","last","fl_base")]
    paths+=s["images"]+s["sounds"]+[v for pair in s["videos"] for v in pair]+[v for v,_ in s.get("extra_loras",[])]
    if s.get("donor"):paths.extend(sorted(Path(s["donor"]).glob("*")))
    state={k:v for k,v in s.items() if k not in ("preview_file","live_preview","quality","crf")}
    def identity(p):
        st=Path(p).stat()
        return st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns,st.st_size
    if s.get("longform"):state["crf"]=s.get("crf",14)
    state["identity"]=[identity(p) for p in paths if p and Path(p).exists()]
    state["renderer"]=identity(g.BIN)
    key=hashlib.sha256(json.dumps(state,sort_keys=True,default=str).encode()).hexdigest()
    folder=g.RUNTIME/"metal-steps"
    require(not folder.is_symlink(),"本机断点目录无效")
    folder.mkdir(mode=0o700,exist_ok=True)
    path=folder/(key+".step")
    require(not path.is_symlink(),"本机断点文件无效")
    return path


def metal(s,dest,tmp,session=None):
    model=session.model if session else g.model_view(tmp,s["mode"]=="ref2v",s)
    env=metal_env(s,dest)
    for index in s.get("prompt_only_images",[]):
        say(f"STAGE <Picture {index}> · 仅视觉提示词，不参与 VAE 参考编码")
    for adapter,strength in s.get("extra_loras",[]):
        say(f"STAGE 附加 LoRA · {Path(adapter).name} × {strength:.3g}")
    if s.get("requested_canvas"):
        say(f"STAGE Metal 内部采样 {s['width']} × {s['height']} · 导出 {s['quality']}")
    def sound(path,key):
        out=tmp/(key+".wav")
        if key=="AUDIO":
            ff("-i",path,"-vn","-t",str(s["frames"]/24+0.1),"-ar","48000","-ac","2",out)
        else:
            samples=min(_audio_limit(s["frames"]),s["reference_samples"][key])
            ff("-i",path,"-map","0:a:0","-vn","-af",
               f"aresample=32000,apad,atrim=end_sample={samples}","-ar","32000","-ac","2",out)
        env["STARGATE_RENDER_"+key]=str(out)
    for i,(mov,a) in enumerate(s["videos"]):
        out=tmp/f"v{i}.mp4"
        if s.get("swap") and i==0:
            out=mov  # already trimmed, aligned to 5 + 17k frames, and padded
        else:
            # H3 rounds down to 5 + 17k when conditioning on a video. Pad only
            # the incomplete final group, never discard the gesture at the end.
            frames=min(s["frames"],_visual_frames(mov))
            cap=s["video_caps"][i] if s.get("video_caps") else 0
            ff("-i",mov,"-frames:v",str(frames),"-map","0:v:0","-an","-vf",_reference_filter(cap),"-c:v","libx264","-pix_fmt","yuv420p","-crf","14",out)
        env[f"STARGATE_RENDER_VIDEO{i}"]=str(out)
        if a:sound(a,"BOUND"+str(i))
    for i,a in enumerate(s["sounds"]):sound(a,"SOUND"+str(i))
    if s.get("soundtrack"):sound(s["soundtrack"],"AUDIO")
    if s.get("finish_op") or s.get("pin_source"):
        import finishing
        finishing.prepare(s,model,tmp,env)
    if s.get("pika"):say("STAGE Pika H3 Flex · "+s["pika"]+" · 6 步 · 强度 "+str(s.get("strength",1)))
    say("STAGE Metal · 检查统一内存和模型")
    output=dest/"native.mp4"
    if s.get("refine"):
        env["STARGATE_RENDER_SAVE_LATENT"]=str(tmp/"first.h3lt")
        output=tmp/"draft.mp4"
    cache=(s.get("step_file") or step_path(s)) if s.get("save_steps") else None
    if cache:
        say(f"STAGE Metal · 断点续算请复用种子 {s['seed']} 与相同参数")
        env["STARGATE_RENDER_CHECKPOINT"]=str(cache)
    args=[output,s["prompt"],*s["images"]]
    if session:session.run(args,env)
    else:g.run([g.BIN,"render",model,*args],env)
    if cache:
        env.pop("STARGATE_RENDER_CHECKPOINT")
        if not s.get("step_file"):cache.unlink(missing_ok=True)
    if s.get("refine"):advanced.second_pass(s,model,dest,tmp,env)
    if s.get("finish_op"):finishing.complete(s,dest,tmp)

def work(data,dest):
    dest=Path(dest)
    s=resolve(data)
    if s.get("video_diffusers"):return vm.render(s,dest,data.get("_photos"))
    if s.get("magi"):
        import magi
        return magi.render(s,dest,data.get("_photos"))
    if s["backend"]=="cloud":
        import cloud
        return cloud.render(s,data["_photos"],dest)
    if "model" in s:say("MODEL "+s["model"])
    if s["backend"]=="face_preview":
        g.room(dest,3*GIB)
        with tempfile.TemporaryDirectory(dir=dest,prefix=".scratch-") as scratch:
            return swap.preview(s["swap"],dest,Path(scratch))
    if s["backend"]=="metal_scale":
        import scale
        return scale.render(s,dest)
    if s.get("character_sheet"):
        import character_sheet,h3_stills
        return character_sheet.render(s,dest,images_backend.render if s["backend"]=="mlx" else h3_stills.render)
    if s["backend"]=="moss_mlx":
        import moss_image
        return moss_image.render(s,dest)
    if s["backend"]=="ideogram":
        import local_extras
        return local_extras.image_render(s,dest)
    if s["backend"]=="h3_image":
        import h3_stills
        return h3_stills.render(s,dest)
    if s["backend"]=="mlx":return images_backend.render(s,dest)
    if "clip" in s:say("ENCODER "+s.get("donor",s["clip"]))
    if data["params"].get("duration_mode")=="auto":say(f"PLAN 自动时长 · {s['seconds']:.3g} 秒 · {s['frames']} 帧采样")
    g.room(dest,(5 if s["quality"]=="4k" else 3)*GIB)
    with local_resource_context(s),tempfile.TemporaryDirectory(dir=dest,prefix=".scratch-") as scratch:
        if "portable_timeline" in s:
            # Normalize each reviewed input privately and consistently with CUDA.
            x=s["portable_timeline"];normalized={}
            def fit(source):
                if source not in normalized:
                    out=Path(scratch)/f"anchor-{len(normalized)}.png"
                    g.ff("-protocol_whitelist","file,pipe","-i",source,"-map_metadata","-1","-frames:v","1","-an",
                         "-vf",g.fit_timeline_anchor(s["width"],s["height"],x["width"],x["height"]),out)
                    normalized[source]=str(out)
                return normalized[source]
            for key in ("first","last"):
                if s.get(key):s[key]=fit(s[key])
            if s.get("images"):s["images"]=[fit(src) for src in s["images"]]
            if s.get("guides"):s["guides"]=[dict(item,path=fit(item["path"])) for item in s["guides"]]
        if s.get("live_preview"):s["preview_file"]=str(dest/"preview.jpg")
        if s.get("spectral"):
            import metal_passes
            with MetalSession(s,Path(scratch)) as session:
                metal_passes.spectral(s,dest,Path(scratch),metal,session)
        elif s.get("resident"):
            import longform
            from functools import partial
            with MetalSession(s,Path(scratch)) as session:
                timeline=longform if s.get("longform") else swap
                if s.get("longform") or s.get("swap"):
                    timeline.render(s,dest,Path(scratch),partial(metal,session=session))
                else:metal(s,dest,Path(scratch),session=session)
        elif s.get("longform"):
            import longform
            longform.render(s,dest,Path(scratch),metal)
        elif s.get("extend_windows"):
            import finishing
            finishing.extend_windows(s,dest,Path(scratch),metal)
        elif s.get("swap") and s["backend"]=="metal":
            swap.render(s,dest,Path(scratch),metal)
        elif s["backend"]=="metal":metal(s,dest,Path(scratch))
        else:
            require(PY.is_file(),"请设置 STARGATE_PYTHON 为已安装 PyTorch 的 Python 路径")
            if s.get("swap"):s["source"]=str(swap.prepare_source(s["swap"],Path(scratch)))
            if s.get('diagnostic'):
                src=Path(scratch)/"test.mp4"
                pic=Path(scratch)/"test.png"
                ff("-f","lavfi","-i","testsrc2=size=128x128:rate=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","0.208333333","-c:v","libx264","-c:a","aac",src)
                ff("-f","lavfi","-i","smptebars=size=128x128","-frames:v","1",pic)
                s.update(source=str(src),images=[str(pic)])
            # Several Comfy loaders dispatch on a case-sensitive filename suffix.
            for key in ("model","clip","vae","audio_vae","lora","viggle","relay","decoder"):
                if key not in s:continue
                weight=Path(s[key])
                if weight.suffix != weight.suffix.lower():
                    alias=Path(scratch)/(key+weight.suffix.lower())
                    alias.symlink_to(weight)
                    s[key]=str(alias)
            config=Path(scratch)/"request.json"
            config.write_text(json.dumps(s))
            from resource_guard import Budget
            budget=Budget(ROOT,relay=s["mode"]=="viggle_2x")
            stages=("relay",) if s["mode"]=="viggle_2x" else ("condition","sample","decode")
            for stage in stages:
                g.check_stop()
                g.room(dest,12*GIB)
                g.run([PY,"-IBu",Path(__file__).with_name("apple_models.py"),config,dest,stage],
                      {"PYTORCH_ENABLE_MPS_FALLBACK":"1","HF_HUB_OFFLINE":"1","TOKENIZERS_PARALLELISM":"false",
                       "PYTORCH_MPS_LOW_WATERMARK_RATIO":"0.22","PYTORCH_MPS_HIGH_WATERMARK_RATIO":"0.45"},budget)
        g.check_stop()
        source=dest/"native.mp4"
        if s.get("dub_copy") or s["mode"]=="viggle_2x" or (s["quality"]=="native" and s["mode"]=="viggle" and not s.get("swap")):
            require(g.probe(source)[0],"未生成有效视频")
            os.link(source,dest/"video.mp4")
            if s["mode"]=="viggle_2x":
                import relay_local
                shutil.rmtree(dest/relay_local.PARTS,ignore_errors=True)
        else:g.export(source,dest/"video.mp4",s["quality"],s.get("seconds") or g.probe(source)[1],s.get("soundtrack"),mute=s.get("mute",False),crf=s.get("crf",14),
                      keep_end=s["mode"]=="flf2v" and not s.get("longform"),timeline=bool(s.get("portable_timeline")))
if __name__=="__main__":
    signal.signal(signal.SIGTERM,g.stop)
    try:work(json.load(sys.stdin),sys.argv[1])
    except Exception as e:say("ERROR "+str(e));sys.exit(1)
