"""Project-owned storyboard queue. One reviewed SSH scope, sequential admission, no replay on crash."""
import copy
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import subprocess
from fractions import Fraction
import threading
import time
from contextlib import ExitStack

import asset_trash, cloud, duration, jobs, model_paths, pipeline as g, ssh_node, storyboard, work_hold
import video_models as vm
import storyboard_resources as sr
from pipeline import require

LOCK=threading.RLock()
PENDING={}
LIVE={"queued","running","stopping"}
ID=re.compile(r"[a-f0-9]{32}")
EXTS=work_hold.NAME
LIMIT=4*1024**2
FIXED={"hyperstack","deepinfra_ssh"}
TAILS=(22,39,56)
AUTO_MODES=("t2v","ref2v","i2v","flf2v")

def path(server,resource=None):return sr.scoped_path(server,resource) if resource else server.RT/"storyboard-batch.json"
def lockfile(server,resource=None):return sr.scoped_path(server,resource,lock=True) if resource else server.RT/".storyboard-batch.lock"
def stopfile(server,batch):return server.RT/(".storyboard-stop-"+batch)

def atomic(target,value):
    require(not target.is_symlink(),"分镜记录路径无效")
    payload=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    require(len(payload)<=LIMIT,"分镜记录过大")
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix=".storyboard-",delete=False) as f:
        name=Path(f.name);f.write(payload);f.flush();os.fsync(f.fileno())
    try:os.replace(name,target)
    finally:name.unlink(missing_ok=True)

def read_path(p,scoped=False):
    if not p.exists() and not p.is_symlink():return None
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=LIMIT,"分镜队列记录无效")
    obj=json.loads(p.read_text())
    require(isinstance(obj,dict) and obj.get("schema")==1 and ID.fullmatch(obj.get("id","")),"分镜队列记录无效")
    if scoped:require(sr.valid(obj.get("resource")) and obj["resource"]["key"]==p.stem,"分镜资源记录无效")
    return obj

def read(server,resource=None):
    return read_path(path(server,resource),scoped=resource is not None)

def acquire(server,resource=None):
    return sr.lock(lockfile(server,resource))

def scoped_records(server,refresh=False):
    rows=[]
    for p in sr.record_paths(server):
        r=read_path(p,scoped=True)
        if r and refresh and r["status"] in LIVE:
            fd=acquire(server,r["resource"])
            if fd is not None:
                try:
                    # Read again under the actual resource lock; a previous
                    # owner may have completed between discovery and lock.
                    r=read(server,r["resource"])
                    if r and r["status"] in LIVE:
                        r["status"]="interrupted";r["message"]="工作台服务已结束；未自动重投剩余分镜，请核对作品后重新选择。"
                        for shot in r["shots"]:
                            if shot["status"] in ("queued","preparing","running"):shot.update(status="interrupted")
                        save(server,r)
                finally:os.close(fd)
        if r:rows.append(r)
    return rows

def archive_path(server,batch,create=False):
    require(type(batch) is str and ID.fullmatch(batch),"分镜批次编号无效")
    base=sr.directory(server,create=create)/"history"
    if create:base.mkdir(mode=0o700,exist_ok=True)
    if base.exists() or base.is_symlink():
        st=base.lstat()
        require(base.is_dir() and not base.is_symlink() and st.st_uid==os.getuid() and not st.st_mode&0o077,"分镜历史目录无效")
    return base/(batch+".json")

def archive_terminal(server,r):
    if r is None:return
    require(r["status"] not in LIVE,"不能覆盖运行中的分镜")
    destination=archive_path(server,r["id"],create=True)
    if destination.exists():
        require(read_path(destination)==r,"分镜历史记录冲突")
    else:atomic(destination,r)

def legacy_observation(server):
    # Shared lock means no legacy exclusive renderer owns it, regardless of
    # other new-version batches. Never rewrite the old journal.
    fd=sr.legacy_shared(server)
    try:
        r=read(server)
        if r and r["status"] in LIVE and fd is not None:
            r=copy.deepcopy(r);r["status"]="interrupted";r["message"]="旧版工作台已结束；不会自动重投。"
            for shot in r["shots"]:
                if shot["status"] in ("queued","preparing","running"):shot.update(status="interrupted")
        return r,fd is None
    finally:
        if fd is not None:os.close(fd)

def legacy_guard(server,selected):
    fd=sr.legacy_shared(server)
    if fd is not None:return fd
    # The locked old journal must identify a distinct pinned host/GPU.
    # Cannot infer identity merely from provider/GPU marketing names.
    sr.coexist(server,selected,read(server))
    return None

def assert_available(server,selected,rows):
    owner=getattr(server,"QUEUE_OWNER_ID",None)
    for r in rows:
        if r["status"] not in LIVE:continue
        require(not(owner and r.get("owner_session")==owner),"本窗口已有正在运行的分镜批次")
        require(not sr.conflict(selected,r.get("resource")),"同一物理节点正在运行另一批次；可导入编辑，等待它完成后提交")

def stamp(p):
    st=Path(p).stat()
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]

def asset_stamps(plan):
    names=sorted(asset_trash.ids({"params":plan["params"],"source":plan.get("source")}))
    require(len(names)<=80,"分镜素材过多")
    return {name:stamp(jobs.media(name)) for name in names}

def check_assets(record):
    require(all(stamp(jobs.media(name))==sig for name,sig in record["assets"].items()),"待生成分镜素材已变化，停止剩余任务；请重新核对")

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def weight_signature(spec):
    if spec.get("magi"):
        from magi_fetch import VARIANTS
        return fingerprint([spec["model"],VARIANTS[spec["model"]].digest])
    if spec.get("workbench"):return fingerprint(spec["weights"])
    if spec.get("video_diffusers"):
        return fingerprint([spec["family"],spec["model_folder"],vm.MODELS[spec["family"]]["revision"]])
    # Local model paths and adapters are stable. Fingerprint only resolved
    # weight files, not generated previous frames or source video.
    items={}
    for key in ("model","clip","vae","audio_vae","lora","viggle","donor","relay","decoder"):
        val=spec.get(key)
        if val and Path(str(val)).is_file():items[key]=[str(val),stamp(val)]
    for key in ("extra_loras","refmods"):
        items[key]=[[str(row[0]),stamp(row[0]),*row[1:]] for row in spec.get(key,[]) if Path(row[0]).is_file()]
    return fingerprint(items)

def save(server,rec):
    # Only the owner can execute the in-memory plan. Journal only media IDs
    # and immutable resource identity, never full prompts/approval arguments.
    x=rec.get("resource")
    if x:sr.directory(server,create=True)
    atomic(path(server,x),journal(rec))

def journal(rec):
    ids=sorted({name for e in plans(rec) for name in e["assets"]}) if rec["status"] in LIVE else []
    return dict(rec,plans=ids)

