"""Pinned video-family registry. Local MPS or reviewed CUDA."""
from pathlib import Path
from fractions import Fraction
import functools,hashlib,json,math,os,secrets,tempfile

import pipeline as g
from pipeline import require

RES=Path(__file__).parent
MODELS=json.loads((RES/"video_models.json").read_text())
BASE=Path("/Volumes/Data/models")
PY=g.RUNTIME/"video-mps/bin/python"
SIZES={"preview":(320,192),"480":(832,480),"720":(1280,704)}
SULPHUR="sulphur3_q4_k_m.gguf"
SULPHUR_CLOUD="sulphur3_bf16.safetensors"
SULPHUR_REF="sulphur3_ref2va_bf16.safetensors"
SULPHUR_LOCAL=dict(repo="Abiray/Sulphur-3-GGUF",revision="2ee414b2804c73c1d249499c0a666ecf66182baa",
                   file="Sulphur-3-Q4_K_M.gguf",size=11564180576,
                   sha256="c7598a83b62f0003a8e1a77495ea53d4e4844da788b5ae662cfc3001a34bed14")
SULPHUR_REMOTE=dict(repo="SulphurAI/Sulphur-3",revision="988224b9913740d60ee54b5a53c7a892467edc76",
                    file="s3.safetensors",size=40225724328,
                    sha256="410bfffc7dd999a56dbabad5c2801bd67bcdc81557abfff513155b332d8c0a64")
# The publisher provides two different H3 checkpoints. Pin both files to
# the same revision, but never alias the FL2VA weights to a reference model.
SULPHUR_BF16={
    SULPHUR_CLOUD:SULPHUR_REMOTE,
    SULPHUR_REF:dict(SULPHUR_REMOTE,file="s3_ref2va.safetensors",size=40225730400,
                    sha256="740f463914410e1daf0239cc6fcbe69834b32d79d2490387c54521e8dc94d5f7"),
}
SULPHUR_MODELS=(SULPHUR,*SULPHUR_BF16)
VACE="wan_vace_14b"
WAN22="wan22_ti2v_5b"
LTX25="ltx25_distilled_22b"
LTX25_SIZES={"preview":(320,192),"480":(832,512),"720":(1280,768),"1080":(1920,1088)}
LOCAL_MODELS=tuple(MODELS)
LTX_PY=g.RUNTIME/"ltx25-mps/bin/python"
DEFAULTS={k:BASE/MODELS[k]["slug"] for k in LOCAL_MODELS}
DEFAULTS["sulphur3"]=BASE/"Sulphur-3"/SULPHUR_LOCAL["file"]
# The app contains code/manifests, not model weights. These confirmations are
# explicitly tied to each reviewed use; never persist locations in history.
# ISO alpha-2 codes. Excluded outlying territories are conservatively blocked.
COUNTRIES=frozenset("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split())
EU=frozenset("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE AX GF GP MQ RE YT MF".split())
US=frozenset("US AS GU MP PR UM VI".split())
REGION_DENIED={"hunyuan":EU|{"GB","KR"},"sulphur":EU|US|{"GB","KR"},"h3image":EU|US|{"GB","KR"}}
LICENSE_SCOPE={"hunyuan":"hunyuan-community-permitted-use","sulphur":"minimax-h3-community-permitted-use","ltx":"ltx-0.9-rail-m-academic-research","h3image":"minimax-h3-image-community-permitted-use",LTX25:"ltx-2-x-community-permitted-use"}
LICENSE_FIELDS=frozenset(("license_region_confirmed","license_use_confirmed","license_user_region","license_node_region","license_use"))

def license_scope(p,key,remote):
    if key not in LICENSE_SCOPE:return None
    require(p.get("license_use_confirmed") is True,"请先阅读并确认此模型完整许可条款")
    if key==LTX25:
        require(p.get("license_use")=="license_permitted","请确认 LTX-2.x 完整许可及合法用途（含商业条件）")
    elif key=="ltx":
        require(p.get("license_use")=="academic_research","LTX-Video 2B v0.9 仅限学术或研究用途，不可商用")
    else:
        permitted=COUNTRIES-REGION_DENIED[key]
        require(p.get("license_use")=="license_permitted" and p.get("license_region_confirmed") is True and
                type(p.get("license_user_region")) is str and p["license_user_region"] in permitted,
                "请确认实际使用地位于模型许可地区且用途合法")
        if remote:
            require(type(p.get("license_node_region")) is str and p["license_node_region"] in permitted,
                    "请在云平台核对实际节点所在国家/地区，排除地区不可提交")
    return LICENSE_SCOPE[key]

def known_sulphur(path):
    try:return Path(path).is_file() and Path(path).stat().st_size in (SULPHUR_LOCAL["size"],*(m["size"] for m in SULPHUR_BF16.values()))
    except OSError:return False



def fingerprint(st):
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]


