"""Offline Qwen-Image 2.1 for Apple Silicon. Only data files come from the model folder."""
from pathlib import Path
import functools
import json
import math
import os
import re
import struct
import tempfile

import work_hold
import pipeline as g
from pipeline import ROOT, require, GIB, HISTORY

RUNTIME = g.RUNTIME
HERETIC = RUNTIME/"image-models/Qwen-Image-2.1-Heretic-mlx-4bit"
H3_HERETIC = RUNTIME/"encoders/Qwen3-VL-32B-Ultra-Heretic-H3-IQ2_XXS-vision.gguf"
MFLUX = Path.home()/".local/share/uv/tools/mflux/bin"
ENTRY = MFLUX/"mflux-generate-qwen-2.1"
EDIT_ENTRY = MFLUX/"mflux-generate-qwen-2.1-edit"
ENGINES = {"generate": ENTRY, "edit": EDIT_ENTRY}
IMAGE_FIELDS = ("image_engine","character_sheet","sheet_reference_roles","sheet_auto_fit","quantize","compute_precision","low_ram","guidance","negative_prompt",
                "image_strength","step_cache_ratio","edit_strength","reference_resolution",
                "auto_mask","use_kv_cache","use_step_cache")
STOCK = Path.home()/".cache/huggingface/hub/models--Qwen--Qwen-Image-2.1/snapshots/d26bb61231c349cf6b7896fa83353113880e1ba3"
if not STOCK.is_dir():
    STOCK=next((p.parent for p in sorted(STOCK.parent.glob("*/model_index.json"))),STOCK)

def json_file(p):
    require(p.is_file() and 0 < p.stat().st_size <= 4*1024**2, "缺少或无法读取 "+p.parent.name+"/"+p.name)
    return json.loads(p.read_text(encoding="utf-8"))

@functools.lru_cache(maxsize=96)
def weight_header(p,fingerprint):
    expected=fingerprint[2]
    with p.open("rb") as f:
        n=struct.unpack("<Q",f.read(8))[0]
        require(4<=n<=16*1024**2, "无效的图片权重")
        rows=json.loads(f.read(n))
    meta=rows.pop("__metadata__",{})
    require(rows and max(r["data_offsets"][1] for r in rows.values())+8+n==expected,"图片权重文件不完整")
    return frozenset(rows),meta.get("quantization_level")

def inspect_folder(root):
    try:
        require(root.is_dir(),"请选择完整的 Qwen-Image 2.1 文件夹")
        for name in ("tokenizer.json","tokenizer_config.json","preprocessor_config.json"):
            require((root/"processor"/name).is_file(),"图片模型缺少 processor/"+name)
        tr=json_file(root/"transformer/config.json")
        vae=json_file(root/"vae/config.json")
        te=json_file(root/"text_encoder/config.json")
        require(tr.get("_class_name")=="QwenImage21Transformer2DModel" and tr.get("context_in_dim")==4096
                and vae.get("_class_name")=="AutoencoderKLQwenImage21" and te.get("model_type")=="qwen3_vl"
                and te["text_config"]["hidden_size"]==4096 and te["text_config"]["num_hidden_layers"]==36,
                "需要 Qwen-Image 2.1 和它的 8B 编码器")
        total=0
        bits=set()
        for part in ("text_encoder","transformer","vae"):
            sub=root/part
            files={p.name:p for p in sub.glob("*.safetensors")}
            indexes=list(sub.glob("*.safetensors.index.json"))
            require(1<=len(files)<=64 and len(indexes)<=1,"请检查图片模型分片 "+part)
            index=json_file(indexes[0])["weight_map"] if indexes else None
            require((index and set(index.values())==set(files)) or (not indexes and len(files)==1),
                    "图片模型分片缺失或混用 "+part)
            for name,p in files.items():
                st=p.stat()
                keys,q=weight_header(p,(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns))
                if index:require({k for k,v in index.items() if v==name}<=keys,"权重和索引不匹配 "+name)
                if part!="vae" and q is not None:bits.add(int(q))
                total+=st.st_size
        require(len(bits)<=1 and bits<={4,6,8} and total>5*GIB, "请选择完整的原版或 mflux 格式图片模型")
        return total,next(iter(bits),None)
    except (OSError,KeyError,IndexError,TypeError,AttributeError,struct.error,json.JSONDecodeError) as e:
        raise ValueError("图片模型目录无效，请检查配置、分片和访问权限") from e