_UNSET=object()
def status(server,selected=_UNSET,requested=None):
    with LOCK:
        records=scoped_records(server,refresh=True)
        legacy,legacy_busy=legacy_observation(server)
        owner=getattr(server,"QUEUE_OWNER_ID",None)
        owned=[r for r in records if owner and r.get("owner_session")==owner]
        candidates=owned or []
        # Old no-selector clients can inspect a single project record.
        # New UI always supplies a selection (possibly null/unverified).
        if selected is _UNSET:
            if legacy:records.append(legacy)
            candidates=[r for r in records if r["status"] in LIVE] or owned or records
            r=max(candidates,key=lambda v:v.get("created",0),default=None)
            return {"batch":public(server,r) if r else None}
        if legacy:records.append(legacy)
        r=max(candidates,key=lambda v:(v["status"] in LIVE,v.get("created",0)),default=None)
        if requested is not None:
            require(type(requested) is str and ID.fullmatch(requested),"分镜批次编号无效")
            r=next((v for v in records if v["id"]==requested),None) or read_path(archive_path(server,requested))
        others=[public(server,x) for x in records if x["status"] in LIVE and (not r or x["id"]!=r["id"])]
        message="";history=None
        try:
            cfg=None if selected=={"provider":"local"} else selected
            if type(selected) is not dict or cfg and cfg.get("provider") not in FIXED:raise ValueError()
            x=sr.resource(cfg)
            if r is None:
                history=max((v for v in records if v["status"] not in LIVE and "resource" in v and sr.conflict(x,v["resource"])),key=lambda v:v.get("created",0),default=None)
            if any(v["status"] in LIVE and (not r or v["id"]!=r["id"]) and "resource" in v and sr.conflict(x,v["resource"]) for v in records):
                message="same_node"
            if legacy_busy:
                known=sr.legacy_resource(server,legacy)
                if known is None:message="legacy_unknown"
                elif sr.conflict(x,known):message="same_node"
        except (ValueError,KeyError,OSError,TypeError):
            message="unverified_node" if others or legacy_busy else ""
        return {"batch":public(server,r) if r else None,"other_batches":others,"conflict":message,"history_batch":public(server,history) if history else None}

def public(server,r):
    rows=[]
    owner=r.get("owner_session")
    session=getattr(server,"QUEUE_OWNER_ID",None)
    owner_local=(owner==session) if owner and session else None
    for shot in r["shots"]:
        d={k:shot.get(k) for k in ("title","index","status","job","output","message","progress","continuation_info","segment","segments","acting")}
        # The shared record belongs to the project, not necessarily this
        # server's in-memory job table. A foreign leaf is not a failed render.
        d["job_local"]=False
        if shot["status"]=="running" and shot.get("job"):
            try:
                state=server.job_status(shot["job"])
                d["job_local"]=state.get("owned") is True
                if d["job_local"]:
                    progress=state.get("progress",0)
                    if shot.get("segments",1)>1 and progress is not None:
                        progress=((shot.get("segment",1)-1)*100+progress)/shot["segments"]
                    d.update(progress=progress,message=state.get("note",""))
            except (KeyError,ValueError,FileNotFoundError):pass
            if owner_local is None:owner_local=d["job_local"] # legacy running records
            if not d["job_local"]:d["progress"]=None
        rows.append(d)
    return dict(id=r["id"],status="stopping" if r["status"] in LIVE and stopped(server,r) else r["status"],shots=rows,message=r.get("message",""),output=r.get("output",""),
                owner_local=owner_local,count=len(rows),provider=(r.get("cloud") or {}).get("provider","local"),gpu=(r.get("cloud") or {}).get("gpu",""),merge=r["merge"],relay=r["relay"])

def static_params(entry):
    p=copy.deepcopy(entry["params"])
    mask=p.pop("segment_mask",None)
    if entry.get("sound") and p["mode"] not in ("diffusers_video","magi2"):
        source=entry["sound"] in ("source","forced","原声","原声音频")
        if p["mode"]=="viggle":p["swap_audio"]="source" if source else "generate"
        else:
            p["mute"]=False
            if source:
                audio=(p.get("refs",{}).get("videos") or [{}])[0].get("video")
                require(audio and g.probe(jobs.media(audio))[2],"原片没有可用的声音")
                p["soundtrack"]=audio
            else:p.pop("soundtrack",None)
    return p,mask

def validate_range(plan):
    if not (plan.get("slice") or plan.get("pass")):return
    source=plan.get("source");r=plan.get("range") or {}
    require(source and type(r.get("start")) in (int,float) and type(r.get("end")) in (int,float),"缺少原片截取范围")
    _,seconds,_=g.probe(jobs.media(source))
    require(0<=r["start"]<r["end"]<=seconds+.045,"分镜超出原片时长")

def supports_frame(model,p):
    if p.get("mode") in AUTO_MODES:return True
    if p.get("mode")=="magi2":return p.get("magi_mode") in ("t2v","i2v","ref2v")
    return p.get("mode")=="diffusers_video" and (model in ("ltx",vm.VACE,vm.WAN22) or model==vm.LTX25 and p.get("ltx25_mode")!="ref2v")


def exact_sample(e,spec):
    """Check frozen raw and presentation contracts independently."""
    x=e["exact"];fps=x["fps"];sample=x.get("sample_frames",x["frames"])
    require(math.isclose(float(spec["seconds"])*fps,sample,abs_tol=1e-6) and spec.get("fps",24)==fps
            and spec.get("frames",0)>=sample and spec.get("windows",1)==1,
            "模型无法保持分镜精确帧数或采样范围")
    final=dict(frames=x["frames"],fps=fps)
    if spec.get("video_diffusers"):
        w,h=spec.get("output_width",spec["width"]),spec.get("output_height",spec["height"])
        if spec["quality"]=="1080":w,h=(1920,1080) if w>=h else (1080,1920)
        final.update(width=w,height=h,silent=True)
    if "sample_frames" not in x:return final,None
    if spec.get("magi"):
        raw=dict(frames=sample,fps=fps,width=spec["width"],height=spec["height"],silent=False)
        require(x["output"]==[raw["width"],raw["height"]],"MAGI-2 成片画幅已改变")
    elif spec.get("video_diffusers"):
        raw=dict(final,frames=sample)
        require(x["output"]==[raw["width"],raw["height"]],"转换后模型导出画幅已改变")
    else:
        q=spec.get("portable_timeline")
        require(q==dict(zip(("width","height"),x["output"])) and spec.get("mute") and spec["quality"]=="native","精确时间轴或导出设置已改变")
        raw=dict(frames=sample,fps=fps,width=spec["width"],height=spec["height"],silent=True)
    final.update(width=x["output"][0],height=x["output"][1],silent=True)
    return final,raw