def manifest_hash(row):
    return hashlib.sha256(json.dumps(row["files"],sort_keys=True,separators=(",",":")).encode()).hexdigest()


def total(row):
    return sum(size for size,_ in row["files"].values())


def folder(key,cfg=None):
    import model_paths as mp
    return mp.path(mp.read() if cfg is None else cfg,key)


def safe_file(root,name):
    p=root/name
    require(p.resolve().is_relative_to(root.resolve()) and not p.is_symlink() and
            p.is_file() and not any(q.is_symlink() for q in p.parents if q!=root and q.is_relative_to(root)),
            "模型文件缺失或链接无效")
    return p


def snapshot_state(key,root):
    return manifest_state(MODELS[key],root)


def manifest_state(row,root):
    count=0;files={}
    if not root.is_dir() or root.is_symlink():return 0,False
    for name,(size,_) in row["files"].items():
        try:
            p=safe_file(root,name);st=p.stat()
            if st.st_size==size:count+=size;files[name]=fingerprint(st)
        except (OSError,ValueError):pass
    if count!=total(row):return count,False
    marker=root/(".stargate-verified-"+row["revision"]+".json")
    try:
        require(marker.is_file() and not marker.is_symlink() and marker.stat().st_size<1<<20,"未校验")
        verified=json.loads(marker.read_text())
        valid=verified==dict(revision=row["revision"],manifest=manifest_hash(row),files=files)
    except (OSError,ValueError):valid=False
    return count,valid


def verify_snapshot(key,root,*,stamp=True):
    return verify_manifest(MODELS[key],root,stamp=stamp)


def verify_manifest(row,root,*,stamp=True):
    amount,verified=manifest_state(row,root)
    require(amount==total(row),"模型缺少固定版本组件，请检查 Data 盘")
    if verified:return amount
    files={}
    for name,(size,digest) in row["files"].items():
        g.check_stop()
        p=safe_file(root,name);st=p.stat()
        h=hashlib.sha256()
        with p.open("rb") as f:
            while block:=f.read(8<<20):g.check_stop();h.update(block)
        require(h.hexdigest()==digest and fingerprint(p.stat())==fingerprint(st),"模型权重校验失败 · "+name)
        files[name]=fingerprint(st)
    if stamp:
        marker=root/(".stargate-verified-"+row["revision"]+".json")
        with tempfile.NamedTemporaryFile(mode="w",dir=root,prefix=".stargate-verify-",delete=False) as f:
            json.dump(dict(revision=row["revision"],manifest=manifest_hash(row),files=files),f);pending=Path(f.name)
        try:pending.replace(marker)
        finally:pending.unlink(missing_ok=True)
    return amount


@functools.lru_cache(maxsize=8)
def sulphur_sha(path,fp):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        while data:=f.read(8<<20):g.check_stop();h.update(data)
    require(h.hexdigest()==SULPHUR_LOCAL["sha256"] and fingerprint(Path(path).stat())==list(fp),
            "Sulphur-3 GGUF 校验失败，请检查下载")
    return True


