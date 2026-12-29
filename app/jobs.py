"""Resolve only local catalog entries and private media IDs into worker inputs."""
from pathlib import Path
import sys, re, os, json, secrets, math, tempfile, signal
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as g
import swap
import refmods
import advanced
from pipeline import ROOT, MODELS, HISTORY, require, local, say, ff, GIB
import model_paths as mp
import model_scan
from optional_weights import FILES, PIKA, REMIX
import image_models as images_backend
from model_paths import RT, WEIGHTS, VIG, RELAY, DEC
UPLOADS=RT/"uploads"
PY=Path(os.environ.get("STARGATE_PYTHON",str(RT/".venv/bin/python")))
FL="minimax_h3_fl2va_Q4_K.gguf"
REF="minimax_h3_ref2va_pruned_int8_convrot.safetensors"
FL_INT8="minimax_h3_fl2va_pruned_int8_convrot.safetensors"
REMIX_REF="minimax_h3_ref2va_remix_animate_v2.safetensors"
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
    for filename,group,key in ((PIKA,loras,PIKA),(REMIX,models,REMIX_REF)):
        file=WEIGHTS/filename
        if file.is_file() and not file.is_symlink() and file.stat().st_size==FILES[filename][-2]:
            group[key]=file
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
    return models,clips,vaes,loras

def catalog_ui(remote=False):
    cfg=mp.read()
    models,clips,vaes,loras=catalog(cfg)
    if remote:
        import colab_workbench
        colab_workbench.supplement(models,clips,vaes,loras)
    def info(k,v):
        try:size=v.stat().st_size
        except OSError:size=0
        if remote and colab_workbench.is_virtual(v):
            return dict(name=k,format=v.suffix[1:].lower(),path="CUDA · "+k,available=True,size_gb=round(colab_workbench.size(v)/GIB,2))
        return dict(name=k,format=v.suffix[1:].lower(),path=str(v),available=size>0,size_gb=round(size/GIB,2))
    def lora(k,v):
        if k==PIKA:return dict(**info(k,v),label=FILES[PIKA][0],steps=6,variant="ref2v",pika=True)
        match=re.search(r"(\d+)[_ -]?step",k,re.I)
        return dict(**info(k,v),label=v.name if k.startswith("library_") else k,
                    steps=int(match[1]) if match else None,variant="ref2v" if "ref2v" in k.lower() else "fl2v",
                    extra=mp.is_extra_lora(k))
    preferred={mp.custom_id(slot,cfg[slot]) for slot in mp.MAIN if slot in cfg}
    if CLIP in clips:clips={CLIP:clips[CLIP],**clips}
    return dict(models=[dict(**info(k,v),preferred=k in preferred,remix=k==REMIX_REF,
                             label=FILES[REMIX][0] if k==REMIX_REF else v.name if k in preferred or k.startswith("library_") else k,
                             family="hyperflow" if "hyperflow" in k.lower() else "minimax-h3",
                             variant="ref2va" if "ref2va" in k.lower() else "fl2va") for k,v in models.items()],
                loras=[lora(k,v) for k,v in loras.items()],text_encoders=list(clips),
                encoder_paths={k:str(v) for k,v in clips.items()},vae=list(vaes))
def location(name,folder):
    p=folder/name
    require(not p.is_symlink() and p.resolve().parent==folder.resolve(),"文件路径无效")
    return local(p)
