"""Resolve only local catalog entries and private media IDs into worker inputs."""
from pathlib import Path
import sys, re, os, json, secrets, math, tempfile, signal
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as g
from pipeline import ROOT, MODELS, HISTORY, require, local, say, ff, GIB
import model_paths as mp
import image_models as images_backend
from model_paths import RT, WEIGHTS, VIG, RELAY, DEC
UPLOADS=RT/"uploads"
PY=Path(os.environ.get("STARGATE_PYTHON",str(RT/".venv/bin/python")))
FL="minimax_h3_fl2va_Q4_K.gguf"
REF="minimax_h3_ref2va_pruned_int8_convrot.safetensors"
FL_INT8="minimax_h3_fl2va_pruned_int8_convrot.safetensors"
REF_TURBO="minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
CLIP="Qwen3-VL-32B-H3-L0-49-Q4_K_M.gguf"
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
        if re.fullmatch(r'[\w .-]+',p.name):loras[p.name]=p
    for p in sorted(WEIGHTS.glob("*")):
        if not p.is_file() or not re.fullmatch(r'[\w .-]+\.(gguf|safetensors)',p.name):continue
        n=p.name.lower()
        if n.startswith("qwen3") and "h3" in n and n.endswith("gguf"):clips[p.name]=p
        if n.startswith("minimax_h3_") and ("hyperflow" in n or "fl2va_pruned" in n):models[p.name]=p
        if n.startswith("minimax_h3_") and "turbo" in n:loras[p.name]=p
    for group in (models,clips,vaes,loras):
        for k in list(group):
            if not group[k].is_file():del group[k]
    # Keep offline overrides visible, so they cannot silently fall back.
    for slot in mp.MAIN:
        if slot in cfg:models[mp.custom_id(slot,cfg[slot])]=mp.path(cfg,slot)
    for slot,group,key in (("clip",clips,CLIP),("video",vaes,VIDEO),("audio",vaes,AUDIO),
                           ("turbo4",loras,mp.T4),("turbo8",loras,mp.T8)):
        if slot in cfg:group[key]=mp.path(cfg,slot)
    return models,clips,vaes,loras