def sulphur_file(path,verify=False):
    import model_paths as mp
    require(path.is_file() and not path.is_symlink() and path.stat().st_size==SULPHUR_LOCAL["size"],
            "Sulphur-3 尚未下载完整")
    mp.inspect("fl2va",path)
    if verify:sulphur_sha(str(path),tuple(fingerprint(path.stat())))
    return path


def local_status(cfg=None):
    result={}
    for key,row in MODELS.items():
        p=folder(key,cfg);amount,verified=snapshot_state(key,p)
        python=LTX_PY if key==LTX25 else PY
        reason=(f"缺少权重 · {p} · {amount/1e9:.2f}/{total(row)/1e9:.2f} GB" if amount<total(row)
                else f"请校验固定版本权重 · {p}" if not verified else f"缺少运行环境 · {python}" if not os.access(python,os.X_OK) else "")
        result[key]=dict(local=True,present=amount,verified=verified,ready=not reason,path=str(p),reason=reason)
    return result


def catalog(cfg=None,remote=False):
    states=local_status(cfg)
    models=[]
    for key,m in MODELS.items():
        s=states[key]
        models.append(dict(name=key,label=m["label"],family="video-diffusers",variant="t2v",
                           modes=["t2v","i2v","flf2v","ref2v"] if key in (VACE,LTX25) else ["t2v","i2v"] if key in ("ltx",WAN22) else ["t2v"],
                           format="native LTX" if key==LTX25 else "diffusers",path=("CUDA · licensed weights" if key==LTX25 else "CUDA (on demand)") if remote else s["path"],
                           available=remote or s["ready"],local_reason="" if remote else s.get("reason",""),local=s["local"],local_ready=s["ready"],
                           verified=s["verified"],present=s["present"],bytes=total(m),size_gb=round(total(m)/g.GIB,2),
                           fps=m["fps"],license=m["license"],steps=m["steps"],gated=bool(m.get("gated"))))
    return models


def check_cloud(cfg,key):
    import ssh_node
    require(not cfg.get("tela"),"请选择标准 CUDA 节点")
    if key==LTX25:
        require(cfg["provider"] in ssh_node.PROVIDERS and cfg.get("cache") is True,"LTX 2.5 云端需要可核实用户授权预置权重的固定 SSH 节点与缓存")
    if cfg["provider"] not in ssh_node.PROVIDERS:
        require(cfg["provider"] in ("colab","modal","runpod") and "node_id" not in cfg and cfg["gpu"]!="T4",
                "请选择已支持的标准 CUDA 节点")
        if key in ("hunyuan","sulphur_bf16"):
            require(cfg["gpu"] in ("H100","H200","A100") and not cfg.get("fallback"),
                    "请选择固定的 80GB 级 A100/H100/H200，并关闭自动换卡")
        return
    link=ssh_node.lookup(cfg)
    node=ssh_node.saved(cfg["provider"])
    card=next((c for c in (node or {}).get("cards",[]) if c["uuid"]==link["uuid"] and c["gpu"]==cfg["gpu"]),None)
    require(card is not None and cfg["gpu"]!="T4","请使用经验证、支持 BF16 的 CUDA GPU")
    if key==LTX25:
        require(card["total"]>=44*1024 and card["driver"]>=570,"LTX 2.5 需要至少 48GB 级 BF16 CUDA GPU 和 570+ 驱动")
    elif key in ("hunyuan","sulphur_bf16"):
        require(card["total"]>=76*1024 and cfg["gpu"] in ("A100","H100","H200"),
                "HunyuanVideo / Sulphur BF16 需要已验证的 80GB 级 A100/H100/H200")
    else:
        require(card["total"]>=22*1024,"Wan / LTX 云端至少需要 24GB 级显存")


def weights(key):
    m=MODELS[key]
    row=dict(repo=m["repo"],revision=m["revision"],size=total(m),files={n:digest for n,(_,digest) in m["files"].items()},exact_files=True)
    if key==LTX25:row.update(gated=True,file_sizes={n:size for n,(size,_) in m["files"].items()})
    return dict(video_diffusers=row)


