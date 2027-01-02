"""Typed MAGI-2 jobs. Uses Stargate's normal cloud review, SSH and gallery."""
from pathlib import Path
import json,math,re,secrets,tempfile,os
from fractions import Fraction
import pipeline as g
from pipeline import require
from magi_fetch import QTIP,VARIANTS,manifest,location

ID=QTIP  # Compatibility for old QTIP jobs and local setup scripts.
RATIOS={"16:9":16/9,"9:16":9/16,"1:1":1.,"4:3":4/3,"3:4":.75,"21:9":21/9}
AREAS={352:640*352,480:832*480,540:896*512,720:1280*720}
HOME=g.RUNTIME/"magi2"
LOCAL=Path(os.environ.get("STARGATE_MAGI_MODELS","/Volumes/Data/models/MAGI-2")).expanduser().resolve()
def model_directory():
    import model_paths as paths
    cfg=paths.read()
    return paths.path(cfg,"magi2") if "magi2" in cfg else LOCAL


def local_files(model,folder=None):
    folder=folder or LOCAL
    rows=manifest(model)
    complete=0
    missing=0
    for row in rows:
        file=location(folder,row["file"])
        if file.is_file() and not file.is_symlink() and file.stat().st_size==row["size"]:
            complete+=1
        else:missing+=row["size"]
    return rows,complete,missing


def validate_files(folder,model=QTIP):
    variant=VARIANTS[model]
    rows,count,missing=local_files(model,folder)
    require(not missing,f"MAGI-2 {variant.label} · {folder} · {count}/{len(rows)} · 尚缺 {missing/1e9:.2f} GB")
    index=folder/variant.marker
    require(index.is_file() and not index.is_symlink() and index.stat().st_size<1024**2,
            f"MAGI-2 {variant.label} · 请先校验本机权重 · {index.name}")
    require(json.loads(index.read_text())==rows,"MAGI-2 模型版本与安装清单不符")


def check_local(model):
    validate_files(model_directory(),model)
    require(os.access(HOME/"inference/bin/python",os.X_OK) and
            (HOME/"ComfyUI/custom_nodes/EasyMAGI2/nodes.py").is_file(),
            f"缺少本机 MAGI-2 推理组件 · {HOME}")


def status():
    # One local response covers every selector. Never substitute QTIP readiness.
    states={}
    for model,variant in VARIANTS.items():
        try:
            check_local(model)
            strategy="MPS 逐层加载" if model==QTIP else "Metal · 骨干双缓冲 · 按需预读专家"
            states[model]=dict(ready=True,message=f"{variant.label} · 已校验 · {strategy}")
        except (OSError,ValueError,RuntimeError) as exc:
            states[model]=dict(ready=False,message=str(exc))
    return dict(states[QTIP],variants=states,folder=str(model_directory()))