def normalize_entry(raw,i):
    require(isinstance(raw,dict) and set(raw)<={"title","index","model","params","source","carry","slice","range","pass","sound","exact","reframe","acting","directorWindows","frameSource"} and
            type(raw.get("index")) is int and 0<=raw["index"] and isinstance(raw.get("title"),str) and len(raw["title"])<=180,
            "分镜编号或标题无效")
    e=copy.deepcopy(raw)
    p=e.get("params")
    require(isinstance(p,dict) and p.get("mode") in (*AUTO_MODES,"viggle","magi2","diffusers_video") and isinstance(e.get("model"),str) and len(e["model"])<=256,
            "未知的分镜工作流")
    carry=e.get("carry",0)
    require(type(e.get("pass")) is bool and type(e.get("slice")) is bool and
            (carry is None or type(carry) is int and carry in (0,*TAILS) or type(carry) is str and carry in ("auto","off")),"分镜指令无效")
    if carry=="auto":
        require(i>0 and not e["pass"] and supports_frame(e["model"],p),"自动末帧需要已选的上一镜和支持首帧的生成模式")
        require(not any(x.get("frame")==0 for x in p.get("guides",[])),"自动末帧不能覆盖指定的第 0 帧")
    elif carry in TAILS:
        require(i>0 and not e["pass"] and p["mode"] in ("t2v","ref2v"),"固定尾段需要已选上一镜")
    e["carry"]=carry or 0
    if "frameSource" in e:
        require(type(e["frameSource"]) is int and 0<=e["frameSource"]<i and
                carry=="auto" and p["mode"]=="t2v","回切机位只能使用本批已完成的早期镜头")
    require(type(e.get("acting",False)) is bool,"表演检查参数无效")
    if "directorWindows" in e:
        values=e["directorWindows"]
        require(p["mode"] in AUTO_MODES and not e["pass"] and "exact" not in e and
                type(values) is list and len(values)==3 and all(type(x) is str and x.strip() and
                len(x)<=8000 and "\0" not in x and "||" not in x for x in values),"长镜头分段提示无效")
    if "reframe" in e:
        require(not e["pass"] and "exact" not in e,"原片直出和精确锚点分镜不能叠加数字构图")
        e["reframe"]=storyboard.camera_path(e["reframe"])
    if "exact" in e:
        x=e["exact"];model=e["model"]
        retarget=type(x) is dict and "sample_frames" in x
        magi=p["mode"]=="magi2";fps=vm.MODELS[model]["fps"] if model in vm.MODELS else p.get("fps") if magi else 24
        h3=p["mode"] in AUTO_MODES and model not in vm.MODELS
        mode=p.get("magi_mode") if magi else p.get("ltx25_mode") if model==vm.LTX25 else p.get("vace_mode") if model==vm.VACE else p["mode"] if h3 else ("i2v" if p.get("image_path") else "t2v")
        supported=(p["mode"]=="flf2v" and h3 and p.get("quality") not in ("60","4k","fit60")
                   or p["mode"]=="diffusers_video" and (model==vm.VACE and mode=="flf2v" or model==vm.LTX25 and mode in ("flf2v","ref2v")))
        require(type(x) is dict and type(x.get("fps")) is int and x["fps"]==fps and type(x.get("frames")) is int
                and not e["pass"] and not e["slice"] and e["carry"]=="off" and not e.get("source") and not e.get("sound") and not p.get("longform"),
                "精确分镜帧数或模式无效")
        if retarget:
            strategy=x.get("strategy");sample=x["sample_frames"];head=x.get("trim_head");output=x.get("output")
            require(set(x)=={"frames","fps","sample_frames","trim_head","output","strategy"}
                    and fps in (16,24,25,30) and type(sample) is int and (5 if h3 else 2)<=sample<=(15*fps if magi else 360)
                    and type(head) is int and head in (0,1) and x["frames"]==sample-head
                    and type(output) is list and len(output)==2 and all(type(v) is int and 0<v<=4096 and v%2==0 for v in output)
                    and (h3 or magi or p["mode"]=="diffusers_video" and model in vm.MODELS) and
                    (strategy=="timed" and (mode=="flf2v" or mode=="ref2v" and (h3 or model==vm.LTX25))
                     or strategy=="split" and mode=="flf2v"
                     or strategy=="start" and mode=="i2v" and (h3 or magi or model in ("ltx",vm.WAN22,vm.LTX25,vm.VACE))
                     or strategy=="text" and mode=="t2v"
                     or strategy=="refs" and (h3 or magi or model==vm.VACE) and mode=="ref2v")
                    and (not head or strategy in ("split","timed"))
                    and (not h3 or p.get("portable_timeline")==dict(zip(("width","height"),output)) and p.get("mute") is True),
                    "转换分镜的帧数、模式或画幅无效")
        else:
            sample=x["frames"]
            require(set(x)=={"frames","fps"} and (5 if h3 else 2)<=sample<=360 and supported,"精确分镜帧数或模式无效")
        require(type(p.get("seconds")) in (int,float) and math.isclose(p["seconds"]*fps,sample,abs_tol=1e-6),"转换分镜采样时长无效")
    licensed=e["model"] in (*vm.SULPHUR_MODELS,"hunyuan","ltx",vm.LTX25)
    fields={k for k in p if k.startswith("license_")}
    require(fields<=vm.LICENSE_FIELDS and (not fields or licensed),"无效的模型许可信息")
    if not e["pass"] and licensed:e["needs_license"]=True
    if e["slice"] and not e["pass"]:
        clips=(p.get("refs") or {}).get("videos") or []
        require(clips and e.get("source")==(clips[0] if p["mode"]=="magi2" else clips[0].get("video")),
                "分镜截取的源视频与已选素材不符")
    if p["mode"] in ("diffusers_video","magi2"):
        require(e.get("sound") in ("",None,"generate","generated","生成","生成音频") or e["pass"],"该模型不支持绑定 H3 原声音轨")
        require(not e["slice"] or e["pass"] or (p.get("refs") or {}).get("videos"),"缺少分镜引导视频")
    require(not any(p.get(x) for x in ("finish_op","finish_source","auto_face","take_edit","magi_refine_source")),"分镜续写只能由已选上一镜生成")
    if not e["pass"]:
        if p.get("seed",-1)==-1:p["seed"]=secrets.randbelow(2**31)
        require(type(p.get("seed")) is int and 0<=p["seed"]<2**31,"种子无效")
    validate_range(e)
    return e

# Account for copied Python objects and the browser review before expanding
# untrusted numeric durations. The HTTP limit applies to the input, not to
# repeated copies of one prompt in the approved in-memory execution plan.
def plan_budget():
    return os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")//16

def directed_prompt(p,values,first,last):
    """Assign each generated beat once across both native and queue splits."""
    opts=p.get("longform")
    count=1
    if opts:
        import longform
        frames=longform.aligned_frames(round(p["seconds"]*24),opts,p["mode"])
        count=sum(1 for _ in longform.windows(frames,opts["window"],opts["overlap"]))
    if count==1 and first and last:return
    parts=[values[1]]*count
    if first:parts[0]=values[0]
    if last:parts[-1]=values[2]
    p["prompt"]=" || ".join(parts)