VACE_FIELDS={"vace_mode","last_image_path","refs","negative_prompt","guidance","conditioning_scale"}
LTX25_FIELDS={"ltx25_mode","ltx25_offload","ltx25_strength","last_image_path","refs","ltx25_keyframe_indices"}

def ltx25_inputs(p,media):
    mode=p.get("ltx25_mode","i2v" if p.get("image_path") else "t2v")
    require(mode in ("t2v","i2v","flf2v","ref2v"),"LTX 2.5 模式无效")
    first,last=p.get("image_path"),p.get("last_image_path")
    require(bool(first)==(mode in ("i2v","flf2v")) and bool(last)==(mode=="flf2v"),"请核对首尾关键帧")
    refs=p.get("refs")
    if mode=="ref2v":
        require(type(refs) is dict and set(refs)<={"images","videos","audios"} and not refs.get("videos") and not refs.get("audios"),"LTX 2.5 时序关键帧仅接收图片")
        pics=refs.get("images")
        require(type(pics) is list and 2<=len(pics)<=5,"请选择按时间排序的 2–5 张关键帧图片")
    else:
        require(not refs,"当前模式不接收额外参考素材")
        pics=[x for x in (first,last) if x]
    require(all(type(x) is str and Path(x).suffix.lower() in (".jpg",".jpeg",".webp",".png") for x in pics),"关键帧图片格式无效")
    require(len(set(pics))==len(pics),"关键帧不可重复")
    paths=[str(media(x)) for x in pics]
    require(all(0<Path(x).stat().st_size<=64*1024**2 for x in paths),"关键帧图片超过 64 MiB 或不可用")
    strength=p.get("ltx25_strength",0.8);offload=p.get("ltx25_offload","disk")
    require(type(strength) in (float,int) and .1<=strength<=1 and offload in ("disk","cpu"),"LTX 2.5 关键帧强度或 offload 无效")
    timeline={}
    if "ltx25_keyframe_indices" in p:
        indices=p["ltx25_keyframe_indices"]
        output=math.floor(p["seconds"]*24+.5)
        require(mode=="ref2v" and type(indices) is list and len(indices)==len(pics)
                and all(type(i) is int for i in indices) and indices==sorted(set(indices))
                and indices[0]==0 and indices[-1]==output-1,"时序关键帧必须从 0 到成片末帧，按时间严格排列")
        timeline["ltx25_keyframe_indices"]=indices.copy()
    return dict(ltx25_mode=mode,ltx25_strength=strength,ltx25_offload=offload,images=paths,**timeline)


def vace_inputs(p,media,seconds):
    mode=p.get("vace_mode","t2v")
    require(mode in ("t2v","i2v","flf2v","ref2v"),"请选择有效的 VACE 模式")
    first,last=p.get("image_path"),p.get("last_image_path")
    require(bool(first)==(mode in ("i2v","flf2v")) and bool(last)==(mode=="flf2v"),
            "请检查 VACE 首帧与尾帧")
    pics=[i for i in (first,last) if i]
    videos=[]
    if mode=="ref2v":
        refs=p.get("refs")
        require(type(refs) is dict and set(refs)<={"images","videos","audios"} and not refs.get("audios"),
                "VACE 参考生成不接收音频")
        pics=refs.get("images",[])
        clips=refs.get("videos",[])
        require(type(pics) is list and len(pics)<=3 and type(clips) is list and len(clips)<=2 and (pics or clips),
                "VACE 需参考图或引导视频，最多 3 张图、1 段引导和 1 段蒙版")
        for row in clips:
            require(type(row) is dict and set(row)<={"video","audio"} and not row.get("audio") and
                    isinstance(row.get("video"),str) and Path(row["video"]).suffix.lower() in (".mp4",".mov",".m4v",".webm",".mkv"),
                    "VACE 请使用无绑定音轨的引导视频或蒙版视频")
            path=str(media(row["video"]))
            info,duration,_=g.probe(path)
            require(info and duration+1/16>=seconds,"引导和蒙版视频必须覆盖所选时长，请缩短生成秒数")
            videos.append((path,None))
    else:
        require(not p.get("refs"),"当前 VACE 模式不接收额外参考素材")
    images=[]
    for name in pics:
        require(isinstance(name,str) and Path(name).suffix.lower() in (".jpg",".jpeg",".webp",".png"),"VACE 参考图格式无效")
        path=Path(media(name))
        require(0<path.stat().st_size<=64*1024**2,"VACE 单张图片不能超过 64 MiB")
        images.append(str(path))
    negative=p.get("negative_prompt","")
    guidance=p.get("guidance",5.0)
    scale=p.get("conditioning_scale",1.0)
    require(isinstance(negative,str) and len(negative)<=4000 and "\0" not in negative,"VACE 负面提示词无效")
    require(type(guidance) in (float,int) and 1<=guidance<=12 and type(scale) in (float,int) and 0<=scale<=2,
            "请检查 VACE 引导强度和控制强度")
    return dict(vace_mode=mode,images=images,videos=videos,negative_prompt=negative.strip(),
                guidance=guidance,conditioning_scale=scale)