def info(folder):
    try:
        size,q=inspect_folder(folder)
        return dict(bytes=size,bits=q,error="")
    except (OSError,ValueError) as exc:
        return dict(bytes=0,bits=None,error=str(exc))

def label(folder):
    if folder==HERETIC:return "Qwen-Image 2.1 · Heretic · MLX 4-bit"
    if folder==STOCK:return "Qwen-Image 2.1 · 原版"
    return folder.name

def image_options(params,bits,has_refs):
    """Normalize the UI and legacy jobs to the options supported by each CLI."""
    def number(key,default,low,high,label,integer=False):
        value=params.get(key,default)
        require(type(value) in (float,int) and low<=value<=high and math.isfinite(value)
                and (not integer or int(value)==value),f"{label}需在 {low}–{high} 之间")
        return int(value) if integer else value

    def toggle(key,default):
        value=params.get(key,default)
        require(type(value) is bool,"图片开关参数无效 · "+key)
        return value

    def phrase(key,limit):
        value=params.get(key,"")
        require(isinstance(value,str) and len(value)<=limit and "\0" not in value,
                f"图片文字参数无效，最多 {limit} 字")
        return value.strip()

    engine=params.get("image_engine","auto")
    if engine=="auto":engine="edit" if has_refs else "generate"
    require(engine in ("generate","edit"),"请选择标准生成或指令编辑")
    q=params.get("quantize",bits or 4)
    require((type(q) is int and q in (4,6,8)) or q=="none","不支持的图片量化精度")
    require(not bits or q==bits,f"所选模型已量化为 {bits} bit，无法重新量化")
    precision=params.get("compute_precision","default")
    require(precision in ("default","float16"),"不支持的计算精度")
    guidance=number("guidance",1,1,20,"引导强度")
    negative=phrase("negative_prompt",5000)
    require(not negative or guidance>1,"负面提示词需要将引导强度设为大于 1")
    require(engine=="edit" or guidance==1 or negative,"标准生成的引导强度大于 1 时，请填写负面提示词")
    opts=dict(image_engine=engine,quantize=q,compute_precision=precision,low_ram=toggle("low_ram",True),
              guidance=guidance,negative_prompt=negative)
    if engine=="generate":
        if has_refs:opts["image_strength"]=number("image_strength",0.6,0.01,0.99,"原图保留强度")
        opts["step_cache_ratio"]=number("step_cache_ratio",0,0,0.5,"采样复用比例")
    else:
        opts["use_kv_cache"]=toggle("use_kv_cache",True)
        opts["use_step_cache"]=toggle("use_step_cache",False)
        require(not opts["use_step_cache"] or opts["use_kv_cache"],"编辑的步缓存需要启用 KV 缓存")
        if has_refs:
            opts["edit_strength"]=number("edit_strength",1,0.01,1,"编辑强度")
            opts["reference_resolution"]=number("reference_resolution",1024,256,2048,"参考图分辨率",True)
            require(opts["reference_resolution"]%32==0,"参考图分辨率须为 32 的倍数")
            opts["auto_mask"]=phrase("auto_mask",200)
    return opts

def manual_mask(params,refs,media):
    """A local finishing pass. No CLI or diffusion mask option is implied."""
    mask=params.get("manual_mask")
    if mask is None:return None
    require(refs and isinstance(mask,str) and re.fullmatch(r"[a-f0-9]{32}\.(?:png|jpe?g|webp)",mask),
            "手动蒙版需要底图和一张 PNG、JPEG 或 WebP 黑白图")
    feather=params.get("mask_feather",0)
    flip=params.get("mask_invert",False)
    require(type(flip) is bool and type(feather) is int and 0<=feather<=64,
            "蒙版羽化范围为 0–64 像素")
    return dict(path=media(mask),base=refs[0],feather=feather,invert=flip)


