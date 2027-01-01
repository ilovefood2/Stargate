"""Translate a reviewed Stargate job to the pinned native Linux runner."""
import hashlib
import json
from pathlib import Path
import secrets
import pipeline as g
from pipeline import require
import tela_worker as worker

EXTRA=json.loads(Path(__file__).with_name("tela_models.json").read_text())
GPUS={"colab":("L4","G4","A100","H100"),"modal":("L4","L40S","A100","H100","H200"),
      "runpod":("4090","A100","H100","H200"),
      "deepinfra_ssh":("A100","H100","H200","L4","L40S","3090","4090","5090","A6000")}
GPUS["hyperstack"]=GPUS["deepinfra_ssh"]+("L40","RTX PRO 6000")
OPTIONS={
    "sm80":"off build","sm90":"off build","warm":"off 90",
    "model":"workbench singularity_v3 int4 nvfp4",
    "text":"int8 int4 plato2 plato4 plato8",
    "image":"h3 ideogram",
    "size":"canvas 2048x2048 4096x4096 4096x2304 2304x4096",
    "snapback":"off on","spark":"off on","topk":"0.2 0.35 0.5",
    "steps":"off reuse tea taylor reuse+tea reuse+taylor liteca",
    "refs":"off auto dna","tokens":"full pcrg","spectral":"off on speed",
    "residency":"auto keep park","blend":"chain pin warmup average","rope":"local global",
    "adapter":"workbench anyflow pika","upscale":"seed3 seed7",
    "facefix":"off on","diffusion":"auto on off",
    "checkpoint":"0 1 2 3 4 6 8 10 12 15 20","phase":"preview resume",
    "licensed":"no yes","sampler":"workbench euler lcm piflow res_2s euler_ancestral res_multistep dpmpp_2m dpmpp_2m_sde er_sde dpmpp_3m_sde"
}


def options(raw,mode):
    import cloud,ssh_node
    clean=raw.copy()
    opts=clean.pop("tela")
    require(type(opts) is dict and set(opts)<=set(OPTIONS),"tela 设置无效")
    require(opts.get("model")!="singularity","旧任务指定 Singularity 1.3，请明确选择 V3 后再提交")
    provider=clean["provider"]
    require(clean.get("gpu") in GPUS.get(provider,()),"tela 需要指定兼容 GPU · "+", ".join(GPUS.get(provider,())))
    require(not clean.get("fallback") and not clean.get("backups"),"tela 不支持自动切换 GPU")
    require(cloud.status()["installed"].get(provider),"请先安装 StargateRuntime/cloud-env 客户端")
    if provider in ssh_node.PROVIDERS:
        cfg=ssh_node.options(clean)
        node=ssh_node.saved(provider)
        require(node and node["id"]==cfg["node_id"] and
                any(c["index"]==cfg["index"] and c["driver"]>=570 for c in node["cards"]),
                "tela 需要 NVIDIA 570 或更新版驱动，请重新验证 SSH 节点")
    else:cfg=cloud.options(clean,mode,native=True)
    values={}
    for key,choices in OPTIONS.items():
        value=opts.get(key,choices.split()[0])
        require(value in choices.split(),"tela 参数无效 · "+key)
        values[key]=value
    require((values["sm80"]=="build")==(cfg["gpu"]=="A100"),
            "使用 A100 原生 tela 请单独开启源码编译和自检，其他显卡请选择关闭")
    hopper=cfg["gpu"] in ("H100","H200")
    require((values["sm90"]=="build")==hopper,
            "使用 H100 / H200 原生 tela 请开启 SM90 实验编译和自检，其他显卡请选择关闭")
    if hopper:
        require(values["model"]!="nvfp4","H100 / H200 请使用 INT8 或 W4A8，NVFP4 需要 Blackwell")
    if values["warm"]=="90":
        require(hopper and provider in ssh_node.PROVIDERS and cfg["cache"],
                "跨任务显存驻留需选择 SSH 的 H100 / H200 并开启跨任务模型缓存")
        require(values["residency"]!="park" and values["checkpoint"]=="0" and
                mode in ("ref2v","t2v","i2v","flf2v","viggle"),
                "显存驻留仅支持常规 H3 视频，请关闭断点并取消 park")
        values["residency"]="keep"
    cfg["tela"]=values
    return cfg