def catalog_ui():
    cfg=mp.read()
    models,clips,vaes,loras=catalog(cfg)
    def info(k,v):
        try:size=v.stat().st_size
        except OSError:size=0
        return dict(name=k,format=v.suffix[1:].lower(),path=str(v),available=size>0,size_gb=round(size/GIB,2))
    def lora(k,v):
        match=re.search(r"(\d+)step",k)
        return dict(**info(k,v),steps=int(match[1]) if match else None,variant="ref2v" if "ref2v" in k else "fl2v")
    preferred={mp.custom_id(slot,cfg[slot]) for slot in mp.MAIN if slot in cfg}
    if CLIP in clips:clips={CLIP:clips[CLIP],**clips}
    return dict(models=[dict(**info(k,v),preferred=k in preferred,label=v.name if k in preferred else k,
                             family="hyperflow" if "hyperflow" in k.lower() else "minimax-h3",
                             variant="ref2va" if "ref2va" in k.lower() else "fl2va") for k,v in models.items()],
                loras=[lora(k,v) for k,v in loras.items()],text_encoders=list(clips),vae=list(vaes))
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
def resolve(data):
    p=data["params"]
    mode=p["mode"]
    cfg=mp.read()
    def chosen(slot):
        v=mp.path(cfg,slot)
        if slot in cfg:
            try:require(mp.inspect(slot,v)==cfg[slot]["flash"],"文件已变化，请重新保存路径")
            except (ValueError,OSError) as exc:raise ValueError("请检查模型路径 "+slot+" · "+str(exc)) from exc
        return local(v)
    if mode=="test_viggle":
        native=not cfg.get('ref2va',{}).get('flash') and mp.path(cfg,'ref2va').suffix.lower()=='.safetensors'
        model=chosen('ref2va') if native else local(mp.DEFAULTS['ref2va'])
        return dict(mode='viggle',diagnostic=True,backend='mps',quality='native',short_edge=128,seed=42,model=model,clip=chosen('clip'),vae=chosen('video'),audio_vae=chosen('audio'),viggle=chosen('viggle'),prompt="Transfer the moving test pattern from <Video 1> using the colors of <Picture 1>.")
    require(mode in ("t2v","i2v","flf2v","ref2v","viggle","viggle_2x","image"),"未知任务")
    seed=int(p.get("seed",-1))
    if seed<0:seed=secrets.randbelow(2**31)
    require(seed<2**31,"种子超出范围")
    p["seed"]=seed
    if mode=="image":
        return images_backend.resolve(mp.path(cfg,"image"),p,seed,media)
    quality=p.get("quality","native")
    require(quality in ("native","1080","60","4k"),"未知导出选项")
    spec=dict(mode=mode,seed=seed,quality=quality)
    if mode=="viggle_2x":
        return dict(spec,backend="mps",source=video_file(p["source_video"]),relay=chosen("relay"),decoder=chosen("decoder"))
    models,clips,vaes,loras=catalog(cfg)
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
    spec.update(prompt=prompt,model=chosen(slot) if custom else local(models[name]),
                clip=chosen("clip") if clip==CLIP else local(clips[clip]),
                vae=chosen("video"),audio_vae=chosen("audio"),flash=flash)
    if mode=="viggle":
        se=int(p["short_edge"])
        require(se in (480,576,736) and not flash and spec["model"].lower().endswith(".safetensors"),"需要原生 Ref2VA INT8 和支持的尺寸")
        require(1<=len(p["ref_images"])<=4,"换人需要 1–4 张参考图")
        return dict(spec,backend="mps",source=media(p["source_video"]),images=[media(i) for i in p["ref_images"]],short_edge=se,viggle=chosen("viggle"))
    w,h=int(p["width"]),int(p["height"])
    seconds=float(p.get("seconds",p.get("length",124)/24))
    require(0.2<=seconds<=15.1 and 128<=w<=2048 and 128<=h<=2048 and w%32==h%32==0 and w*h<=2100000,"请检查时长和分辨率")
    frames=max(5,round(24*seconds))
    steps=int(p["steps"])
    require(1<=steps<=40 and (not flash or steps in (4,6,8)),"请检查步数，HyperFlow 支持 4/6/8 步")
    method=p["sampler_name"]
    require(method in SAMPLERS,"采样器无效")
    lora=p.get("lora_name")
    strength=float(p.get("lora_strength",1.))
    require(math.isfinite(strength) and -3<=strength<=3,"LoRA 强度无效")
    if lora:
        require(not flash and lora in loras and ("ref2v" in lora)==ref,"LoRA 与模型不匹配")
        if lora==REF_TURBO:require(steps==4,"Ref2V Turbo 需要 4 步。如需原生采样，请取消 LoRA。")
        if lora in (PI2,PI4):require(steps==(2 if lora==PI2 else 4),"Pi-H3 适配器与步数不匹配，请更换适配器或取消 LoRA")
        role={mp.T4:"turbo4",mp.T8:"turbo8"}.get(lora)
        spec.update(lora=chosen(role) if role in cfg else local(loras[lora]),strength=strength)
    spec.update(width=w,height=h,steps=steps,seconds=frames/24,frames=5+17*math.ceil((frames-5)/17),sampler=method,images=[],videos=[],sounds=[])
    if mode in ("i2v","flf2v"):spec["first"]=media(p.get("image_path"))
    if mode=="flf2v":spec["last"]=media(p.get("last_image_path"))
    if ref:
        r=p["refs"]
        images,videos,sounds=r["images"],r["videos"],r["audios"]
        require(len(images)<=9 and len(videos)<=3 and len(sounds)<=3 and (images or videos or sounds),"参考素材数量不符")
        spec.update(images=[media(x) for x in images],videos=[(media(v["video"]),media(v["audio"]) if v.get("audio") else None) for v in videos],sounds=[media(x) for x in sounds])
    if p.get("soundtrack"):spec["soundtrack"]=media(p["soundtrack"])
    native=clip==CLIP and method=="euler" and (name in (FL,FL_INT8,REF) or (custom and not flash) or (flash and name.lower().endswith(".gguf")))
    if ref and (not (images or videos) or len(images)+len(videos)+len(sounds)>12 or len(sounds)+sum(bool(v.get('audio')) for v in videos)>3):native=False
    if not native and lora in (PI2,PI4):raise ValueError("Pi-H3 加速器需搭配原生 Metal 模型、Q4 编码器与 Euler，其他采样器请选择不使用 LoRA")
    spec["backend"]="metal" if native else "mps"
    if ref and native:spec["fl_base"]=str(mp.path(cfg,"fl2va"))
    return spec