def prepare_mask(spec,work):
    """Decode and align both inputs before an expensive model run."""
    mask=spec.get("composite")
    if not mask:return None
    g.say("STAGE 准备底图和手动蒙版")
    width,height=spec["width"],spec["height"]
    source,plane=work/"mask-source.png",work/"mask-gray.raw"
    filters=["format=gray",f"scale={width}:{height}:flags=bilinear","format=gray"]
    if mask["invert"]:filters.append("negate")
    if mask["feather"]:filters.append("gblur=sigma="+str(mask["feather"])+":steps=3")
    g.ff("-protocol_whitelist","file","-i",mask["path"],"-vf",",".join(filters),
         "-frames:v","1","-f","rawvideo","-pix_fmt","gray",plane)
    require(plane.is_file() and plane.stat().st_size==width*height and any(plane.read_bytes()),
            "蒙版没有显示生成结果的区域，请检查黑白方向")
    g.ff("-protocol_whitelist","file","-i",mask["base"],"-frames:v","1","-vf",
         f"scale={width}:{height}:flags=lanczos,setsar=1,format=rgba",source)
    require(source.is_file() and source.stat().st_size,"无法准备蒙版底图")
    return source,plane


def composite_mask(generated,spec,prepared):
    if not prepared:return generated
    base,mask=prepared
    width,height=spec["width"],spec["height"]
    result=generated.with_name("masked.png")
    g.say("STAGE 按手动蒙版合成图片")
    # Duplicate mask luma to all RGB planes. A YUV merge would also alter protected pixels.
    graph=("[0:v]format=gbrap[a];[1:v]format=gbrap[b];[2:v]split=4[g][b1][r][alpha];"
           "[g][b1][r][alpha]mergeplanes=map0s=0:map1s=1:map2s=2:map3s=3:format=gbrap[m];"
           "[a][b][m]maskedmerge,format=rgba[out]")
    g.ff("-i",base,"-i",generated,"-f","rawvideo","-pix_fmt","gray","-s",f"{width}x{height}",
         "-i",mask,"-filter_complex",graph,"-map","[out]","-frames:v","1",result)
    g.check_stop()
    require(result.is_file() and result.stat().st_size,"手动蒙版合成失败")
    return result


def resolve(folder,params,seed,media,*,remote=False):
    bits=None if remote and folder==STOCK else inspect_folder(folder)[1]
    text=params.get("prompt","")
    require(isinstance(text,str) and 0<len(text.strip())<=5000 and "\0" not in text,"请输入 1–5000 字的图片提示词")
    w,h,steps=[params.get(x) for x in ("width","height","steps")]
    require(all(type(n) is int for n in (w,h,steps)),"画布和步数必须为整数")
    require(256<=w<=2048 and 256<=h<=2048 and w%32==h%32==0 and w*h<=2400000,
            "请使用 256–2048 范围内的 32 的倍数，最多 240 万像素")
    require(2<=steps<=80,"图片步数需在 2–80 之间")
    refs=params.get("sources",[])
    if params.get("source"):
        require(not refs,"参考图参数重复")
        refs=[params["source"]]
    require(isinstance(refs,list) and len(refs)<=10,"最多使用 10 张参考图")
    opts=image_options(params,bits,bool(refs))
    entry=ENGINES[opts["image_engine"]]
    require(remote or (entry.is_file() and (MFLUX/"python").is_file()),"未找到本机 mflux 命令 · "+entry.name)
    require(entry==EDIT_ENTRY or len(refs)<=1,"标准生成最多使用 1 张底图，多图请选指令编辑")
    require(steps>=10 or not (opts.get("step_cache_ratio") or opts.get("use_step_cache")),"步缓存需要至少 10 步")
    require(not params.get("auto_mask") or (entry==EDIT_ENTRY and refs),"自动蒙版需要指令编辑及参考图")
    sources=[]
    for ref in refs:
        require(isinstance(ref,str) and ref.lower().endswith((".jpeg",".jpg",".webp",".png")),
                "参考图支持 PNG、JPEG 或 WebP")
        sources.append(media(ref))
    return dict(mode="image",backend="mlx",model=str(folder),bits=bits,sources=sources,seed=seed,
                width=w,height=h,steps=steps,prompt=text.strip(),composite=manual_mask(params,sources,media),**opts)