def resolve(data,media,cloud=None):
    key=data.get("model");p=data["params"]
    require(isinstance(key,str) and key in MODELS and p.get("mode")=="diffusers_video","视频模型无效")
    m=MODELS[key]
    require(set(p)<=({"mode","prompt","seed","resolution","portrait","seconds","steps","image_path",
                     "duration_mode","quality","width","height","length","sampler_name","output_width","output_height"}|LICENSE_FIELDS|(VACE_FIELDS if key==VACE else LTX25_FIELDS if key==LTX25 else set()))
            and p.get("duration_mode","manual")=="manual" and not data.get("auto_face") and not data.get("auto_relay"),
            "此模型不能使用 H3 专属参数")
    text=p.get("prompt")
    require(type(text) is str and 0<len(text.strip())<=4000 and "\0" not in text,"请输入提示词，最多 4000 字")
    steps,seconds,seed=p.get("steps"),p.get("seconds"),p.get("seed",-1)
    require(type(steps) is int and 4<=steps<=60 and type(seconds) in (int,float) and 0<seconds<=5,"单次采样时长需大于零且不超过 5 秒，采样 4–60 步")
    if key==LTX25:require(steps==11,"LTX 2.5 Distilled 固定 8+3 次去噪")
    require(type(seed) is int and -1<=seed<2**31,"种子无效")
    if seed<0:seed=secrets.randbelow(2**31)
    res=p.get("resolution");portrait=p.get("portrait",False)
    require(type(res) is str and res in (LTX25_SIZES if key==LTX25 else SIZES) and type(portrait) is bool,"尺寸无效")
    require(key!="wan21" or res!="720","Wan 2.1 1.3B 使用 480p 或预览")
    quality=p.get("quality","native")
    require(quality in ("native","1080") or key in (WAN22,LTX25) and res=="720" and quality=="720","请选择原始尺寸、适用的 720p 无缩放裁剪或 1080p")
    if key==LTX25:
        require(seconds<=(3 if res=="1080" else 5),"LTX 2.5 1080p 验证阶段单次最多 3 秒")
        require(quality=="native" or quality==res and res in ("720","1080"),"LTX 2.5 仅输出原始尺寸或同级无放大裁剪")
    w,h=LTX25_SIZES[res] if key==LTX25 else (1280,720 if key==VACE else 736) if key in (VACE,WAN22) and res=="720" else SIZES[res];w,h=(h,w) if portrait else (w,h)
    vace=vace_inputs(p,media,seconds) if key==VACE else None
    ltx25=ltx25_inputs(p,media) if key==LTX25 else None
    image=None if vace or ltx25 is not None else p.get("image_path")
    require(not image or key in ("ltx",WAN22) and type(image) is str and Path(image).suffix.lower() in (".jpg",".jpeg",".webp",".png"),
            "此系列仅 LTX-Video 与 Wan 2.2 TI2V 支持首帧")
    images=ltx25["images"] if ltx25 is not None else [str(media(image))] if image else []
    if images:require(Path(images[0]).stat().st_size<=64*1024**2,"首帧图片不能超过 64 MiB")
    accepted=license_scope(p,key,bool(cloud))
    if cloud:check_cloud(cloud,key)
    else:
        status=local_status().get(key,{})
        require(status.get("ready"),status.get("reason") or "请确认本机模型目录、校验和运行环境")
    # The sampler needs stride*k+1 frames. Export only the requested frames
    # at native speed; additional samples never extend the storyboard.
    fps=m["fps"]
    output_frames=max(1,math.floor(seconds*fps+.5))
    seconds=output_frames/fps
    frames=1+math.ceil(max(output_frames,fps)/m["stride"])*m["stride"]
    require((frames-1)%m["stride"]==0,"帧数不符合模型步长")
    p.update(seed=seed,width=w,height=h,length=frames,quality=quality,sampler_name="Diffusers",duration_mode="manual")
    spec=dict(mode="diffusers_video",video_diffusers=True,family=key,model=key,
              backend="cloud" if cloud else "video_mps",prompt=text.strip(),seconds=seconds,steps=steps,
              seed=seed,width=w,height=h,frames=frames,fps=fps,quality=quality,images=images,videos=[],sounds=[],
              windows=1,weights=weights(key) if cloud else {},local_files={},
              sampler="Diffusers",weight_names=dict(base=m["label"],repo=m["repo"]))
    if key==WAN22:
        out=(720,1280) if portrait else (1280,720)
        if quality=="native":out=(w,h)
        elif quality=="1080":out=(1080,1920) if portrait else (1920,1080)
        spec.update(sampler="UniPC",output_width=out[0],output_height=out[1])
        p.update(sampler_name="UniPC",output_width=out[0],output_height=out[1])
    if ltx25 is not None:
        out=(w,h) if quality=="native" else ((720,1280) if portrait else (1280,720)) if quality=="720" else ((1080,1920) if portrait else (1920,1080))
        spec.update(ltx25,sampler="LTX Distilled 8+3",output_width=out[0],output_height=out[1])
        p.update(sampler_name="LTX Distilled 8+3",output_width=out[0],output_height=out[1],**{k:ltx25[k] for k in ("ltx25_mode","ltx25_strength","ltx25_offload")})
    if vace:
        spec.update(vace,sampler="UniPC")
        p.update(sampler_name="UniPC",**{k:vace[k] for k in ("vace_mode","guidance","conditioning_scale","negative_prompt")})
    if accepted:spec["model_license"]=accepted
    if cloud:spec.update(cloud=cloud,workbench=True)
    else:spec["model_folder"]=str(folder(key))
    return spec


