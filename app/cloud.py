"""Stargate's paid renders are explicit and scoped to one reviewed video."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import threading
import time
import zipfile

import pipeline as g
import ssh_node
import colab_account
import colab_public
import colab_web
import colab_lease
from pipeline import require

BIN = g.RUNTIME / "cloud-env/bin"
PROVIDERS = {"colab": colab_account.SUPPORTED, "runpod": ("H200", "H100", "A100"),
             "modal": ("H200", "H100", "A100")}
PROFILES = {"pi4": "pi-H3 1.5", "fl4": "FL2VA Turbo", "ref4": "Ref2VA Turbo"}
LOCK = threading.Lock()
PENDING = {}


def status():
    import tela
    return {"tela_gpus":tela.GPUS, "workbench":True,"colab_runtime":colab_lease.public(),"colab_default":colab_account.DEFAULT,
            "colab_high_ram":colab_account.HIGH_RAM,"ssh":ssh_node.status(),
            "hyperstack":ssh_node.status("hyperstack"),"installed": {k: all(os.access(BIN / tool, os.X_OK) for tool in ("python", name))
                          for k, name in (("colab", "colab"), ("runpod", "rp"), ("modal", "modal"),("deepinfra","python"),("deepinfra_ssh","python"),("hyperstack","python"))},
            "tools": str(BIN), "gpus": PROVIDERS}


def colab_query(*action):
    try:
        out=subprocess.run(colab_account.helper(BIN/"python",*action),stdin=subprocess.DEVNULL,env=g.CLEAN,
                           capture_output=True,text=True,timeout=42)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError("无法验证 Colab 连接，请检查网络及登录状态。") from None
    return colab_account.parse(out.returncode,out.stdout)


def web_query(*action):
    require(not colab_lease.read(),"请先释放 Stargate 保留的环境，再连接网页环境")
    try:
        out=subprocess.run(colab_web.helper(BIN/"python",*action),stdin=subprocess.DEVNULL,env=g.CLEAN,
                           capture_output=True,text=True,timeout=38)
        result=json.loads(out.stdout)
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("访问 Colab 网页环境失败，请检查登录和网络") from None
    require(not out.returncode and result.get("connected") is True,
            colab_web.ERRORS.get(result.get("reason"),"请登录与网页相同的 Colab 账号并确认连接"))
    return result


def probe_web_runtime(body):
    """Read-only, exact-target check. Accept neither notebook code nor an endpoint URL."""
    require(isinstance(body,dict) and set(body)=={"ref","gpu"} and
            isinstance(body["ref"],str) and re.fullmatch(r"[0-9a-f]{64}",body["ref"]) and
            body["gpu"] in colab_account.SUPPORTED,"请选择 L4 或以上的网页会话")
    target=web_query("probe",body["ref"],body["gpu"])["runtime"]
    require(target.get("ref")==body["ref"] and target.get("gpu")==body["gpu"] and
            (colab_account.valid_shape(body["gpu"],target.get("shape")) or
             colab_web.manual_ram(body["gpu"],target.get("shape"))),
            "网页环境或内存规格已变化，请重新扫描")
    return dict(ready=True,ref=body["ref"],gpu=body["gpu"],shape=target["shape"])


def public_query(action,project,item=None):
    require(colab_public.project_id(project),"请输入有效的 Google Cloud 项目 ID")
    try:
        out=subprocess.run(colab_public.helper(BIN/"python",action,project),env=g.CLEAN,
                           input=json.dumps(item) if item else "",capture_output=True,text=True,timeout=55)
        data=json.loads(out.stdout)
        if not isinstance(data,dict):raise ValueError()
    except (OSError,subprocess.TimeoutExpired,ValueError):
        raise ValueError("无法连接 Colab 公共 API，请检查登录和网络") from None
    if out.returncode or data.get("reason"):
        raise ValueError(str(colab_public.Error(data.get("reason"))))
    return data


def check_project(body):
    require(isinstance(body,dict) and set(body)=={"project"},"请只填写配额项目 ID")
    require(not colab_lease.read(),"请先处理 Stargate 保留的 Colab 环境")
    info=public_query("check",body["project"])
    require(info.get("connected") is True and type(info.get("assignments")) is int
            and isinstance(info.get("eligible"),list),"无法核实 Colab 公共 API 的显卡资格")
    return dict(connected=True,eligible=colab_account.devices(info["eligible"]),assignments=info["assignments"],
                active=[card for card in info.get("active",[]) if card in colab_account.KNOWN])


def balance():
    return colab_query("usage")


def matches_runtime(item):
    current=colab_query("shape",item["name"])
    return (current.get("identity")==item["identity"] and current.get("gpu")==item["gpu"]
            and colab_account.valid_shape(item["gpu"],current.get("shape")))


def check_colab():
    info=balance()
    item=colab_lease.read()
    if item and "public_project" not in item and info.get("connected"):
        info["retained"]=dict(name=item["name"],verified=matches_runtime(item))
    return info


def release_colab(name):
    with colab_lease.exclusive():
        item=colab_lease.read()
        require(item and item["name"]==name,"Colab 环境已变化，请重新打开计算资源")
        colab_lease.save(item,"check")
        if "public_project" in item:
            result=public_query("release",item["public_project"],item)
            require(result.get("released") is True,"未确认公共 API 环境已释放，请检查 Colab 会话")
            colab_lease.clear(item)
            return dict(ok=True,absent=bool(result.get("absent")))
        try:
            result=colab_query("release",name,item["identity"])
        except ValueError:
            raise ValueError("未确认释放，请核对 Colab 登录和活动会话，再重试") from None
        require(not result.get("mismatch"),"Colab 会话标识已变化，未停止任何环境，请检查控制台")
        require(result.get("released") is True,"未确认释放，请检查 Colab 活动会话后重试")
        colab_lease.clear(item)
        return dict(ok=True,absent=bool(result.get("absent")))


def options(raw, mode, *, native=False):
    require(type(raw) is dict and set(raw) <= {"provider","gpu","profile","cache","minutes","rate","high_ram","keep","reuse","web","web_ram_confirmed","fallback","backups","public_project"},
            "云端配置无效")
    provider = raw.get("provider")
    require(provider in PROVIDERS, "请选择云平台")
    gpu = raw.get("gpu",colab_account.DEFAULT if provider=="colab" else "auto")
    if gpu=="auto" and provider!="colab":
        gpu="H100"
    if native:
        import tela
        require(gpu in tela.GPUS.get(provider,()),"该平台的 tela 不支持所选 GPU")
    else:
        require(gpu in PROVIDERS[provider] or (provider=="colab" and gpu=="auto"), "该平台不支持所选 GPU")
    profile = raw.get("profile","auto")
    if native or profile=="workbench" or provider=="colab" and profile=="auto":
        profile="workbench"
    if profile == "auto":
        profile = "ref4" if mode == "ref2v" else "pi4"
    require(native or profile=="workbench" or (profile in PROFILES and (profile=="ref4") == (mode=="ref2v")), "参考生成需使用 Ref2VA，其余模式请选择 FL2VA 或 pi-H3")
    max_minutes=120
    minutes=raw.get("minutes",max_minutes if provider=="colab" else 45)
    rate,cache=raw.get("rate",0),raw.get("cache",False)
    require(type(minutes) is int and 5<=minutes<=max_minutes and type(cache) is bool
            and type(rate) in (int,float) and 0<=rate<=10000, "请检查 GPU 时限和费率")
    cfg=dict(provider=provider,gpu=gpu,profile=profile,cache=cache,minutes=minutes,rate=rate)
    if "public_project" in raw:
        require(provider=="colab" and profile=="workbench" and gpu!="auto" and
                not cache and not raw.get("keep") and colab_public.project_id(raw["public_project"]) and
                not set(raw).intersection({"fallback","web","web_ram_confirmed","reuse","backups"}),
                "公共 API 需选择指定显卡和配额项目，单次使用后自动释放")
        cfg["public_project"]=raw["public_project"]
    if provider=="colab":
        # High-RAM is mandatory where selectable. Fixed shapes have no switch.
        selectable=gpu=="auto" or gpu in colab_account.HIGH_RAM
        require(raw.get("high_ram",selectable) is selectable,
                "Colab 可选内存的显卡必须使用 High-RAM，其余显卡使用平台固定规格")
        cfg["high_ram"]=selectable
        keep=raw.get("keep",False)
        require(type(keep) is bool and (not keep or profile=="workbench"),"保留环境仅适用于 Colab 工作台")
        cfg["keep"]=keep
        fallback=raw.get("fallback",False)
        require(type(fallback) is bool and (not fallback or (profile=="workbench" and "web" not in raw)),
                "备用显卡只适用于 Stargate 新建的 Colab 工作台环境")
        if fallback:cfg["fallback"]=True
        if "backups" in raw:
            backups=raw["backups"]
            require(fallback and isinstance(backups,list) and all(x in colab_account.SUPPORTED and x!=gpu for x in backups)
                    and len(backups)==len(set(backups)),"备用显卡清单无效")
            cfg["backups"]=backups
        if "web" in raw:
            require(keep and "reuse" not in raw and gpu!="auto" and isinstance(raw["web"],str)
                    and re.fullmatch(r"[0-9a-f]{64}",raw["web"]),"请重新选择 Colab 网页环境")
            cfg["web"]=raw["web"]
        if "web_ram_confirmed" in raw:
            require("web" in cfg and gpu=="A100" and raw["web_ram_confirmed"] is True,
                    "请在网页确认所选 A100 的 High-RAM 开关")
            cfg["web_ram_confirmed"]=True
        if "reuse" in raw:
            require(keep and type(raw["reuse"]) is str and re.fullmatch(r"sg[0-9a-f]{12}",raw["reuse"]),
                    "Colab 会话标识无效")
            cfg["reuse"]=raw["reuse"]
    else:require(not {"high_ram","keep","reuse","web","web_ram_confirmed","fallback","backups"}.intersection(raw),"该平台不支持 Colab 内存或环境设置")
    return cfg


def resolve(data, media):
    p = data["params"]
    mode = p["mode"]
    raw = data["cloud"]
    if p.get("image_engine")=="moss":
        require(mode=="image" and not p.get("character_sheet") and isinstance(raw,dict)
                and raw.get("provider") in (*PROVIDERS,*ssh_node.PROVIDERS) and "tela" not in raw,
                "MOSS-Image 需要标准 CUDA 节点，不能使用托管 API 或原生 tela")
    if p.get("character_sheet"):
        import character_sheet
        character_sheet.cloud_config(p,raw)
    if mode=="image" and p.get("image_engine")=="ideogram":
        require(isinstance(raw,dict) and raw.get("provider") in ssh_node.PROVIDERS
                and isinstance(raw.get("tela"),dict) and raw["tela"].get("image")=="ideogram",
                "云端 Ideogram 请选择 Hyperstack 或 DeepInfra SSH、原生 tela 和 Ideogram 权重")
    import jobs
    if data.get("model")==jobs.REF_BF16 or p.get("clip_name")==jobs.CLIP_BF16:
        require(isinstance(raw,dict) and raw.get("provider") in (*PROVIDERS,*ssh_node.PROVIDERS) and "tela" not in raw,
                "BF16 高清需要标准 CUDA 引擎")
        provider=raw["provider"]
        require(status()["installed"][provider],"请安装 cloud-env 客户端")
        cfg=ssh_node.options(raw) if provider in ssh_node.PROVIDERS else options(dict(raw,profile="workbench"),mode)
        import colab_workbench as wb
        return wb.resolve(data,cfg)
    if "magi_refine_source" in p or mode=="magi2":
        import magi
        require(isinstance(raw,dict) and raw.get("provider") in (*PROVIDERS,*ssh_node.PROVIDERS) and not raw.get("tela"),
                "MAGI-2 需要标准 CUDA 执行环境，当前引擎没有相应的采样器")
        provider=raw["provider"]
        cfg=ssh_node.options(raw) if provider in ssh_node.PROVIDERS else options(dict(raw,profile="workbench"),mode)
        return magi.resolve(data,media,cfg) if mode=="magi2" else magi.refine(data,cfg)
    import video_models as vm
    if data.get("model") in vm.SULPHUR_MODELS or mode=="diffusers_video":
        require(isinstance(raw,dict) and raw.get("provider") in (*PROVIDERS,*ssh_node.PROVIDERS) and "tela" not in raw,
                "此模型需要标准 CUDA 节点，请关闭原生 tela")
        provider=raw["provider"]
        require(status()["installed"][provider],"请安装 cloud-env 客户端")
        cfg=ssh_node.options(raw) if provider in ssh_node.PROVIDERS else options(dict(raw,profile="workbench"),mode)
        if mode=="diffusers_video":return vm.resolve(data,media,cfg)
        vm.check_cloud(cfg,"sulphur_bf16" if data["model"] in vm.SULPHUR_BF16 else "sulphur")
        import colab_workbench as wb
        return wb.resolve(data,cfg)
    if isinstance(raw,dict) and "tela" in raw:
        import tela
        return tela.resolve(data,media)
    if isinstance(raw,dict) and raw.get("provider") in ssh_node.PROVIDERS:
        import colab_workbench as wb
        require(status()["installed"][raw["provider"]],"请安装 cloud-env 客户端")
        return wb.resolve(data,ssh_node.options(raw))
    if isinstance(raw,dict) and raw.get("provider")=="deepinfra":
        import colab_workbench as wb
        require(set(raw)<={"provider","minutes","resolution"} and type(raw.get("minutes")) is int
                and 5<=raw["minutes"]<=120,"DeepInfra 参数无效")
        require(status()["installed"]["deepinfra"],"请安装云端客户端")
        return wb.resolve(data,dict(raw,profile="hosted",gpu="API",rate=0,cache=False))
    if isinstance(raw,dict) and raw.get("provider") in ("runpod","modal") and (
            raw.get("profile")=="workbench" or mode in ("image","metal_scale","viggle_2x","viggle")):
        import colab_workbench as wb
        require(status()["installed"][raw["provider"]],"请安装 cloud-env 客户端")
        return wb.resolve(data,options(dict(raw,profile="workbench"),mode))
    if isinstance(raw,dict) and raw.get("provider")=="colab" and raw.get("profile","auto") in ("workbench","auto"):
        import colab_workbench as wb
        require(status()["installed"]["colab"],"请先安装 Colab 客户端")
        require("public_project" not in raw or not data.get("auto_relay"),
                "公共 API 每次仅申请一台 GPU，请取消自动 RelayVSR，成片后可单独确认超分")
        return wb.resolve(data,options(raw,mode))
    require(mode in ("t2v","i2v","flf2v","ref2v"),"云端仅支持文生视频、首帧、首尾帧和图片参考。请切换到本地处理其他任务。")
    require(not data.get("auto_relay") and not any(p.get(k) for k in (
        "longform","finish_op","refine","live_preview","guides","control","cfg","negative_prompt",
        "extra_loras","dials","refmods","ref_mods","sigmas","audio_shift","prompt_only_images","reuse","tela_curve")),
        "请关闭长片、后期、预览、额外引导与自定义采样，或改用本地 Mac")
    cfg = options(data["cloud"], mode)
    require(status()["installed"][cfg["provider"]], "缺少云端客户端，请安装 StargateRuntime/cloud-env")
    prompt = p["prompt"].strip()
    require(0<len(prompt)<=8000 and "\0" not in prompt, "请输入提示词，最多 8000 字")
    w,h = p["width"],p["height"]
    require(all(type(x) is int and 128<=x<=2048 and x%32==0 for x in (w,h))
            and w*h<=1344*768 and max(w,h)<=4*min(w,h),"云端画布需为 32 的倍数，最多 1344 × 768 像素总量")
    seconds = float(p["seconds"])
    require(.2<=seconds<=15.1, "云端单镜最长 15 秒，请使用分镜")
    n = max(5,round(24*seconds))
    seed = p.get("seed",-1)
    require(type(seed) is int and -1<=seed<2**31, "种子超出范围")
    if seed<0:
        seed = p["seed"] = secrets.randbelow(2**31)
    quality,crf = p.get("quality","1080"),p.get("crf",14)
    require(quality in ("native","1080","60","4k","fit24","fit60") and crf in (0,8,12,14,16,20), "导出参数无效")
    slots = {}
    if mode=="i2v" or (mode=="flf2v" and p.get("image_path")):
        slots["first"] = p.get("image_path")
    if mode=="flf2v":
        slots["last"] = p.get("last_image_path")
    if mode=="ref2v":
        refs = p["refs"]
        require(not refs.get("videos") and not refs.get("audios") and
                isinstance(refs.get("images"),list) and 1<=len(refs["images"])<=9,
                "云端 Ref2VA 支持 1–9 张参考图。视频和音频参考请在本地处理。")
        slots = {"ref%d"%i:v for i,v in enumerate(refs["images"])}
    images = {}
    for slot,key in slots.items():
        path = Path(media(key))
        require(path.suffix.lower() in (".jpg",".jpeg",".png",".webp",".bmp",".tiff",".heic"), "云端只接收静态照片")
        images[slot] = str(path)
    audio = None
    if p.get("soundtrack"):
        audio = media(p["soundtrack"])
        require(g.probe(audio)[2],"所选文件没有音轨")
    return dict(mode=mode,backend="cloud",cloud=cfg,prompt=prompt,seed=seed,width=w,height=h,
                seconds=n/24,frames=n+(5-n)%17,quality=quality,crf=crf,mute=bool(p.get("mute")),
                soundtrack=audio,images=images)


def hashes(spec):
    if spec.get("workbench"):
        import colab_workbench as wb
        return wb.stamp(spec)
    result = {}
    for key,file in spec["images"].items():
        path = Path(file)
        require(path.stat().st_size<=64*1024**2, "单张参考照片不能超过 64 MiB")
        result[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def prepare(body, media):
    import duration
    timing = duration.apply(body["params"],media)
    spec = resolve(body,media)
    if spec.get("character_sheet"):
        import character_sheet
        character_sheet.check_references(spec)
    account=None
    storage=None
    if spec["cloud"]["provider"] in ssh_node.PROVIDERS and any(
            row.get("gated") for row in spec.get("weights",{}).values()):
        ssh_node.licensed_preflight(spec["cloud"],spec)
    if spec["cloud"]["provider"] in ssh_node.PROVIDERS and ssh_node.storage_kind(spec):
        storage=(ssh_node.storage_preflight(spec["cloud"],spec) if spec.get("magi") or ssh_node.storage_kind(spec)=="workspace"
                 else ssh_node.storage_preflight(spec["cloud"]))
    if spec["cloud"]["provider"]=="colab":
        config=spec["cloud"]
        if config.get("fallback") and config.get("keep") and "backups" not in config:
            held=colab_lease.read()
            if held:config["gpu"]=held["gpu"]
        item=colab_lease.match(config)
        if config.get("public_project"):
            checked=check_project(dict(project=config["public_project"]))
            require(checked["assignments"]==0,"已有活动会话，请先在 Colab 管理会话中核对")
            require(config["gpu"] in checked["eligible"],"公共 API 当前不可申请该显卡或内存规格")
        else:
            account=balance()
            if config.get("web"):
                require(account.get("connected"),"请登录与网页相同的 Colab 账号")
                target=probe_web_runtime(dict(ref=config["web"],gpu=config["gpu"]))
                require(colab_web.matches(config,target),"网页环境或内存规格已变化，请刷新并重新确认")
            elif item:
                # Eligibility concerns new allocations. A retained GPU may itself
                # occupy the account's only slot. Pin the reviewed session instead.
                require(account.get("connected"),"请先登录保留环境所用的 Colab 账号")
                require(matches_runtime(item),"无法核实原 Colab 环境，请检查登录或手动释放。未申请新 GPU")
                config.update(gpu=item["gpu"],reuse=item["name"])
            else:
                config["gpu"]=colab_account.choose(config["gpu"],account)
            if config.get("fallback"):
                # Derivatives may narrow a reviewed list, never expand it.
                permitted=config.get("backups",colab_account.SUPPORTED)
                config["backups"]=[g for g in colab_account.allowed_gpus(account)
                                   if g in permitted and g!=config["gpu"] and account.get("eligible") and not item]
        config["high_ram"]=config["gpu"] in colab_account.HIGH_RAM
        if "cuda" in spec:
            # Auto now has a concrete card. Stamp exactly the plan that will run.
            import cuda_optim
            base=cuda_optim.plan(spec,body["params"],spec["weights"],spec["windows"])
            spec["cuda"]=cuda_optim.for_gpu(base,config["gpu"])
    if spec["cloud"]["provider"]!="deepinfra":body["cloud"] = spec["cloud"]
    body["_photos"] = hashes(spec)
    if spec.get("workbench"):
        import colab_workbench as wb
        if spec.get("video_diffusers"):
            import video_models
            review=video_models.review(spec)
        else:review = wb.review(spec)
        if spec["cloud"]["provider"] in ssh_node.PROVIDERS:
            target=ssh_node.lookup(spec["cloud"])["target"]
            review["sshTarget"]=target["address"]+":"+str(target["port"])
            if storage is not None:
                review.setdefault("notes",[]).append(
                    f"已检查节点存储 · 剩余 {storage['free']/2**30:.1f} GiB · "+
                    ("私有目录就绪，运行前再次核验" if storage["ready"] else
                     "确认后仅在正确挂载盘建立缺失的私有目录（0700）；不改已有数据，不挂载或格式化磁盘"))
                if "required" in storage:
                    review["notes"].append(f"容量估算 · 模型及派生文件 {storage['total']/2**30:.1f} GiB · 可复用候选 {storage['reusable']/2**30:.1f} GiB · 预计需要 {storage['required']/2**30:.1f} GiB（含独立环境及临时空间）。运行时重新校验文件和空间。")
        if spec.get("api_kind"):
            import deepinfra
            review=deepinfra.review(spec,review)
        if spec.get("relay_size"):
            w,h=spec["relay_size"]
            review["notes"].append(f"超分后本机等比导出 / Final export on Mac · {w} × {h}")
    ticket = secrets.token_urlsafe(24)
    with LOCK:
        now = time.monotonic()
        for key in list(PENDING):
            if PENDING[key][0]<now:
                del PENDING[key]
        require(len(PENDING)<16,"请完成当前云端确认")
        PENDING[ticket] = (now+300, body, timing)
    if spec.get("workbench"):return dict(review,ticket=ticket,cloud=spec["cloud"],account=account)
    return dict(ticket=ticket, cloud=spec["cloud"],account=account, model=PROFILES[spec["cloud"]["profile"]],
                photos=list(spec["images"]), seconds=spec["seconds"], width=spec["width"],
                height=spec["height"], seed=spec["seed"], prompt=spec["prompt"])


def consume(ticket):
    with LOCK:
        record = PENDING.pop(ticket,None)
    require(record and time.monotonic()<record[0], "云端任务确认已过期，请重新提交")
    return record[1:]


def package(s, expected, tmp):
    # Never serialize the local request, project paths, metadata or audio.
    job = {k:s[k] for k in ("mode","prompt","seed","width","height","frames")}
    job.update(profile=s["cloud"]["profile"],gpu=s["cloud"]["gpu"],images=list(s["images"]))
    require(set(expected)==set(s["images"]), "参考素材已变化")
    with zipfile.ZipFile(tmp/"input.zip","x") as bundle:
        bundle.writestr("job.json",json.dumps(job,ensure_ascii=False))
        bundle.write(Path(__file__).with_name("cuda_worker.py"),"worker.py")
        bundle.write(Path(__file__).with_name("cuda_diagnostics.py"),"cuda_diagnostics.py")
        for key,file in s["images"].items():
            src = tmp/(key+".src")
            src.write_bytes(Path(file).read_bytes())
            require(hashlib.sha256(src.read_bytes()).hexdigest()==expected[key], "参考素材已改变，请重新确认")
            image = tmp/(key+".png")
            g.ff("-protocol_whitelist","file,pipe","-i",src,"-map_metadata","-1","-an","-frames:v","1",
                 "-vf","scale='min(2048,iw)':'min(2048,ih)':force_original_aspect_ratio=decrease,format=rgb24",image)
            bundle.write(image,image.name)
    require((tmp/"input.zip").stat().st_size<=48*1024**2, "云端图像包超过 48 MiB，请缩小参考图")


def render(s, expected, dest):
    if s.get("api_kind"):
        import deepinfra
        return deepinfra.render(s,expected,dest)
    if s.get("workbench"):
        import colab_workbench as wb
        return wb.render(s,expected,dest)
    g.room(dest,3*g.GIB)
    with tempfile.TemporaryDirectory(dir=dest,prefix=".cloud-") as scratch:
        tmp = Path(scratch)
        g.say("STAGE 准备云端任务 · "+PROFILES[s["cloud"]["profile"]]+" · 4 步")
        package(s,expected,tmp)
        (tmp/"options.json").write_text(json.dumps(s["cloud"]))
        g.run([BIN/"python","-IBu",Path(__file__).with_name("cloud_bridge.py"),tmp])
        output = tmp/"result.mp4"
        require(output.is_file() and not output.is_symlink() and 0<output.stat().st_size<512*1024**2,"下载结果无效")
        video,seconds,audio = g.probe(output)
        require(video.get("width")==s["width"] and video.get("height")==s["height"] and
                video.get("avg_frame_rate")=="24/1" and int(video.get("nb_frames",0))==s["frames"] and
                abs(seconds-s["frames"]/24)<0.05 and audio,"云端视频尺寸、帧率、帧数或音轨不匹配")
        native = dest/"native.mp4"
        output.replace(native)
        g.check_stop()
        g.export(native,dest/"video.mp4",s["quality"],s["seconds"],s["soundtrack"],
                 mute=s["mute"],crf=s["crf"],keep_end=s["mode"]=="flf2v")