def command(s,txt,out):
    entry=ENGINES[s["image_engine"]]
    cmd=[MFLUX/"python","-IBu",entry,"--model",s["model"],"--prompt-file",txt,"--seed",str(s["seed"]),
         "--width",str(s["width"]),"--height",str(s["height"]),"--steps",str(s["steps"]),
         "--guidance",str(s["guidance"]),"--output",out]
    if s["low_ram"]:cmd.append("--low-ram")
    if not s["bits"]:cmd+=["--quantize",str(s["quantize"])]
    if s["compute_precision"]!="default":cmd+=["--compute-precision",s["compute_precision"]]
    if s["negative_prompt"]:cmd.append("--negative-prompt="+s["negative_prompt"])
    if entry==ENTRY:
        if s["step_cache_ratio"]:cmd+=["--step-cache-ratio",str(s["step_cache_ratio"])]
        if s["sources"]:cmd+=["--image",s["sources"][0],str(s["image_strength"])]
    else:
        if not s["use_kv_cache"]:cmd.append("--no-use-kv-cache")
        if s["use_step_cache"]:cmd.append("--use-step-cache")
        if s["sources"]:
            cmd+=["--strength",str(s["edit_strength"]),"--output-resolution",str(s["reference_resolution"])]
            if s["auto_mask"]:cmd.append("--auto-mask="+s["auto_mask"])
            cmd+=["--image-paths",*s["sources"]]
    return cmd

def launch_command(spec,txt,out):
    cmd=command(spec,txt,out)
    if spec["low_ram"]:
        # Keep the exact mflux CLI and all user options. The adapter holds no weights of its own.
        cmd.insert(2,Path(__file__).with_name("qwen_low_memory.py"))
        cmd.extend(["--mlx-cache-limit-gb","0.25"])
    return cmd

def memory_report(used,reclaimable,level,swap):
    g.say(f"MEMORY 进程 {used/GIB:.1f} GiB · 可回收 {reclaimable/GIB:.1f} GiB · "
          f"压力{level} · 近 8 秒交换写入 {swap:.0f} MiB")


def render(spec,dest):
    from resource_guard import Budget
    g.room(dest,12*GIB)
    with g.model_lock(),tempfile.TemporaryDirectory(dir=dest,prefix=".image-") as scratch:
        prepared=prepare_mask(spec,Path(scratch))
        txt=Path(scratch)/"prompt.txt"
        out=Path(scratch)/"image.png"
        txt.write_text(spec["prompt"],encoding="utf-8")
        quant="不量化" if spec["quantize"]=="none" else f'{spec["quantize"]}-bit'
        g.say(f'MLX · {ENGINES[spec["image_engine"]].name} · {quant} · {spec["steps"]} 步')
        g.say("STAGE 加载模型和准备输入")
        budget=Budget(ROOT,report=memory_report,image=True)
        g.run(launch_command(spec,txt,out),{"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
              "TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1","MFLUX_QWEN21_W8A8":""},budget,live_progress=True)
        g.check_stop()
        g.say("STAGE 校验并保存图片")
        require(out.is_file() and not out.is_symlink(),"图片生成未完成，未产生 PNG 文件")
        with out.open("rb") as fp:
            header=fp.read(24)
            require(header[:8]==b"\x89PNG\r\n\x1a\n" and struct.unpack(">II",header[16:])==(spec["width"],spec["height"]),
                    "输出的图片格式或尺寸不符")
        os.replace(composite_mask(out,spec,prepared),dest/"image.png")
        g.say("PROGRESS 图片已保存 1/1")