def review(s):
    m=MODELS[s["family"]]
    gb=0 if s["family"]==LTX25 else round(total(m)/1e9,2)
    notes=[f"{m['repo']} · {gb} GB · {s['fps']} fps · silent video / 无内置音轨",
           "确认后节点按需下载并校验固定版本权重。首次安装和校验计入任务时限，缓存取决于当前环境设置。 / The node fetches verified weights. Cache life depends on the environment."]
    if s["family"]==WAN22:
        notes.append(f"原生采样 / Native sampling {s['width']}×{s['height']} → 成片 / Export {s['output_width']}×{s['output_height']}"+(" · 无缩放裁剪 / crop only, no upscale" if s["quality"]=="720" else " · 原始尺寸 / native" if s["quality"]=="native" else " · 放大 / upscale"))
        notes.append("Wan 2.2 TI2V 5B · Apache 2.0 · 原生 24 fps · 支持单首帧，按需 CPU offload / Native 24 fps, one first frame, CPU offload.")
    if s["family"]=="hunyuan":
        notes.append("原版 Tencent Hunyuan Community License；已确认实际使用地、节点地域及许可用途（不含欧盟、英国、韩国）。 / Licensed location, node and use confirmed; EU, UK and South Korea excluded.")
    if s["family"]=="ltx":
        notes.append("LTX-Video 2B v0.9 · RAIL-M · 仅学术/研究用途 · 不可商用。 / Academic or research use only, not commercial.")
    uploads=["首帧 / First frame"] if s["images"] else []
    if s["family"]==LTX25:
        notes=[f"{m['repo']} · 71.115 GB · 官方许可预置权重（不自动下载） / Gated, preloaded only",
               f"两阶段 8+3 · BF16 · {s['ltx25_offload']} offload · 24 fps · {s['width']}×{s['height']} → {s['output_width']}×{s['output_height']} (crop only/no upscale) · 无音轨 / no audio",
               "LTX 2.x Community License：已确认合法用途，模型本身需在 Hugging Face 本人接受条款并预置。48GB GPU 实测性能待验证；首次隔离环境安装和权重 SHA-256 校验计入任务时限。 / Gated license; preloaded weights, first setup and SHA verification count toward timeout. 48GB performance not yet live-validated."]
        uploads=[f"时序关键帧 / Timeline keyframes × {len(s['images'])} · {s['ltx25_strength']}"] if s["images"] else []
        if "ltx25_keyframe_indices" in s:
            notes.append("成片关键帧（0 起算）/ Output-frame anchors: "+", ".join(map(str,s["ltx25_keyframe_indices"])))
    if s["family"]==VACE:
        uploads=[]
        if s["images"]:uploads.append(("参考图 / References" if s["vace_mode"]=="ref2v" else "关键帧 / Keyframes")+f" × {len(s['images'])}")
        if s["videos"]:uploads.append("引导视频 / Guide · "+str(s["seconds"])+" s")
        if len(s["videos"])==2:uploads.append("蒙版视频 / Mask · "+str(s["seconds"])+" s")
        notes.append(f"VACE · CFG {s['guidance']} · Control {s['conditioning_scale']} · 16 fps · 无音轨 / No audio")
    return dict(workbench=True,model=m["label"],weights=s["weight_names"],download=gb,windows=1,
                mode=s["mode"],width=s["width"],height=s["height"],steps=s["steps"],sampler=s["sampler"],
                seed=s["seed"],seconds=s["seconds"],prompt=s["prompt"],negative=s.get("negative_prompt",""),loras=[],
                photos=[Path(x).name for x in s["images"]],uploads=uploads,
                notes=notes)