def split_entry(e,cloud_node,budget=None):
    """Divide on frame boundaries. One original row retains all its executions."""
    p=e["params"];mode=p["mode"]
    if e["pass"] or p.get("duration_mode")=="auto":
        return [e]
    seconds=p.get("seconds")
    if seconds is None:return [e]  # use the model's resolver for legacy requests
    require(type(seconds) in (int,float) and seconds>0 and math.isfinite(float(str(seconds))), "请检查分镜秒数或批次数据大小")
    director_windows=e.pop("directorWindows",None)
    if mode=="diffusers_video":
        require(e["model"] in vm.MODELS,"未知独立视频模型")
        fps=vm.MODELS[e["model"]]["fps"]
        limit=3 if e["model"]==vm.LTX25 and p.get("resolution")=="1080" else 5
    elif mode=="magi2":
        fps=p.get("fps")
        require(fps in (12.5,24,25,30),"MAGI-2 帧率无效")
        limit=15
    elif mode=="viggle":
        fps=24
        limit=120 if p.get("swap_engine")=="metal" else 41
    else:
        fps=24
        if seconds<=15:p.pop("longform",None)
        limit=600 if p.get("longform") else 15
        if director_windows and p.get("longform"):
            import longform
            opts=p["longform"]
            require(type(opts) is dict and opts.get("window") in longform.WINDOWS and
                    opts.get("overlap") in longform.OVERLAPS and opts["window"]>opts["overlap"],"无效的导演镜头采样窗口")
            # Leave room for aligned frames within the encoder's per-request
            # prompt budget. No cap on the total shot or story duration.
            slots=100000//(max(map(len,director_windows))+4)-1
            limit=min(limit,max(15,(slots*(opts["window"]-opts["overlap"])+opts["overlap"])//24))
    if e["carry"] in TAILS:limit=min(limit,(362-e["carry"])/24)
    if mode in AUTO_MODES or mode=="viggle":
        minimum=90 if mode=="viggle" and p.get("swap_engine")!="metal" else 12 if e["carry"] in TAILS else 5
        if seconds<minimum/fps:
            keep=max(1,round(seconds*fps))
            if keep<minimum:e["trim"]=keep/fps
            p.update(seconds=minimum/fps,length=minimum+(5-minimum)%17)
            if mode=="viggle":
                # Reuse the selected final frame. Never extend the approved source range.
                p["pad_short_source"]=True
            return [e]
    n=math.ceil(seconds/limit)
    require(n<=1 or "exact" not in e,"独立关键帧的镜头不可隐式切分，请调整模型或重新导入精确分镜")
    if n<=1:
        if director_windows:directed_prompt(p,director_windows,True,True)
        return [e]
    require(n*(16384+len(json.dumps(e,ensure_ascii=False).encode())*4)<=(plan_budget() if budget is None else budget),
            "分镜核对需要的内存超过本机可用容量，请分批提交")
    total=math.floor(seconds*fps+.5)
    require(all(type(g.get("frame")) is int and 0<=g["frame"]<total for g in p.get("guides",[])),"指定帧超出分镜时长")
    pieces=[]
    # For a long LTX guide sequence, each boundary belongs to the end of
    # one interval. The next interval uses the actual rendered last frame.
    # A portable exact timeline was checked above and is never rewritten.
    sequence=None
    if e["model"]==vm.LTX25 and p.get("ltx25_mode")=="ref2v":
        vm.ltx25_inputs(p,jobs.media)
        sequence=p["refs"]["images"]
        indices=p.get("ltx25_keyframe_indices") or [round(i*(total-1)/(len(sequence)-1)) for i in range(len(sequence))]
        cuts=[0]+[index+1 for index in indices[1:]]
        boundaries=[]
        for k,(start,end) in enumerate(zip(cuts,cuts[1:])):
            count=math.ceil((end-start)/(fps*limit))
            for j in range(count):
                a=start+round((end-start)*j/count)
                b=start+round((end-start)*(j+1)/count)
                boundaries.append((a,b,k,j==count-1))
        n=len(boundaries)
    for i in range(n):
        a,b=round(i*total/n),round((i+1)*total/n)
        if sequence:a,b,k,has_end=boundaries[i]
        part=copy.deepcopy(e);q=part["params"]
        q.update(seconds=min(limit,(b-a)/fps),seed=(p["seed"]+1000003*i)%2**31,duration_mode="manual")
        if mode in AUTO_MODES:
            q["length"]=b-a+(5-(b-a))%17
            if b-a<=360:q.pop("longform",None)
            if p.get("guides"):
                guides=[dict(g,frame=g["frame"]-a) for g in p["guides"] if a<=g["frame"]<b]
                if guides:q["guides"]=guides
                else:q.pop("guides",None)
        if mode=="viggle":
            origin=p.get("swap_start",0)
            q.update(swap_start=origin+a/fps,swap_end=origin+b/fps)
            if p.get("segment_mask") or (p.get("swap_mask")=="file" and Path(p["mask_file"]).suffix.lower() in (".mp4",".mov",".mkv",".m4v",".webm",".avi")):
                start=(p.get("segment_mask") or {}).get("start",0)
                q["segment_mask"]=dict(start=start+a/fps,end=start+b/fps)
            if p.get("swap_audio")=="part":
                lo,hi=max(a/fps,p.get("audio_in",0)),min(b/fps,p.get("audio_out",seconds))
                if lo<hi:q.update(audio_in=lo-a/fps,audio_out=hi-a/fps)
                else:q["swap_audio"]="generate"
        if sequence:
            q.pop("refs",None);q.pop("ltx25_keyframe_indices",None)
            q["ltx25_mode"]="flf2v" if has_end else "i2v"
            q["image_path"]=sequence[k]
            if has_end:q["last_image_path"]=sequence[k+1]
        # For a two-keyframe shot only the final segment targets the end image.
        elif i<n-1 and q.get("ltx25_mode")=="flf2v":
            q.pop("last_image_path",None)
            q["ltx25_mode"]="i2v"
        elif i<n-1 and (mode=="flf2v" or q.get("vace_mode")=="flf2v"):
            q.pop("last_image_path",None)
            q["vace_mode" if mode=="diffusers_video" else "mode"]="i2v"
        if director_windows:directed_prompt(q,director_windows,i==0,i==n-1)
        refs=q.get("refs") or {}
        if refs.get("videos") and mode in ("ref2v","diffusers_video"):
            part["slice"]=True
            start=(e.get("range") or {}).get("start") if e.get("slice") else 0
            part["range"]=dict(start=start+a/fps,end=start+b/fps)
            if not part.get("source"):part["source"]=refs["videos"][0]["video"]
            validate_range(part)
        if i:
            use=supports_frame(part["model"],q)
            if q.get("vace_mode")=="ref2v" and (refs.get("videos") or len(refs.get("images",[]))>=3):use=False
            if len(refs.get("images",[]))>=9 or any(g["frame"]==0 for g in q.get("guides",[])):use=False
            part["carry"]="auto" if use else "off"
            if director_windows and use and q["mode"]=="t2v":
                q["prompt"]=("For the target video, at 0.00 seconds into the target video, "
                             "<Picture 1> (from [Shot 1]) is fully referenced.\n\n"+q["prompt"])
            if director_windows and q["mode"]=="flf2v":
                q["prompt"]=re.sub(r"aligns with the [\d.]+-second mark",
                                    f"aligns with the {q['seconds']:.2f}-second mark",q["prompt"],count=1)
        pieces.append(part)
    return pieces


def plans(record):
    for first in record["plans"]:
        yield first
        yield from first.get("more",[])


def submissions(record):
    for i,(first,row) in enumerate(zip(record["plans"],record["shots"])):
        for n,entry in enumerate((first,*first.get("more",[]))):
            yield i,n,entry,row


def preflight(server,body):
    require(set(body)=={"op","request","shots","merge","relay","cloud"} and isinstance(body["request"],str) and ID.fullmatch(body["request"]) and
            isinstance(body["shots"],list) and body["shots"] and type(body["merge"]) is bool and type(body["relay"]) is bool,
            "分镜批量请求无效")
    raw=body["cloud"]
    if all(isinstance(e,dict) and e.get("pass") is True for e in body["shots"]):raw={"provider":"local"}
    require(isinstance(raw,dict) and (raw=={"provider":"local"} or raw.get("provider") in FIXED and not raw.get("tela")),
            "批量云端只支持已验证的固定 Hyperstack / DeepInfra SSH 标准 CUDA 节点；动态 GPU 需单镜确认")
    cfg=ssh_node.options(raw) if raw["provider"]!="local" else None
    selected=sr.resource(cfg)
    with LOCK,sr.admission(server):
        records=scoped_records(server,refresh=True)
        archived=read_path(archive_path(server,body["request"]))
        if archived:records.append(archived)
        for existing in records:
            if existing["id"]==body["request"]:
                require(existing["resource"]==selected,"分镜请求的节点已改变")
                return {"batch":public(server,existing)}
        for token,(deadline,record,review) in list(PENDING.items()):
            if deadline<time.monotonic():PENDING.pop(token,None)
            elif record["id"]==body["request"]:
                require(record["resource"]==selected,"分镜请求的节点已改变")
                return review
        assert_available(server,selected,records)
        fd=legacy_guard(server,selected)
        if fd is not None:os.close(fd)
        fd=acquire(server,selected)
        require(fd is not None,"同一物理节点已有分镜批量在运行")
        os.close(fd)
    rows=[];entries=[];checks={};models_seen={};estimated=0.;total_seconds=0.;count=0;max_download=0
    config_stamp=work_hold.stamp(model_paths.CONFIG)
    config_stamp=list(config_stamp) if config_stamp else None
    expanded=[];budget=plan_budget()
    for idx,raw_entry in enumerate(body["shots"]):
        original=normalize_entry(raw_entry,idx)
        require(not expanded or original["index"]>expanded[-1]["index"],"分镜编号重复或顺序无效，请重新选择镜头")
        pieces=split_entry(original,cfg is not None,budget)
        for n,e in enumerate(pieces,1):
            if n>1:e.pop("frameSource",None)
            e.update(piece=n,pieces=len(pieces))
            expanded.append(e)
        budget-=sum(16384+len(json.dumps(x,ensure_ascii=False).encode())*4 for x in pieces)
        require(budget>=0,"分镜核对所需内存不足，请分批提交")
    for i,e in enumerate(expanded):
        p=e["params"]
        require(not body["relay"] or e["pass"] or supports_frame(e["model"],p) or e["carry"] in ("auto","off"),"此模型不支持首帧衔接，请选择无衔接")
        dep=("auto_frame" if e["carry"]=="auto" else "tail" if e["carry"] in TAILS else
             "frame" if body["relay"] and i and not e["pass"] and e["carry"]!="off" else "")
        e["continuation"]=dep
        e["predecessor_index"]=entries[-1]["index"] if dep else None
        if "frameSource" in e:
            e["predecessor_index"]=body["shots"][e["frameSource"]]["index"]
        result_mode="i2v" if dep=="auto_frame" and p["mode"]=="t2v" else p["mode"]
        if dep in ("frame","auto_frame"):
            require(supports_frame(e["model"],p),"该模型不接受上一镜尾帧")
            if p.get("vace_mode")=="ref2v" or p.get("magi_mode")=="ref2v":
                require(len(p["refs"]["images"])<(3 if p.get("vace_mode") else 9),"须为上一镜保留一个参考图位置")
        if e["slice"] and p.get("vace_mode")=="ref2v" and not e["pass"]:
            for v in p["refs"]["videos"]:validate_range(dict(e,source=v["video"]))
        e["assets"]=asset_stamps(e)
        if e.get("pass"):
            seconds=e["range"]["end"]-e["range"]["start"]
            item=dict(model="Source excerpt / 原片直出",seconds=seconds,download=0,uploads=[],prompt="",seed=None)
            e["expected"]={"pass":True}
        else:
            p0,_=static_params(e)
            duration.apply(p0,jobs.media)
            # Resolve auto timing once. Later generated continuity frames must
            # not increase the originally reviewed duration.
            if p0.get("duration_mode")=="auto":
                p["seconds"]=p0["seconds"];p["length"]=p0["length"];p["duration_mode"]="manual";p.pop("duration_plan",None)
                p0["duration_mode"]="manual";p0.pop("duration_plan",None)
            b={"model":e["model"],"params":p0}
            if cfg:b["cloud"]=dict(cfg)
            spec=cloud.resolve(b,jobs.media) if cfg else jobs.resolve(b)
            seconds=float(spec["seconds"]) if spec.get("seconds") is not None else p0.get("seconds")
            require(isinstance(seconds,(int,float)) and 0<seconds and math.isfinite(seconds),"请先指定每镜时长")
            require(dep!="tail" or total_seconds>0 and float(entries[-1]["seconds"])*24>e["carry"],"上一镜太短，无法固定尾段衔接")
            if dep in ("auto_frame","frame") and p["mode"]=="ref2v":
                require(len(p.get("refs",{}).get("images",[]))<9,"下一镜需要留出上一镜尾帧位置")
            expect=dict(backend=spec["backend"],weights=weight_signature(spec),mode=p["mode"],result_mode=result_mode,seconds=seconds,windows=spec.get("windows",1))
            if "exact" in e:
                final,raw=exact_sample(e,spec)
                expect["exact"]=final
                if raw:expect["render_exact"]=raw
            e["expected"]=expect
            if cfg:
                require(spec.get("workbench") and spec["cloud"]==cfg,"批量不能改变已核对的节点或执行方式")
                if spec.get("family")==vm.LTX25:ssh_node.licensed_preflight(cfg,spec)
                if expect["weights"] not in checks and ssh_node.storage_kind(spec):
                    checks[expect["weights"]]=ssh_node.storage_preflight(cfg,spec) if spec.get("magi") or ssh_node.storage_kind(spec)=="workspace" else ssh_node.storage_preflight(cfg)
                from colab_workbench import review
                item=vm.review(spec) if spec.get("video_diffusers") else review(spec)
                if spec.get("magi"):
                    from magi_fetch import manifest
                    for component in manifest(spec["model"]):
                        models_seen[component["sha256"] or component["git"]]=component["size"]
                        max_download+=component["size"]
                else:
                    for w in spec["weights"].values():
                        if w.get("gated"):continue # licensed, preloaded only; never authorize download
                        models_seen[fingerprint(w)]=int(w["size"]);max_download+=int(w["size"])
                estimated+=cfg["minutes"]*cfg["rate"]/60
                count+=1
            else:item=dict(model=e["model"],seconds=seconds,download=0,uploads=[],prompt=p["prompt"],seed=p["seed"],
                           width=spec.get("width",p0.get("width")),height=spec.get("height",p0.get("height")))
        e["seconds"]=seconds
        output_seconds=e.get("trim",seconds)
        sample_seconds=seconds if e.get("trim") else None
        if "sample_frames" in e.get("exact",{}):
            output_seconds=e["exact"]["frames"]/e["exact"]["fps"]
            if output_seconds!=seconds:sample_seconds=seconds
        if p["mode"]=="magi2" and not e["pass"]:
            output_seconds=spec["frames"]/spec["fps"]
            if output_seconds!=math.ceil(seconds):sample_seconds=math.ceil(seconds)
        total_seconds+=output_seconds
        rows.append(dict(index=e["index"],title=e["title"],piece=e["piece"],pieces=e["pieces"],
                         needs_license=e.get("needs_license",False),negative=p.get("negative_prompt",""),
                         silent=(p["mode"]=="diffusers_video" or bool(p.get("portable_timeline")) or "sample_frames" in e.get("exact",{})) and not e["pass"],requested_audio=bool(e.get("sound")),model=item.get("model",e["model"]),seconds=output_seconds,
                         render_seconds=sample_seconds,
                         prompt=p.get("prompt","") if not e["pass"] else "",seed=p.get("seed"),
                         canvas=[item.get("width",p.get("width")),item.get("height",p.get("height"))],steps=item.get("steps",p.get("steps")),
                         sampler=item.get("sampler",p.get("sampler_name")),windows=item.get("windows",1),
                         download=item.get("download",0),uploads=item.get("uploads",[]),quality=p.get("quality"),
                         source_range=e["range"] if e.get("slice") else None,assets=list(e["assets"]),
                         continuation=dep,predecessor_index=e["predecessor_index"],result_mode=result_mode,
                         acting=e.get("acting",False),guides=[g["frame"] for g in p.get("guides",[])],reframe=e.get("reframe"),carry=e["carry"],pass_through=e["pass"],exact=e.get("exact"),notes=item.get("notes",[])))
        entries.append(e)
    exacts=[e["expected"].get("exact") for e in entries]
    if body["merge"] and all(exacts):
        require(len({x["fps"] for x in exacts})==1,"精确分镜帧率不一致，请分批生成")
        if all("width" in x for x in exacts):
            require(len({(x["width"],x["height"]) for x in exacts})==1,"精确分镜导出画幅不一致，请重新核对")
    require(config_stamp==(list(work_hold.stamp(model_paths.CONFIG)) if work_hold.stamp(model_paths.CONFIG) else None),"模型路径已变化，请重新核对")
    grouped=[]
    for e in entries:
        if e["piece"]==1:grouped.append(e)
        else:grouped[-1].setdefault("more",[]).append(e)
    record=dict(schema=1,id=body["request"],status="queued",cloud=cfg,resource=selected,merge=body["merge"],relay=body["relay"],
                created=time.time(),config_stamp=config_stamp,plans=grouped,
                shots=[dict(title=e["title"],index=e["index"],status="queued",progress=0,segments=e["pieces"]) for e in grouped])
    require(len(json.dumps(journal(record),ensure_ascii=False,separators=(",",":")).encode())<=LIMIT,
            "分镜记录过大，请分批提交")
    ticket=secrets.token_urlsafe(24)
    target=ssh_node.lookup(cfg)["target"] if cfg else None
    review=dict(ticket=ticket,request=record["id"],shots=rows,count=len(grouped),executions=len(rows),cloud=cfg,paid_count=count,
                timeout_minutes=cfg["minutes"]*count if cfg else 0,estimate=round(estimated,2) if cfg and cfg["rate"]>0 else None,
                download_gb=round(sum(models_seen.values())/1e9,2),max_download_gb=round(max_download/1e9,2),target=(target["address"]+":"+str(target["port"])) if target else "",
                continuation=any(bool(e["continuation"]) for e in entries),merge=body["merge"])
    with LOCK:
        require(len(PENDING)<4,"请先完成或取消当前分镜核对")
        PENDING[ticket]=(time.monotonic()+300,record,review)
    return review

def last_usable_frame(server,previous):
    """Decode the final usable frame; do not choose a guessed timestamp or index.
    The saved frame is the actual decoder result. Frame counts are informational.
    For a short clip with unknown container frame count, count decoded frames;
    if it cannot be established, report no index rather than invent one.
    """
    require(previous,"上一镜未成功，不能自动承接")
    with work_hold.editing(server.HISTORY,{"name":previous}):
        video=jobs.video_file(previous)
        info,seconds,_=g.probe(video)
        require(info and seconds>0,"上一镜没有可用视频画面")
        try:
            fps=Fraction(info.get("avg_frame_rate") or "0/1")
            require(fps>0,"上一镜帧率无效")
        except (ValueError,ZeroDivisionError,TypeError):raise ValueError("无法读取上一镜的实际帧率") from None
        try:count=int(info.get("nb_frames",0));count=count if count>0 else None
        except (ValueError,TypeError):count=None
        basis="container" if count else None
        if seconds<=30:
            try:
                probe=subprocess.run(["ffprobe","-v","error","-threads","2","-select_streams","v:0","-count_frames",
                    "-show_entries","stream=nb_read_frames","-of","json",str(video)],
                    env=g.CLEAN,capture_output=True,text=True,timeout=20)
                if probe.returncode==0:
                    actual=int(json.loads(probe.stdout)["streams"][0]["nb_read_frames"])
                    if actual>0:count=actual;basis="decoded"
            except (OSError,ValueError,KeyError,IndexError,subprocess.TimeoutExpired):pass
        frame=server.assets.last_frame(video,previous[:-4]+" · 尾帧.png")["path"]
        require(isinstance(frame,str) and frame.endswith(".png") and Path(jobs.media(frame)).is_file(),"上一镜末帧提取失败")
    return frame,dict(source=previous,frame_index=count-1 if count else None,frames=count,fps=str(fps),
                      method="last_decoded_frame",count_basis=basis)

def transform(server,entry,previous,relay,row=None):
    p,mask=static_params(entry)
    def op(payload):
        with work_hold.editing(server.HISTORY,payload):return storyboard.handle(payload,server.assets)
    if entry["pass"]:
        return None,op(dict(op="excerpt",path=entry["source"],**entry["range"]))["name"]
    if entry["slice"]:
        videos=p["refs"]["videos"]
        source=entry["source"]
        if p["mode"]=="magi2":
            videos[0]=op(dict(op="slice",path=source,**entry["range"]))["path"]
        else:
            for v in (videos if p.get("vace_mode")=="ref2v" else videos[:1]):
                v["video"]=op(dict(op="slice",path=v["video"],**entry["range"]))["path"]
                if v.get("audio"):v["audio"]=op(dict(op="slice",path=v["audio"],**entry["range"]))["path"]
            if p.get("soundtrack")==source:p["soundtrack"]=videos[0]["video"]
    if mask:p["mask_file"]=op(dict(op="slice",path=p["mask_file"],**mask))["path"]
    dep=entry.get("continuation","")
    if dep=="tail":
        require(previous,"上一镜未成功，不能固定尾段衔接")
        p.update(finish_op="extend",finish_source=previous,overlap=entry["carry"],extend_only=True)
    elif dep in ("frame","auto_frame"):
        require(previous,"上一镜未成功，不能自动承接")
        frame,detail=last_usable_frame(server,previous)
        if row is not None:row["continuation_info"]=detail
        if p["mode"]=="magi2":
            if p["magi_mode"]=="ref2v":p["refs"]["images"].append(frame)
            else:
                p["magi_mode"]="i2v"
                p["refs"]=dict(images=[frame],videos=[],audios=[])
        elif p["mode"]=="diffusers_video":
            if p.get("vace_mode")=="ref2v":p["refs"]["images"].append(frame)
            else:
                p["image_path"]=frame
                if entry["model"]==vm.VACE and p.get("vace_mode")!="flf2v":p["vace_mode"]="i2v"
                if entry["model"]==vm.LTX25 and p.get("ltx25_mode")!="flf2v":p["ltx25_mode"]="i2v"
        elif p["mode"]=="ref2v":
            require(len(p["refs"]["images"])<9,"自动末帧需要一个参考图位置")
            p["refs"]["images"].append(frame)
            n=len(p["refs"]["images"])
            if p["prompt"].startswith("subject_definitions:"):
                p["prompt"]=p["prompt"].replace("subject_definitions:",
                    f"subject_definitions: <Picture {n}> defines the opening composition.",1)
            else:p["prompt"]="承接 <Picture "+str(n)+"> 画面，以它作为起始构图。"+p["prompt"]
        else:
            if dep=="auto_frame" and p["mode"]=="t2v":p["mode"]="i2v"
            p["image_path"]=frame
    return dict(model=entry["model"],params=p),None

def check_scope(server,rec,entry,body):
    current=work_hold.stamp(model_paths.CONFIG)
    require((list(current) if current else None)==rec["config_stamp"],"模型路径已改变，停止剩余分镜")
    cfg=rec["cloud"]
    require(sr.resource(cfg)==rec["resource"],"已核对的物理节点身份改变，停止剩余分镜")
    if cfg:body["cloud"]=dict(cfg)
    spec=cloud.resolve(copy.deepcopy(body),jobs.media) if cfg else jobs.resolve(copy.deepcopy(body))
    exp=entry["expected"]
    require(body["params"]["mode"]==exp.get("result_mode",exp["mode"]),"分镜生成模式超出确认范围")
    require(spec["backend"]==exp["backend"] and weight_signature(spec)==exp["weights"] and spec.get("windows",1)<=exp["windows"],"分镜模型、权重或后端已改变，停止剩余任务")
    if cfg:
        require(spec["cloud"]==cfg and spec.get("workbench"),"云端节点或费用范围改变，停止剩余任务")
    seconds=float(spec["seconds"]) if spec.get("seconds") is not None else entry["seconds"]
    # An approved tail continuation may condition on a bounded overlap,
    # never increase the requested output length beyond frame rounding.
    require(seconds<=entry["seconds"]+.1+(entry["carry"]/24 if entry["carry"] in TAILS else 0),"分镜时长超出已确认范围")
    if "exact" in exp:
        final,raw=exact_sample(entry,spec)
        require(final==exp["exact"] and raw==exp.get("render_exact"),"精确分镜采样范围或导出画幅已改变")
    return spec

def stopped(server,rec):
    p=stopfile(server,rec["id"])
    try:return json.loads(p.read_text()).get("mode") if p.is_file() and not p.is_symlink() else None
    except (OSError,ValueError):return "after"

def reviewed_weights(body):
    stamp=body["_photos"]
    if "magi_manifest" in stamp:
        return fingerprint([body["model"],stamp["magi_manifest"]])
    return fingerprint(stamp["weights"])


def join_outputs(server,names,holds,continuous=()):
    if len(names)==1:return names[0]
    name=(storyboard.merge_batch(names,continuous) if continuous else storyboard.merge_batch(names))["name"]
    holds.enter_context(work_hold.hold(server.HISTORY/name[:-4]))
    return name


def verify_exact(name,x):
    info,_,audio=g.probe(jobs.video_file(name))
    try:
        match=int(info["nb_frames"])==x["frames"] and Fraction(info["avg_frame_rate"])==x["fps"]
    except (KeyError,ValueError,ZeroDivisionError):match=False
    require(match,"生成作品帧率或帧数不符，保留作品供查看，停止后续分镜")
    if "width" in x:
        require((info["width"],info["height"])==(x["width"],x["height"]),"生成作品画幅不符，停止后续分镜")
    require(not x.get("silent") or not audio,"无声模型返回了音轨，停止后续分镜")
    return info

def run(server,rec,fd,legacy_fd=None):
    outputs=[];failure=None;holds=ExitStack()
    try:
        rec["status"]="running";save(server,rec)
        parts=[]
        for i,n,entry,row in submissions(rec):
            if stopped(server,rec):break
            if not n:parts=[]
            row.update(segment=n+1,status="preparing")
            row.pop("job",None)
            save(server,rec)
            while len(server.active())>=8 and not stopped(server,rec):time.sleep(.5)
            if stopped(server,rec):break
            with asset_trash.access(server.RT):
                if legacy_fd is None:legacy_fd=legacy_guard(server,rec["resource"])
                check_assets(entry)
                if n:require(len(parts)==n,"上一段尚未完成")
                prior=entry.get("frameSource",i-1)
                if entry.get("continuation") and not n:
                    require(0<=prior<i and rec["shots"][prior]["status"]=="done" and
                            rec["shots"][prior].get("output")==outputs[prior] and
                            rec["shots"][prior]["index"]==entry["predecessor_index"],"实际上一镜未成功，停止衔接")
                body,name=transform(server,entry,parts[-1] if parts else outputs[prior] if outputs else None,rec["relay"],row)
                if stopped(server,rec) and body:break
                if body:
                    check_scope(server,rec,entry,body)
                    if rec["cloud"]:
                        # Recheck storage, exact endpoint and plan. No UI
                        # approval: this is the one frozen batch's internal
                        # scope, never accepted from an arbitrary job request.
                        review=cloud.prepare(body,jobs.media)
                        ticket=review["ticket"]
                        try:
                            with cloud.LOCK:prepared=cloud.PENDING.get(ticket)
                            require(prepared and review["cloud"]==rec["cloud"] and
                                    sr.resource(rec["cloud"])==rec["resource"] and reviewed_weights(prepared[1])==entry["expected"]["weights"] and
                                    review.get("windows",1)<=entry["expected"]["windows"] and not stopped(server,rec),
                                    "已取消或计算 / 权重范围改变")
                            check_assets(entry)
                            result=server.submit(None,ticket=ticket)
                        finally:
                            with cloud.LOCK:cloud.PENDING.pop(ticket,None)
                    else:result=server.submit(body)
                    row.update(job=result["job_id"],status="running")
                    save(server,rec)
            if body:
                while True:
                    if legacy_fd is None:legacy_fd=sr.legacy_shared(server)
                    state=server.job_status(row["job"])
                    if state["status"] not in ("queued","running","cancelling"):break
                    if stopped(server,rec)=="now" and state["status"]!="cancelling":server.cancel(row["job"])
                    time.sleep(.5)
                if stopped(server,rec)=="now" and state["status"]=="cancelled":
                    row.update(status="stopped",message="当前镜头已取消，未提交后续分镜")
                    break
                require(state["status"]=="done",state.get("error") or "分镜生成未成功")
                name=row["job"]+".mp4"
                jobs.video_file(name)
            require(name is not None,"分镜没有生成作品")
            holds.enter_context(work_hold.hold(server.HISTORY/name[:-4]))
            if entry.get("trim"):
                name=storyboard.handle(dict(op="excerpt",name=name,start=0,end=entry["trim"]),server.assets)["name"]
                holds.enter_context(work_hold.hold(server.HISTORY/name[:-4]))
            raw=entry["expected"].get("render_exact")
            if raw:
                final=entry["expected"]["exact"]
                verify_exact(name,raw)
                if raw!=final:
                    name=storyboard.retarget_clip(name,raw,final,entry["exact"]["trim_head"])
                    holds.enter_context(work_hold.hold(server.HISTORY/name[:-4]))
            if "exact" in entry["expected"]:verify_exact(name,entry["expected"]["exact"])
            parts.append(name)
            # All files are already in the gallery. Keep only current status
            # in the journal rather than serializing every preceding ID.
            if n+1<entry["pieces"]:
                row.update(status="preparing",progress=100*(n+1)/entry["pieces"],output=name)
                save(server,rec)
                if stopped(server,rec):
                    row.update(status="stopped",message="已停止，保留已完成的分段",output=name)
                    break
                continue
            name=join_outputs(server,parts,holds)
            if entry.get("reframe"):
                row.update(status="preparing",output=name,message="整镜数字构图 · 保留原速与音轨")
                save(server,rec)
                if stopped(server,rec)=="now":
                    row.update(status="stopped",message="已停止，保留原镜头")
                    break
                name=storyboard.reframe_clip(name,entry["reframe"])
                holds.enter_context(work_hold.hold(server.HISTORY/name[:-4]))
                row["message"]="数字构图完成"
            if entry.get("acting") and not stopped(server,rec):
                row.update(status="preparing",output=name,message="表演抽检")
                save(server,rec)
                row["acting"]=storyboard.acting_review(name)
                row["message"]=""
            outputs.append(name);row.update(status="done",output=name,progress=100);save(server,rec)
        if not stopped(server,rec) and len(outputs)==len(rec["shots"]):
            continuous={i for i,e in enumerate(rec["plans"]) if e.get("carry") in TAILS}
            output=join_outputs(server,outputs,holds,continuous) if rec["merge"] else outputs[-1]
            exacts=[e["expected"].get("exact") for e in rec["plans"]]
            if rec["merge"] and all(exacts):
                fps=exacts[0]["fps"]
                require(all(x["fps"]==fps for x in exacts),"精确分镜帧率不一致")
                expected=dict(frames=sum(x["frames"] for x in exacts),fps=fps)
                if all("width" in x for x in exacts):
                    first=exacts[0];require(all((x["width"],x["height"])==(first["width"],first["height"]) for x in exacts),"精确分镜导出画幅不一致")
                    expected.update(width=first["width"],height=first["height"],silent=all(x.get("silent") for x in exacts))
                verify_exact(output,expected)
            rec["output"]=output
            rec["status"]="done"
        else:rec["status"]="stopped";rec["message"]="已停止，未提交剩余分镜"
    except Exception as exc:
        failure=exc
        rec["status"]="error";rec["message"]=str(exc)[:500]
        if "row" in locals() and row["status"]!="done":row.update(status="error",message=rec["message"])
    finally:
        if outputs and not rec.get("output"):rec["output"]=outputs[-1]
        for row in rec["shots"]:
            if row["status"] in ("queued","preparing","running"):row["status"]="blocked" if failure else "stopped"
        try:save(server,rec)
        finally:
            try:holds.close()
            finally:
                try:stopfile(server,rec["id"]).unlink(missing_ok=True)
                finally:
                    os.close(fd)
                    if legacy_fd is not None:os.close(legacy_fd)

def command(server,body):
    require(isinstance(body,dict),"无效分镜请求")
    op=body.get("op")
    if op=="status":
        require(set(body)<={"op","cloud","id"} and ("id" not in body or "cloud" in body),"无效请求")
        return status(server,body["cloud"],body.get("id")) if "cloud" in body else status(server)
    if op=="prepare":
        with asset_trash.access(server.RT):return preflight(server,body)
    if op=="discard":
        require(set(body)=={"op","ticket"} and isinstance(body["ticket"],str),"无效核对")
        with LOCK:PENDING.pop(body["ticket"],None)
        return {"ok":True}
    if op=="receipt":
        # Reconcile a lost confirmation response, without ever submitting.
        # The original ticket is either admitted (persisted before the first
        # leaf), or atomically abandoned so a delayed confirm cannot start it.
        require(set(body)=={"op","id","ticket"} and type(body["id"]) is str and ID.fullmatch(body["id"])
                and type(body["ticket"]) is str,"无效分镜回执")
        with LOCK,sr.admission(server):
            rid=body["id"];ticket=body["ticket"];digest=hashlib.sha256(ticket.encode()).hexdigest()
            r=next((x for x in scoped_records(server,refresh=True) if x["id"]==rid),None) or read_path(archive_path(server,rid))
            if r is not None:
                require(r.get("receipt")==digest,"分镜回执不匹配")
                return {"batch":public(server,r)}
            item=PENDING.get(ticket)
            if item:
                require(item[1]["id"]==rid,"分镜回执不匹配")
                PENDING.pop(ticket,None)
            return {"not_submitted":True}
    if op=="confirm":
        require(set(body)<= {"op","ticket","licenses","scope"} and isinstance(body.get("ticket"),str),"无效核对")
        digest=hashlib.sha256(body["ticket"].encode()).hexdigest()
        with asset_trash.access(server.RT),LOCK,sr.admission(server):
            records=scoped_records(server,refresh=True)
            for prior in records:
                if prior.get("receipt")==digest:return {"batch":public(server,prior)}
            item=PENDING.pop(body["ticket"],None)
            require(item and item[0]>time.monotonic(),"分镜核对已过期")
            _,record,_=item
            required=[e["index"] for e in record["plans"] if e.get("needs_license")]
            confirmed=body.get("licenses",[])
            require(isinstance(confirmed,list) and all(type(i) is int for i in confirmed) and confirmed==required,
                    "请逐镜确认模型许可与用途")
            selected=record["resource"]
            if "scope" in body:
                expected={k:record["cloud"][k] for k in ("provider","node_id","gpu","index")} if record["cloud"] else {"provider":"local"}
                require(body["scope"]==expected,"核对后所选运行节点已改变，请重新核对")
            require(sr.resource(record["cloud"])==selected,"已核对的物理节点身份改变，请重新核对")
            for prior in records:
                if prior["id"]==record["id"]:return {"batch":public(server,prior)}
            assert_available(server,selected,records)
            legacy_fd=legacy_guard(server,selected)
            fd=None
            try:
                fd=acquire(server,selected);require(fd is not None,"同一物理节点已有分镜批量正在运行")
                for entry in plans(record):check_assets(entry)
                record["receipt"]=digest
                owner=getattr(server,"QUEUE_OWNER_ID",None)
                if owner:record["owner_session"]=owner
                archive_terminal(server,read(server,selected))
                save(server,record)
                threading.Thread(target=run,args=(server,record,fd,legacy_fd),daemon=True,name="storyboard-batch").start()
            except BaseException:
                if fd is not None:os.close(fd)
                if legacy_fd is not None:os.close(legacy_fd)
                raise
            return {"batch":public(server,record)}
    if op=="stop":
        require(set(body)=={"op","id","mode"} and body["mode"] in ("after","now"),"无效停止请求")
        with LOCK:
            r=next((x for x in scoped_records(server) if x["id"]==body["id"]),None)
            if r is None:r=read(server) # Legacy status is visible, never controllable by a foreign window.
            require(r and r["id"]==body["id"] and r["status"] in LIVE
                    and r.get("owner_session")==getattr(server,"QUEUE_OWNER_ID",None)
                    and bool(r.get("owner_session")),"仅原工作台可停止其分镜批次，或该批次已结束")
            if stopped(server,r)!="now":atomic(stopfile(server,r["id"]),{"mode":body["mode"]})
        return {"ok":True}
    raise ValueError("未知分镜批量操作")