def image_job(p,media,t):
    import image_models as im
    text=p["prompt"].strip()
    require(0<len(text)<=5000 and "\0" not in text,"请检查图片提示词")
    paths=p.get("sources",[]) or ([p["source"]] if p.get("source") else [])
    require(isinstance(paths,list) and len(paths)<=10 and
            all(isinstance(x,str) and x.lower().endswith((".png",".jpg",".jpeg",".webp")) for x in paths),
            "仅支持 0–10 张图片")
    require(not p.get("auto_mask"),"tela 请使用手动蒙版")
    refs=[media(x) for x in paths]
    w,h=(p["width"],p["height"]) if t["size"]=="canvas" else map(int,t["size"].split("x"))
    ideo=t["image"]=="ideogram"
    engine=p.get("image_engine")
    if engine is not None:
        require(engine==("ideogram" if ideo else "h3"),
                "图片模型与原生 tela 配置不一致，请选择对应模型或关闭 tela；不会替换成其他模型")
    require(all(type(v) is int and 256<=v<=(2048 if ideo else 4096) and not v%32 for v in (w,h)),
            "tela 画布需为 32 的倍数，Ideogram 最大 2048")
    seed=p.get("seed",-1)
    require(type(seed) is int and -1<=seed<2**31,"图片种子无效")
    seed=secrets.randbelow(2**31) if seed<0 else seed
    p.update(seed=seed,width=w,height=h)
    strength=p.get("image_strength")
    if strength is None and p.get("edit_strength",1)!=1:strength=p["edit_strength"]
    require(strength is None or (len(refs)==1 and type(strength) in (int,float) and .05<=strength<=1),
            "重绘强度需要一张底图")
    steps=p["steps"]
    require(type(steps) is int and 2<=steps<=80,"请检查步数")
    cfg=p.get("guidance",1)
    negative=p.get("negative_prompt","")
    require(type(cfg) in (int,float) and 1<=cfg<=6 and isinstance(negative,str) and len(negative)<=4000 and
            (not ideo or (cfg==1 and not negative)),"Ideogram 请用 CFG 1，关闭负面提示词")
    return dict(mode="image",backend="ideogram" if ideo else "h3_image",image_engine="ideogram" if ideo else "h3",seed=seed,width=w,height=h,frames=1,
                sources=refs,prompt=text,steps=steps,sampler="euler",cfg=cfg,negative_prompt=negative,
                image_strength=strength,composite=im.manual_mask(p,refs,media))