def part(s,batch):
    data={k:s[k] for k in ("mode","family","width","height","seconds","fps","frames","prompt","steps","seed")}
    if s["family"]==VACE:
        data.update({k:s[k] for k in ("vace_mode","guidance","conditioning_scale","negative_prompt")})
        data["pictures"]=[batch.asset(image,"image") for image in s["images"]]
        data["clips"]=[batch.asset(path,"vace",s["frames"]) for path,_ in s["videos"]]
    elif s["family"]==LTX25:
        names=[batch.asset(image,"image") for image in s["images"]]
        n=len(names);indices=[0] if n==1 else [round(i*(s["frames"]-1)/(n-1)) for i in range(n)] if n else []
        if "ltx25_keyframe_indices" in s:
            indices=list(s["ltx25_keyframe_indices"])
            indices[-1]=s["frames"]-1
            data["keyframe_timeline"]=True
        data.update(ltx25_offload=s["ltx25_offload"],ltx25_mode=s["ltx25_mode"],keyframes=[dict(image=name,index=i,strength=s["ltx25_strength"]) for name,i in zip(names,indices)])
    elif s["images"]:data["image"]=batch.asset(s["images"][0],"image")
    return data


def render(s,dest,expected=None):
    import colab_workbench as wb
    from resource_guard import Budget
    g.room(dest,4*g.GIB)
    if s.get("cloud"):
        require(wb.stamp(s)==expected,"素材或权重已变化，请重新确认")
    with tempfile.TemporaryDirectory(dir=dest,prefix=".video-") as d:
        tmp=Path(d)
        batch=wb.Packet(s,tmp,expected)
        data=part(s,batch)
        native=dest/"native.mp4"
        if s.get("cloud"):
            batch.parts.append(data);batch.outputs.append(native);batch.finish()
        else:
            require(snapshot_state(s["family"],Path(s["model_folder"]))[1],"模型校验已过期，请重新验证")
            if s["family"]==LTX25:
                data=dict(parts=[data],weights=weights(LTX25),model_license=s["model_license"])
            (tmp/"job.json").write_text(json.dumps(data))
            with g.model_lock():
                python=LTX_PY if s["family"]==LTX25 else PY
                g.run([python,"-IBu",RES/"video_worker.py",tmp,Path(s["model_folder"])],
                      {"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
                       "TOKENIZERS_PARALLELISM":"false","PYTORCH_ENABLE_MPS_FALLBACK":"1"},
                      Budget(g.ROOT,image=True))
                # Some external file systems advance ctime on a safetensors
                # mapping. Revalidate against the pinned digests, never just
                # trust a changed timestamp or skip the next launch check.
                folder_path=Path(s["model_folder"])
                if not snapshot_state(s["family"],folder_path)[1]:
                    g.say("STAGE 校验外置盘模型文件 · SHA-256")
                    verify_snapshot(s["family"],folder_path)
            (tmp/"result.mp4").replace(native)
        info,_,sound=g.probe(native)
        require(not sound and (info["width"],info["height"])==(s["width"],s["height"]) and
                int(info["nb_frames"])==s["frames"] and Fraction(info["avg_frame_rate"])==s["fps"],
                "视频尺寸、帧率、帧数或音轨不符")
        g.check_stop()
        filters=[]
        # Diffusion requires 4n+1 frames. Keep both generated endpoints in
        # the exact-duration 4n-frame export when the user supplied a tail.
        output_frames=round(s["seconds"]*s["fps"])
        if s.get("vace_mode")=="flf2v" or s.get("ltx25_mode") in ("flf2v","ref2v"):
            filters += [f"select='lt(n,{output_frames-1})+eq(n,{s['frames']-1})'",f"setpts=N/({s['fps']}*TB)"]
        if s["quality"]=="720":
            require(s["family"] in (WAN22,LTX25),"无效的 720p 裁剪")
            filters.append(f"crop={s['output_width']}:{s['output_height']},setsar=1")
        if s["quality"]=="1080" and s["family"]==LTX25:
            filters.append(f"crop={s['output_width']}:{s['output_height']},setsar=1")
        elif s["quality"]=="1080":
            w,h=(1920,1080) if s["width"]>=s["height"] else (1080,1920)
            filters.append(f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1")
        args=["-vf",",".join(filters)] if filters else []
        movie=tmp/"final.mp4"
        g.say(f"STAGE 导出 · {s['fps']} fps")
        g.ff("-i",native,"-an",*args,"-frames:v",str(output_frames),"-c:v","libx264","-pix_fmt","yuv420p","-crf","14","-movflags","+faststart",movie)
        info,duration,audio=g.probe(movie)
        require(not audio and abs(duration-s["seconds"])<.065 and Fraction(info["avg_frame_rate"])==s["fps"],"成片时长或帧率不符")
        if s["family"] in (WAN22,LTX25):require((info["width"],info["height"])==(s["output_width"],s["output_height"]),"成片尺寸不符")
        g.check_stop();movie.replace(dest/"video.mp4");g.say("RESULT "+str(dest/"video.mp4"))


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser(description="Verify an existing pinned video model snapshot without running inference")
    cli.add_argument("--verify",choices=LOCAL_MODELS,required=True)
    cli.add_argument("folder",type=Path)
    args=cli.parse_args()
    print(f"Verified {verify_snapshot(args.verify,args.folder.expanduser().resolve())} bytes")