def metal(s,dest,tmp):
    ref=s["mode"]=="ref2v"
    model=g.model_view(tmp,ref,s)
    env={"STARGATE_RENDER_"+k.upper():str(s[k]) for k in ("width","height","steps","seed","frames","first","last","lora","strength") if k in s}
    env.update(STARGATE_RENDER_SHADERS=str(g.BIN.parent.parent/"Resources"),STARGATE_RENDER_LOW_DISK=str(int(g.shutil.disk_usage(dest).free<8*GIB)))
    def sound(path,key):
        out=tmp/(key+".wav")
        ff("-i",path,"-vn","-t",str(s["frames"]/24+0.1),"-ar","48000","-ac","2",out)
        env["STARGATE_RENDER_"+key]=str(out)
    for i,(mov,a) in enumerate(s["videos"]):
        out=tmp/f"v{i}.mp4"
        ff("-i",mov,"-t",str(s["frames"]/24),"-map","0:v:0","-an","-vf","fps=24,scale=w='min(iw,1344)':h='min(ih,1344)':force_original_aspect_ratio=decrease:force_divisible_by=2","-c:v","libx264","-pix_fmt","yuv420p","-crf","14",out)
        env[f"STARGATE_RENDER_VIDEO{i}"]=str(out)
        if a:sound(a,"BOUND"+str(i))
    for i,a in enumerate(s["sounds"]):sound(a,"SOUND"+str(i))
    if s.get("soundtrack"):sound(s["soundtrack"],"AUDIO")
    say("STAGE Metal · 检查统一内存和模型")
    g.run([g.BIN,"render",model,dest/"native.mp4",s["prompt"],*s["images"]],env)

def work(data,dest):
    dest=Path(dest)
    s=resolve(data)
    if "model" in s:say("MODEL "+s["model"])
    if s["backend"]=="mlx":return images_backend.render(s,dest)
    if "clip" in s:say("ENCODER "+s["clip"])
    if data["params"].get("duration_mode")=="auto":say(f"PLAN 自动时长 · {s['seconds']:.3g} 秒 · {s['frames']} 帧采样")
    g.room(dest,(5 if s["quality"]=="4k" else 3)*GIB)
    with g.model_lock(),tempfile.TemporaryDirectory(dir=dest,prefix=".scratch-") as scratch:
        if s["backend"]=="metal":metal(s,dest,Path(scratch))
        else:
            require(PY.is_file(),"请设置 STARGATE_PYTHON 为已安装 PyTorch 的 Python 路径")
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
        if s["mode"]=="viggle_2x" or (s["quality"]=="native" and s["mode"]=="viggle"):
            require(g.probe(source)[0],"未生成有效视频")
            os.link(source,dest/"video.mp4")
        else:g.export(source,dest/"video.mp4",s["quality"],s.get("seconds") or g.probe(source)[1],s.get("soundtrack"))
if __name__=="__main__":
    signal.signal(signal.SIGTERM,g.stop)
    try:work(json.load(sys.stdin),sys.argv[1])
    except Exception as e:say("ERROR "+str(e));sys.exit(1)