def resolve(data,media):
    import jobs as j,colab_workbench as wb,swap
    p=data["params"]
    mode=p["mode"]
    cfg=options(data["cloud"],mode)
    t=dict(cfg["tela"])
    # Echo all UI values in the reviewed config. Omit only inactive new
    # switches from the worker plan to keep prior checkpoint IDs stable.
    for key in ("sm90","warm"):
        if t[key]=="off":t.pop(key)
    t.update(quant="int8",checkpoint=int(t["checkpoint"]))
    require(not data.get("auto_relay"),"tela 请在生成后单独选择超分")
    image=mode=="image"
    scale=mode in ("metal_scale","viggle_2x")
    if image:s=image_job(p,media,t)
    else:
        require(mode in ("t2v","i2v","flf2v","ref2v","viggle","metal_scale","viggle_2x"),"不支持此工作流")
        if mode=="viggle":require(p.get("swap_engine") in ("metal","viggle"),"请指定换人引擎")
        s=j.resolve(dict(params=p,model=data.get("model","")),remote=True)
    cat=wb.CATALOG
    weights={}
    local={}
    def add(key,path):
        row=wb.source_for(path)
        require(row.get("sha256") and not row.get("merge"),"该权重需要转换，暂不能用于 tela")
        weights[key]=row
        if not wb.is_virtual(path):local[str(path)]=row["sha256"]
    count=1
    remake=s["mode"]=="viggle"
    ideo=image and t["image"]=="ideogram"
    if scale:
        if mode=="viggle_2x":
            info,length,track=g.relay_probe(s["source"])
            require(info and length<=120 and info["width"]*info["height"]<=1920*1080,"RelayVSR 支持 120 秒以内、1080p 以下素材")
            s.update(width=info["width"]*2,height=info["height"]*2,seconds=length,frames=round(length*24),audio=track,fps="24",slot="relay")
            weights.update(base=cat["relay"],video=cat["decoder"])
        else:
            require(s["slot"]=="seedvr2" and s["width"]==2*s["w"] and s["height"]==2*s["h"],"tela 请选 SeedVR2 ×2")
            weights.update(base=EXTRA[t["upscale"]],video=cat["seed_vae"])
        s["seed"]=42
    elif ideo:
        if p.get("image_engine")=="ideogram":
            from ssh_node import PROVIDERS
            require(cfg["provider"] in PROVIDERS and p.get("license_use_confirmed") is True
                    and p.get("license_use")=="ideogram_permitted",
                    "Ideogram 云端需要已验证 SSH 节点及已阅读非商业模型许可确认")
        require(t["licensed"]=="yes" and cfg["cache"],"Ideogram 需在远端持久缓存内预置已获授权的三份权重，并确认就绪")
        weights.update(base=EXTRA["ideo"],clip=EXTRA["ideo_clip"],video=EXTRA["flux"])
    else:
        if t["text"].startswith("plato"):
            size=t["text"][-1]
            weights["key"]=EXTRA["key"+size]
            weights.update({k:v for k,v in EXTRA.items() if k.startswith("q"+size+"_")})
        else:weights["clip"]=EXTRA["text4"] if t["text"]=="int4" else cat["clip_int8"]
        if image:weights["video"]=cat["h3_still_vae"]
        else:weights.update(video=cat[j.VIDEO],audio=cat[j.AUDIO])
        ref=s["mode"]=="ref2v"
        variant=t["model"]
        if remake:
            require(variant=="workbench","Viggle Remake 使用独立 INT8 权重，请选择工作台模型")
            n=s["swap"]["count"]
            s.update(width=s["swap"]["width"],height=s["swap"]["height"],frames=n+(5-n)%17,
                     steps=6,sampler="euler",sounds=[],videos=[])
            weights["base"]=EXTRA["remake"]
        elif variant in ("int4","nvfp4"):
            require(variant!="nvfp4" or cfg["gpu"] in ("G4","5090"),"NVFP4 需要 G4 或 RTX 5090")
            t["quant"]="w4a8" if variant=="int4" else "nvfp4"
            weights["base"]=EXTRA[("image" if image else "ref2va" if ref else "fl2va")+"_"+variant]
        elif image:weights["base"]=cat["h3_still"]
        elif variant=="singularity_v3":
            require(ref,"Singularity 只适用于 Ref2VA")
            weights["base"]=EXTRA["singularity"]
        else:
            name=data["model"]
            if name in (j.FL,j.FL_INT8,j.REF,j.REMIX_REF,j.SINGULARITY):
                weights["base"]=cat[j.FL_INT8 if name==j.FL else name]
            else:
                require(not s.get("flash") and str(s["model"]).endswith(".safetensors"),
                        "tela 请选择标准 H3、Remix、Singularity 或独立量化方案")
                add("base",s["model"])
                require("int8" in weights["base"]["file"].lower(),"自定义主模型需要公开的 H3 INT8 权重")
        if s.get("lora"):
            require(t["adapter"]=="workbench","使用独立适配器前请关闭工作台主 LoRA")
            require(p.get("lora_name")!=j.FUSION8 or variant=="workbench","Fusion 8 需要原版 Ref2VA INT8")
            add("adapter",s["lora"])
            if p.get("lora_name") in (j.PI2,j.PI4):s["sampler"]="piflow"
        elif not image and t["adapter"]!="workbench":
            require(not remake,"Viggle Remake 不使用额外加速器")
            if t["adapter"]=="anyflow":
                require((ref or mode=="t2v") and s["steps"] in (4,6,8),"AnyFlow 2.0 仅支持参考生成、文生视频 4/6/8 步")
                weights["adapter"]=EXTRA["anyflow_ref2va" if ref else "anyflow_t2va"]
                s["sampler"]="euler"
                if s["steps"]==4:s["sigmas"]="1,0.968944,0.905660,0.705882,0" if ref else "1,0.967742,0.9,0.666667,0"
            else:
                require(s["steps"]==6,"Pika 请设为 6 步")
                weights["adapter"]=cat[j.PIKA if ref else "pika_h3_flex_fl2va_v1_bf16.safetensors"]
                s["pika"]=s["sampler"]="lcm"
            s["strength"]=1
        for i,(path,_) in enumerate(s.get("extra_loras",[])):add("extra%d"%i,path)
        if s.get("refine"):weights["refine"]=cat["latent2x"]
        if s.get("control"):
            c=s["control"]
            require(not c["edges"] and not ("mask" in c and "hint" in c),"tela 请选择独立蒙版或已处理的控制图")
            if "hint" in c:weights["control"]=cat["control"]
        if s.get("swap") and not remake:
            count=len(list(swap.windows(s["swap"]["count"],s["swap"]["window"])))
        if s.get("longform"):
            plan=s["longform"]
            count=len(plan["parts"])
            if t["blend"]!="chain":
                require(not plan.get("follow") and not plan.get("video_slots") and len(plan["prompts"])==1,
                        "原生窗口使用统一提示词和固定参考，逐窗设置请选择分段衔接")
                t.update(window=p["longform"]["window"],overlap=p["longform"]["overlap"])
                s.pop("longform")
                s["frames"]+=(5-s["frames"])%17
                count=1
    if t["facefix"]=="on" or t["diffusion"]!="auto":
        require(not ideo and not scale and (s.get("composite") or (s.get("control") or {}).get("mask")) and
                not any(s.get(k) for k in ("swap","first","last","guides","pins","refine","longform")) and
                not t.get("window") and t["spectral"]=="off",
                "FaceFix 和差分扩散需 H3 底图与蒙版，请关闭首尾帧、分窗、光谱和二采")
    if not scale:
        if t["sampler"]!="workbench":s["sampler"]=t["sampler"]
        check(s,t,ideo)
    names={k:Path(row["file"]).name for k,row in weights.items()}
    if image:s["model"]=names["base"]
    s=dict(s,backend="cloud",local_backend=s["backend"],workbench=True,cloud=cfg,tela=t,weights=weights,
           weight_names=names,windows=count,local_files=local,auto_relay=False)
    if t["checkpoint"]:
        require(not scale and not image and count==1 and s["mode"] in ("ref2v","t2v","i2v","flf2v") and
                not any(s.get(k) for k in ("swap","refine","control","finish_op","longform","soundtrack"))
                and not t.get("window") and t["spectral"]=="off" and t["checkpoint"]<s["steps"] and
                t["steps"]=="off" and s["sampler"]=="euler","断点需要单段 Euler、关闭步缓存和光谱、无续写或二采，断点小于总步数")
        key=dict(params=p,model=data.get("model"),weights=weights,files=wb.stamp(s)["files"],
                 tela={k:v for k,v in t.items() if k!="phase"})
        token=hashlib.sha256(json.dumps(key,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        s["state"]=str(g.RUNTIME/"tela-checkpoints"/(token+".safetensors"))
        if t["phase"]=="resume":
            path=Path(s["state"])
            require(path.is_file() and not path.is_symlink() and not path.parent.is_symlink(),
                    "未找到匹配的断点，请复用预览参数、种子和素材")
            validate_state(path)
    return s


def validate_state(path):
    """Reject incomplete or incompatible native AV tensors before another GPU is rented."""
    import math
    try:
        with path.open("rb") as f:
            n=int.from_bytes(f.read(8),"little")
            if not 0<n<=1024*1024:raise ValueError
            header=json.loads(f.read(n))
        if header.pop("__metadata__")["format"]!="tela_av_latent_v1":raise ValueError
        if set(header) not in ({"video","audio_state"},{"video","audio","audio_state"}):raise ValueError
        offset=0
        for name,info in sorted(header.items(),key=lambda item:item[1]["data_offsets"][0]):
            shape=info["shape"]
            if info["dtype"]!="F32" or not (1<=len(shape)<=4 and all(type(v) is int and v>0 for v in shape)):
                raise ValueError
            end=offset+4*math.prod(shape)
            if info["data_offsets"]!=[offset,end]:raise ValueError
            offset=end
        if path.stat().st_size!=8+n+offset or len(header["video"]["shape"])!=4:raise ValueError
    except (KeyError,ValueError,TypeError,OSError,IndexError,AttributeError,RecursionError) as exc:
        raise ValueError("tela 音视频断点不完整，请重新生成预览") from exc


def check(s,t,ideo):
    require(not any(s.get(k) for k in ("dials","chain","live_preview","ref_pixels")),
            "tela 请关闭 Dial、镜头树、逐步预览和参考图预算")
    method=s["sampler"]
    require(method in OPTIONS["sampler"].split()[1:],"tela 不支持此采样器，请在计算资源选择其他采样器")
    require(s.get("cfg",1)==1 or s.get("negative_prompt","").strip(),"tela 使用 CFG > 1 时必须填写负面提示词")
    if ideo:
        require(method=="euler","Ideogram 需要 Euler")
        return
    window=t.get("window")
    if window or s.get("control"):
        require(t["steps"]==t["refs"]=="off" and t["tokens"]=="full" and t["spectral"]=="off" and s.get("cfg",1)==1,
                "原生窗口与控制任务请关闭步缓存、DnA 和光谱，选择完整参考及 CFG 1")
    if t["tokens"]!="full":require(len(s.get("videos",[]))<=1,"PCRG 最多一段参考视频")
    if t["steps"]=="liteca":
        require(s["steps"]>=10 and method in ("euler","dpmpp_2m","res_multistep","res_2s"),"LiteCa 需要 10 步以上确定性 ODE 采样")
    if t["spectral"]!="off":
        require(not any(s.get(k) for k in ("swap","longform","finish_op","refine","composite","image_strength")) and
                method in ("lcm","euler","piflow","res_multistep","dpmpp_2m"),"该模式或采样器与光谱不兼容")