def resolve(data,media,cloud=None):
    p=data["params"]
    model=data.get("model")
    require(isinstance(model,str) and model in VARIANTS and p.get("mode")=="magi2","请选择 MAGI-2 工作台")
    require(not data.get("auto_relay") and not data.get("auto_face"),"请关闭 H3 自动后期")
    allowed={"mode","prompt","seconds","seed","aspect","resolution","fps","steps","magi_mode","magi_lora","magi_second","refs","video_audio","duration_mode","width","height","length","quality","sampler_name"}
    require(set(p)<=allowed and p.get('duration_mode','manual')=='manual',"MAGI-2 不能混用 H3 参数")
    mode=p.get("magi_mode")
    require(mode in ("t2v","i2v","ref2v"),"请选择文生、首帧或参考生成")
    prompt=p.get("prompt","")
    require(type(prompt) is str and 0<len(prompt.strip())<=8000 and "\0" not in prompt,"请填写提示词，最多 8000 字")
    ratio=p.get("aspect");res=p.get("resolution")
    fps=p.get("fps");seconds=p.get("seconds")
    require(ratio in RATIOS and type(res) is int and res in AREAS,"MAGI-2 画布无效")
    require(fps in (12.5,24,25,30) and type(seconds) in (int,float) and 0<seconds<=15,"MAGI-2 单次采样时长需大于零且不超过 15 秒")
    frames=max(1,round(fps*seconds))
    steps=p.get("steps");power=p.get("magi_lora",0)
    require(type(power) in (int,float) and 0<=power<=1.5 and type(steps) is int and
            ((power>0 and steps in (4,6,8)) or (not power and steps==16)),"加速须选 4、6 或 8 步，关闭 LoRA 请用 16 步")
    second=p.get("magi_second",False)
    require(type(second) is bool and type(p.get("video_audio",False)) is bool,"二采或音轨无效")
    aspect=RATIOS[ratio]
    def dim(area):return min(2048,max(64,round(math.sqrt(area)/16)*16))
    w,h=dim(AREAS[res]*aspect),dim(AREAS[res]/aspect)
    if second:w,h=[round(a*1.5/16)*16 for a in (w,h)]
    require(w*h<=2100000 and max(w,h)<=2048,"二采输出超过 210 万像素或最长边超过 2048")
    seed=p.get("seed",-1)
    require(type(seed) is int and -1<=seed<2**31,"种子无效")
    if seed<0:seed=secrets.randbelow(2**31)
    refs=p.get('refs') or {}
    require(type(refs) is dict and set(refs)<={"images","videos","audios"},"参考素材格式无效")
    def entries(key,limit):
        vals=refs.get(key,[])
        require(type(vals) is list and len(vals)<=limit and all(type(x) is str for x in vals),"参考素材数量或格式无效")
        return [str(media(x)) for x in vals]
    images=entries("images",9);videos=entries("videos",3);sounds=entries("audios",3)
    require(all(Path(x).suffix.lower() in (".jpg",".jpeg",".png",".webp",".bmp") for x in images),"图片类型无效")
    for tracks,audio in ((videos,False),(sounds,True)):
        total=0
        for path in tracks:
            v,d,a=g.probe(path)
            require((a if audio else v) and 2<=d<=30,"参考音视频需为 2–30 秒")
            total+=d
        require(total<=60.01,"同类参考素材总长不可超过 60 秒")
    require((mode=="t2v" and not (images or videos or sounds)) or (mode=="i2v" and len(images)==1 and not (videos or sounds)) or
            (mode=="ref2v" and (images or videos or sounds)),"模式和素材不匹配，请检查首帧与参考")
    prompt=re.sub(r"<(Picture|Video|Audio)\s*(\d+)>",lambda m:"@"+("Image" if m[1]=="Picture" else m[1])+m[2],prompt)
    for kind,i in re.findall(r"@(Image|Video|Audio|图片|视频|音频)\s*(\d+)",prompt,re.I):
        require(1<=int(i)<=len(images if kind.lower() in ("image","图片") else videos if kind.lower() in ("video","视频") else sounds),"提示词引用了不存在的素材")
    p.update(width=w,height=h,length=frames,quality="native",seed=seed,sampler_name="euler")
    names=dict(base="MAGI-2 · "+VARIANTS[model].label,clip="Qwen3.5-27B W4A8",video="Wan2.2 VAE",audio="EAR VAE 44k")
    if power:names["adapter"]="MAGI-2 DMD2 V3 WIP"
    s=dict(magi=True,mode="magi2",model=model,backend="cloud" if cloud else "magi_mps",prompt=prompt,
           images=images,videos=[(x,None) for x in videos],sounds=sounds,local_files=[],weights={},weight_names=names,
           windows=1,seed=seed,sampler="euler",steps=steps,seconds=seconds,width=w,height=h,frames=frames,
           fps=fps,quality="native",crf=13,settings=dict(mode=mode,aspect=ratio,resolution=res,lora=power,second=second,video_audio=p.get("video_audio",False)))
    if cloud:
        require(not cloud.get("tela") and cloud.get("profile")=="workbench" and cloud.get("gpu")!="T4",
                "MAGI-2 需要支持 BF16 的标准 CUDA 环境。原生 tela 不含 MAGI-2 采样器")
        s.update(workbench=True,cloud=cloud)
    else:
        check_local(model)
    return s