def image_file(name):
    require(isinstance(name,str) and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.png",name),"图片名无效")
    folder=HISTORY/name[:-4]
    p=folder/"image.png"
    require(not folder.is_symlink() and not p.is_symlink() and p.is_file() and p.resolve().parent==folder,
            "图片文件不可用")
    return p

def picture_settings(data):
    fields=("width","height","seed","steps","prompt","image_label","image_path")+IMAGE_FIELDS
    photo={k:data[k] for k in fields if k in data}
    if data.get("sheet_manual_reviewed") is True:photo["sheet_manual_reviewed"]=True
    # Before the engine selector every job, including text-only, ran the edit CLI.
    photo.setdefault("image_engine","edit")
    sources=data.get("sources",[]) or ([data["source"]] if data.get("source") else [])
    if not isinstance(sources,list):sources=[]
    photo["sources"]=[s for s in sources[:10] if isinstance(s,str) and
                      re.fullmatch(r"[0-9a-f]{32}\.(?:jpe?g|webp|png)",s)]
    if photo.get("character_sheet") and "sheet_reference_roles" in photo:
        try:
            import character_sheet
            photo["sheet_reference_roles"]=character_sheet.reference_roles(photo["sheet_reference_roles"],len(photo["sources"]))
        except ValueError:photo.pop("sheet_reference_roles",None)
    else:photo.pop("sheet_reference_roles",None)
    if not photo.get("character_sheet") or type(photo.get("sheet_auto_fit")) is not bool:
        photo.pop("sheet_auto_fit",None)
    # Restore only a safe provider enum, never an endpoint, node ID, cost
    # approval or previous cloud target. Local-only modes override it in UI.
    cloud=data.get("cloud_render")
    provider=cloud.get("provider") if isinstance(cloud,dict) else None
    if isinstance(cloud,dict) and isinstance(cloud.get("tela"),dict) and cloud["tela"].get("image")=="ideogram":
        photo["image_engine"]="ideogram"
    if isinstance(data.get("backend"),str) and data["backend"]!="cloud":
        photo["compute_provider"]="local"
    elif photo.get("character_sheet"):
        photo["compute_provider"]=provider if provider in ("hyperstack","deepinfra_ssh") and photo["image_engine"] in ("generate","edit","auto","h3") else "local"
    elif provider in ("hyperstack","colab","deepinfra_ssh","runpod","modal","deepinfra"):
        photo["compute_provider"]=provider
    elif data.get("backend")=="cloud":
        photo["compute_provider"]="unsupported"
    def unavailable(name):
        try:
            p=g.RUNTIME/"uploads"/name
            return p.is_symlink() or not p.is_file() or p.stat().st_size<=0
        except OSError:return True
    photo["missing_sources"]=[name for name in photo["sources"] if unavailable(name)]
    mask=data.get("manual_mask")
    if photo["sources"] and isinstance(mask,str) and re.fullmatch(r"[0-9a-f]{32}\.(?:jpe?g|png|webp)",mask):
        feather=data.get("mask_feather",0)
        if type(feather) is int and 0<=feather<=64:
            photo.update(manual_mask=mask,mask_invert=data.get("mask_invert") is True,mask_feather=feather,
                         missing_mask=unavailable(mask))
    return photo

def image_failure(lines, fallback="上次图片任务未完成"):
    error=next((s[6:256] for s in reversed(lines) if s.startswith("ERROR ")),fallback)
    error=error.removeprefix("任务失败 · ").removeprefix("ERROR ")
    stage=next((s for s in reversed(lines) if s.startswith(("STAGE ","PROGRESS 图片采样 "))),"")
    if stage.startswith("STAGE MLX ·"):stage="加载模型和准备输入"
    elif stage.startswith("PROGRESS "):stage=stage[9:]
    else:stage=stage.removeprefix("STAGE ")
    if "资源保护已停止任务" in error and "内存" in error:
        stats="\n".join(lines)
        low=re.search(r"min_reclaimable=([0-9.]+)GiB",stats)
        swap=re.search(r"swapout_delta=([0-9.]+)MiB",stats)
        if low and "不足 10 GiB" in error:
            error=f"压缩内存快速增加，可回收内存降至 {low[1]} GiB，低于 10 GiB 保护线"
        elif swap and "系统已开始大量交换内存" in error:
            error=f"系统写入交换空间 {swap[1]} MiB，已触发内存保护"
    return ((stage[:60]+"时停止 · ") if stage and not stage.startswith("排队中") else "任务失败 · ")+error

def unfinished():
    """Offer recovery only for the most recent image attempt, never an older failure."""
    for meta in sorted(HISTORY.glob("*/job.json"),reverse=True):
        folder=meta.parent
        if meta.is_symlink() or folder.is_symlink() or not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",folder.name):continue
        try:
            data=json_file(meta)
            if not isinstance(data,dict) or data.get("mode")!="image":continue
            if (folder/"image.png").exists() or not isinstance(data.get("prompt"),str):return None
            if work_hold.writing(folder) or work_hold.legacy_busy(HISTORY, folder.name):return None
        except (OSError,ValueError):continue
        reason="上次图片任务未完成"
        log=folder/"render.log"
        if (folder/".cancelled").exists():reason="上次图片任务已取消"
        elif not log.is_symlink() and log.is_file():
            try:
                with log.open("rb") as fp:
                    fp.seek(max(0,os.fstat(fp.fileno()).st_size-8192))
                    lines=fp.read(8192).decode("utf-8","replace").splitlines()
                if any(s.startswith("ERROR ") for s in lines):reason=image_failure(lines)
            except OSError:pass
        photo=dict(job_id=folder.name,reason=reason,**picture_settings(data))
        if data.get("character_sheet"):
            import sheet_recovery
            checkpoint=sheet_recovery.public(folder.name)
            if checkpoint:photo["sheet_recovery"]=checkpoint
        return photo
    return None

def recovery_available():
    """Explicit access to the newest retained checkpoint, even after a newer
    successful image. Do not select or display any prior result automatically."""
    import sheet_recovery
    for receipt in sorted(HISTORY.glob("*/sheet-recovery/checkpoint.json"),reverse=True)[:32]:
        folder=receipt.parent.parent
        try:
            if folder.is_symlink() or not sheet_recovery.JOB.fullmatch(folder.name) or (folder/"image.png").exists():continue
            if work_hold.writing(folder) or work_hold.legacy_busy(HISTORY,folder.name):continue
            with work_hold.hold(folder):
                checkpoint=sheet_recovery.public(folder.name)
                meta=folder/"job.json"
                if not checkpoint or meta.is_symlink():continue
                data=json_file(meta)
                if data.get("mode")=="image" and data.get("character_sheet") is True:
                    return dict(job_id=folder.name,sheet_recovery=checkpoint,**picture_settings(data))
        except (OSError,ValueError,AttributeError,TypeError):continue
    return None


def actual_sheet_layout(p,photo):
    """Read dimensions from the saved PNG, never infer from requested form.

    Only a small layout receipt is kept; no partial output or detector data.
    Old valid sheets and ordinary images remain unchanged.
    """
    if not photo.get("character_sheet"):return photo
    import character_sheet as cs
    with p.open("rb") as f:header=f.read(24)
    if len(header)!=24 or header[:8]!=b"\x89PNG\r\n\x1a\n" or header[12:16]!=b"IHDR":return photo
    actual=struct.unpack(">II",header[16:24])
    requested=(photo.get("width"),photo.get("height"))
    if actual not in cs.SIZES or not all(type(v) is int for v in requested) or requested not in cs.SIZES:return photo
    photo.update(width=actual[0],height=actual[1],requested_width=requested[0],requested_height=requested[1],
                 sheet_layout_adapted=actual!=requested)
    receipt=p.with_name("sheet-layout.json")
    try:
        if not receipt.is_symlink() and receipt.is_file() and receipt.stat().st_size<=4096:
            data=json.loads(receipt.read_text())
            views=data.get("views")
            if (data.get("schema")==1 and data.get("requested")==list(requested) and data.get("actual")==list(actual)
                    and isinstance(views,list) and len(views)==4
                    and all(isinstance(v,dict) and v.get("method") in ("crop","fit") and type(v.get("padded")) is bool for v in views)):
                photo.update(sheet_full_frame=any(v["method"]=="fit" for v in views),sheet_padding=any(v["padded"] for v in views))
    except (OSError,ValueError,AttributeError):pass
    return photo


def gallery():
    photos=[]
    for p in sorted(HISTORY.glob("*/image.png"),reverse=True):
        try:
            name=p.parent.name+".png"
            image_file(name)
            if work_hold.writing(p.parent):continue
            meta=p.with_name("job.json")
            if meta.is_symlink():continue
            data=json_file(meta)
            if data.get("mode")!="image":continue
            photos.append(dict(name=name,cover_version=work_hold.stamp(p),**actual_sheet_layout(p,picture_settings(data))))
        except (OSError,ValueError,KeyError,AttributeError):continue
    return photos