def media(name):
    require(isinstance(name,str) and re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{2,6}",name),"找不到上传的素材")
    return location(name,UPLOADS)
def video_file(name):
    require(isinstance(name,str) and re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}\.mp4",name),"作品名无效")
    folder=HISTORY/name[:-4]
    require(not folder.is_symlink(),"无效作品目录")
    return location("video.mp4",folder)
def resolve(data, *, remote=False):
    if "cloud" in data:
        import cloud
        return cloud.resolve(data,media)
    p=data["params"]
    mode=p["mode"]
    if mode=="face_preview":
        return swap.preview_plan(p,media)
    cfg=mp.read()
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
        if p.get("image_engine")=="h3":
            import h3_stills
            return h3_stills.resolve(cfg,p,seed,media,remote=remote)
        return images_backend.resolve(mp.path(cfg,"image"),p,seed,media,remote=remote)
    quality=p.get("quality","native")
    require(quality in ("native","1080","60","4k","fit24","fit60"),"未知导出选项")
    crf=p.get("crf",14)
    require(type(crf) is int and crf in (0,8,12,14,16,20),"成片 CRF 无效")
    spec=dict(mode=mode,seed=seed,quality=quality,crf=crf)
    if mode=="viggle_2x":
        return dict(spec,backend="mps",source=video_file(p["source_video"]),relay=chosen("relay"),decoder=chosen("decoder"))
    models,clips,vaes,loras=catalog(cfg)
    if remote:
        import colab_workbench as wb
        wb.supplement(models,clips,vaes,loras)
    name=data["model"]
    ref=mode in ("ref2v","viggle")
    flash="hyperflow" in name.lower()
    require(name in models and ("ref2va" in name.lower())==ref,"模型与所选模式不匹配")
    slot="ref2va" if ref else "fl2va"
    custom=slot in cfg and name==mp.custom_id(slot,cfg[slot])
    prompt=p["prompt"].strip()
    require(0<len(prompt)<=8000 and "\0" not in prompt,"请输入提示词，最多 8000 字")
    clip=p.get("clip_name") or CLIP
    require(clip in clips,"找不到文本编码器")
    if clip!=CLIP and not (remote and wb.is_virtual(clips[clip])):mp.inspect("clip",clips[clip])
    if name==REMIX_REF and "remix" in cfg:chosen("remix")
    spec.update(prompt=prompt,model=chosen(slot) if custom else weight(models[name]),
                clip=chosen("clip") if clip==CLIP else weight(clips[clip]),
                vae=chosen("video"),audio_vae=chosen("audio"),flash=flash)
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
    if p.get("lora_name")==PIKA:require(mode=="ref2v","Pika Ref2VA 仅支持参考生成")
    if mode=="viggle":
        require(not p.get("prompt_only_images"),"仅提示词参考图需要 Metal 换人")
        se=int(p["short_edge"])
        require(se in (480,576,736) and not flash and spec["model"].lower().endswith(".safetensors"),"需要原生 Ref2VA INT8 和支持的尺寸")
        require(1<=len(p["ref_images"])<=4,"换人需要 1–4 张参考图")
        return dict(spec,backend="mps",source=media(p["source_video"]),images=[media(i) for i in p["ref_images"]],short_edge=se,viggle=chosen("viggle"))
    w,h=int(p["width"]),int(p["height"])
    seconds=float(p.get("seconds",p.get("length",124)/24))
    require(0.2<=seconds<=(120 if "swap" in spec else 600 if p.get("longform") else 15.1) and 128<=w<=2048 and 128<=h<=2048 and w%32==h%32==0 and w*h<=2100000,"请检查时长和分辨率")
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
            require(steps==6 and strength==1.0 and method in ("euler","lcm"),
                    "Pika 需要 6 步、强度 1.0 以及 LCM 或 Euler 采样器")
            rows=None if remote and wb.is_virtual(loras[lora]) else mp.safe_header(loras[lora])[0]
            # The fused Q/K/V matrices pack three separate rank-128 projections.
            require(rows is None or len(rows)==416 and all(row.get("dtype")=="BF16" and
                (384 if ".attn.qkv_proj." in key else 128) in row["shape"] for key,row in rows.items()),
                    "Pika 权重应为 H3 Flex Ref2VA rank 128 BF16")
            spec["pika"]=method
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
    native=(method=="euler" or lora==PIKA) and (name in (FL,FL_INT8,REF,REMIX_REF) or
               ((custom or name.startswith("library_")) and not flash) or
               (flash and name.lower().endswith(".gguf")))
    if advanced.configure(p,spec,cfg,media,remote=remote):native=False
    if ref and (not (images or videos) or len(images)+len(videos)+len(sounds)>12 or len(sounds)+sum(bool(v.get('audio')) for v in videos)>3):native=False
    if not native and (lora==PIKA or name==REMIX_REF):
        raise ValueError("此组合需要原生 Metal 和默认 H3 编码器，至少一张图片或一条视频，最多 12 份参考素材。Remix 不带 Pika 时请用 Euler。")
    if not native and lora in (PI2,PI4):raise ValueError("Pi-H3 加速器需搭配原生 Metal 模型、Q4 编码器与 Euler，其他采样器请选择不使用 LoRA")
    if native:require(steps>=2 and w*h<=768*1344,"Metal 最少 2 步，生成画布上限为 1344 × 768 像素总量")
    require(native or not spec.get("swap"),"此换人模式需要原生 Metal、默认 H3 编码器与匹配的采样器")
    if ref:require(native or len(videos)<=3,"4 条视频参考需要 Metal；最多 12 份素材和 3 条音轨")
    spec["backend"]="metal" if native else "mps"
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
        import finishing
        finishing.configure(spec,p)
    if p.get("longform"):
        import longform
        longform.configure(spec,p)
    advanced.reuse(p,spec,remote=remote and not data.get("hosted"))
    if p.get("live_preview"):
        require(native and method=="euler","逐步预览需要 Metal Euler")
        spec["live_preview"]=True
    if p.get("tela_curve"):
        require(native and not flash and not spec.get("pika") and not spec.get("swap") and not spec.get("sigmas")
                and p["tela_curve"] in ("25","turbo8"),"请选择标准 25 步或 Turbo 8 步预设")
        spec["sigmas"]=swap.preset_curve(p["tela_curve"],steps)
        spec.setdefault("audio_shift",3)
    if ref and native:spec["fl_base"]=str(mp.path(cfg,"fl2va"))
    if ref and native:validate_reference_audio(spec)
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


def metal(s,dest,tmp):
    ref=s["mode"]=="ref2v"
    model=g.model_view(tmp,ref,s)
    env={"STARGATE_RENDER_"+k.upper():str(s[k]) for k in ("width","height","steps","seed","frames","first","last","lora","strength","pika","reuse") if k in s}
    env.update(STARGATE_RENDER_SHADERS=str(g.BIN.parent.parent/"Resources"),STARGATE_RENDER_LOW_DISK=str(int(g.shutil.disk_usage(dest).free<8*GIB)))
    if s.get("metal_mode") in ("quality","int8"):
        env["STARGATE_RENDER_METAL_MODE"]=s["metal_mode"]
    refmods.environment(s,env)
    for index in s.get("prompt_only_images",[]):
        env[f"STARGATE_RENDER_PROMPT_ONLY{index-1}"]="1"
        say(f"STAGE <Picture {index}> · 仅视觉提示词，不参与 VAE 参考编码")
    if s.get("preview_file"):env["STARGATE_RENDER_PREVIEW"]=str(s["preview_file"])
    if s.get("full_ref"):env["STARGATE_RENDER_FULL_REF"]="1"
    for key in ("save_latent","continue_latent","overlap","sigmas","audio_shift"):
        if s.get(key):env["STARGATE_RENDER_"+key.upper()]=str(s[key])
    for i,(adapter,strength) in enumerate(s.get("extra_loras",[])):
        say(f"STAGE 附加 LoRA · {Path(adapter).name} × {strength:.3g}")
        env[f"STARGATE_RENDER_EXTRA_LORA{i}"]=adapter
        env[f"STARGATE_RENDER_EXTRA_STRENGTH{i}"]=str(strength)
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
    if s.get("finish_op"):
        import finishing
        finishing.prepare(s,model,tmp,env)
    if s.get("pika"):say("STAGE Pika H3 Flex · "+s["pika"]+" · 6 步 · 强度 1.0")
    say("STAGE Metal · 检查统一内存和模型")
    output=dest/"native.mp4"
    if s.get("refine"):
        env["STARGATE_RENDER_SAVE_LATENT"]=str(tmp/"first.h3lt")
        output=tmp/"draft.mp4"
    g.run([g.BIN,"render",model,output,s["prompt"],*s["images"]],env)
    if s.get("refine"):advanced.second_pass(s,model,dest,tmp,env)
    if s.get("finish_op"):finishing.complete(s,dest,tmp)

def work(data,dest):
    dest=Path(dest)
    s=resolve(data)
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
    if s["backend"]=="h3_image":
        import h3_stills
        return h3_stills.render(s,dest)
    if s["backend"]=="mlx":return images_backend.render(s,dest)
    if "clip" in s:say("ENCODER "+s["clip"])
    if data["params"].get("duration_mode")=="auto":say(f"PLAN 自动时长 · {s['seconds']:.3g} 秒 · {s['frames']} 帧采样")
    g.room(dest,(5 if s["quality"]=="4k" else 3)*GIB)
    with g.model_lock(),tempfile.TemporaryDirectory(dir=dest,prefix=".scratch-") as scratch:
        if s.get("live_preview"):s["preview_file"]=str(dest/"preview.jpg")
        if s.get("longform"):
            import longform
            longform.render(s,dest,Path(scratch),metal)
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
            budget=Budget(ROOT)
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
        else:g.export(source,dest/"video.mp4",s["quality"],s.get("seconds") or g.probe(source)[1],s.get("soundtrack"),mute=s.get("mute",False),crf=s.get("crf",14),
                      keep_end=s["mode"]=="flf2v" and not s.get("longform"))
if __name__=="__main__":
    signal.signal(signal.SIGTERM,g.stop)
    try:work(json.load(sys.stdin),sys.argv[1])
    except Exception as e:say("ERROR "+str(e));sys.exit(1)