def refine(data,cfg):
    """A separate reviewed render. Resolve the source exclusively from local history."""
    import jobs,colab_workbench as wb
    p=data["params"]
    require(not (cfg or {}).get("tela") and p.get("mode")=="t2v"
            and data.get("model")==jobs.FL_INT8,"精修需要 H3 FL2VA INT8 与标准采样器")
    require(set(p)<=set("mode magi_refine_source magi_denoise magi_target prompt seed steps sampler_name quality width height seconds length duration_mode".split())
            and not data.get("auto_relay") and not data.get("auto_face"),"精修不可混用其他引导")
    src=Path(jobs.video_file(p["magi_refine_source"]))
    metadata=src.with_name("job.json")
    require(not metadata.is_symlink() and metadata.is_file() and metadata.stat().st_size<=1024**2,"找不到原片信息")
    info=json.loads(metadata.read_text())
    require(info.get("mode")=="magi2" and info.get("model") in VARIANTS,"只可精修已完成的 MAGI-2 作品")
    v,d,a=g.probe(src)
    require(v and a and .9<=d<=15.1 and min(v["width"],v["height"])>=64,"原片需有画面和音轨")
    strength=p.get("magi_denoise")
    require(type(strength) in (int,float) and .1<=strength<=.35 and p.get("steps") in (3,4,5),"精修可选 3–5 步，强度 0.10–0.35")
    target=p.get("magi_target")
    require(target in (720,1080),"精修画幅无效")
    w,h=v["width"],v["height"]
    factor=min(2048/max(w,h),math.sqrt((1280*720 if target==720 else 1920*1080)/(w*h)))
    W,H=[round(x*factor/32)*32 for x in (w,h)]
    while W*H>2100000:
        if W/w>=H/h:W-=32
        else:H-=32
    n=round(int(v["nb_frames"])*24/Fraction(v["avg_frame_rate"]))
    p.update(width=W,height=H,length=n,seconds=n/24,sampler_name="res_multistep",quality="native",duration_mode="manual")
    # Only standard H3 parameters can reach the normal resolver.
    base=dict(params={k:x for k,x in p.items() if not k.startswith("magi_")},model=jobs.FL_INT8)
    s=wb.resolve(base,cfg) if cfg else jobs.resolve(base)
    if not cfg:s.update(soundtrack=str(src),backend="mps")
    p["seed"]=s["seed"]
    return dict(s,magi_refine=float(strength),source_movie=str(src))

def render(s,dest,expected=None):
    import colab_workbench as wb
    g.room(dest,4*g.GIB)
    with tempfile.TemporaryDirectory(dir=dest,prefix=".magi-") as scratch:
        tmp=Path(scratch);batch=wb.Packet(s,tmp,expected)
        part={k:s[k] for k in ("width","height","frames","fps","prompt","seconds","steps","seed")}
        part.update(s["settings"])
        part["seconds"]=math.ceil(part["seconds"])  # integer sampler; encode only the reviewed frame and sample counts
        part['images']=[batch.asset(f,"image") for f in s["images"]]
        part['videos']=[batch.asset(f,"movie_audio" if part["video_audio"] else "movie") for f,_ in s["videos"]]
        part['sounds']=[batch.asset(f,"sound") for f in s["sounds"]]
        native=dest/"native.mp4"
        if s.get("cloud"):
            batch.parts.append(part);batch.outputs.append(native)
            batch.finish()
        else:
            from resource_guard import Budget
            (tmp/"job.json").write_text(json.dumps({"parts":[dict(part,magi_model=s["model"])]}))
            with g.model_lock():
                g.run([HOME/"inference/bin/python","-IBu",Path(__file__).with_name("magi_worker.py"),str(tmp.resolve())],
                      {"SG_MAGI_HOME":str(HOME),"SG_MAGI_MODELS":str(model_directory()),"PYTORCH_ENABLE_MPS_FALLBACK":"1","HF_HUB_OFFLINE":"1",
                       "TRANSFORMERS_OFFLINE":"1","TOKENIZERS_PARALLELISM":"false","OMP_NUM_THREADS":"4"},Budget(g.ROOT))
            (tmp/"result.mp4").replace(native)
        v,d,a=g.probe(native)
        require(v and a and int(v["nb_frames"])==s["frames"] and Fraction(v["avg_frame_rate"])==Fraction(s["fps"]) and
                (v["width"],v["height"])==(s["width"],s["height"]),"MAGI-2 返回尺寸、帧数或音轨不符")
        os.link(native,dest/"video.mp4")
        g.say("RESULT "+str(dest/"video.mp4"))
