"""Project-owned storyboard queue. One reviewed SSH scope, sequential admission, no replay on crash."""
import copy
import fcntl
import hashlib
import json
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

def path(server):return server.RT/"storyboard-batch.json"
def lockfile(server):return server.RT/".storyboard-batch.lock"
def stopfile(server,batch):return server.RT/(".storyboard-stop-"+batch)

def atomic(target,value):
    require(not target.is_symlink(),"分镜记录路径无效")
    payload=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    require(len(payload)<=LIMIT,"分镜记录过大")
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix=".storyboard-",delete=False) as f:
        name=Path(f.name);f.write(payload);f.flush();os.fsync(f.fileno())
    try:os.replace(name,target)
    finally:name.unlink(missing_ok=True)

def read(server):
    p=path(server)
    if not p.exists() and not p.is_symlink():return None
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=LIMIT,"分镜队列记录无效")
    obj=json.loads(p.read_text())
    require(isinstance(obj,dict) and obj.get("schema")==1 and ID.fullmatch(obj.get("id","")),"分镜队列记录无效")
    return obj

def acquire(server):
    fd=os.open(lockfile(server),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:os.close(fd);return None
    return fd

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
    if spec.get("workbench"):return fingerprint(spec["weights"])
    # Local model paths and adapters are stable. Fingerprint only resolved
    # weight files, not generated previous frames or source video.
    items={}
    for key in ("model","clip","vae","audio_vae","lora","viggle","donor","relay","decoder"):
        val=spec.get(key)
        if val and Path(str(val)).is_file():items[key]=[str(val),stamp(val)]
    for key in ("extra_loras","refmods"):
        items[key]=[[str(row[0]),stamp(row[0]),*row[1:]] for row in spec.get(key,[]) if Path(row[0]).is_file()]
    return fingerprint(items)

def save(server,rec):atomic(path(server),rec)
def status(server):
    with LOCK:
        r=read(server)
        if not r:return {"batch":None}
        if r["status"] in LIVE:
            fd=acquire(server)
            if fd is not None:
                # A crashed or closed service cannot prove the last submitted
                # render was not billed. Preserve results; never auto-replay.
                try:
                    # The prior owner may have completed after our first
                    # read and before releasing its file lock. Re-read the
                    # latest record under that lock; do not overwrite success.
                    r=read(server)
                    if not r:return {"batch":None}
                    if r["status"] in LIVE:
                        r["status"]="interrupted";r["message"]="工作台服务已结束；未自动重投剩余分镜，请核对作品后重新选择。"
                        for shot in r["shots"]:
                            if shot["status"] in ("queued","preparing","running"):shot.update(status="interrupted")
                        save(server,r)
                finally:os.close(fd)
        return {"batch":public(server,r)}

def public(server,r):
    rows=[]
    owner=r.get("owner_session")
    session=getattr(server,"QUEUE_OWNER_ID",None)
    owner_local=(owner==session) if owner and session else None
    for shot in r["shots"]:
        d={k:shot.get(k) for k in ("title","index","status","job","output","message","progress","continuation_info")}
        # The shared record belongs to the project, not necessarily this
        # server's in-memory job table. A foreign leaf is not a failed render.
        d["job_local"]=False
        if shot["status"]=="running" and shot.get("job"):
            try:
                state=server.job_status(shot["job"])
                d["job_local"]=state.get("owned") is True
                if d["job_local"]:
                    d.update(progress=state.get("progress",0),message=state.get("note",""))
            except (KeyError,ValueError,FileNotFoundError):pass
            if owner_local is None:owner_local=d["job_local"] # legacy running records
            if not d["job_local"]:d["progress"]=None
        rows.append(d)
    return dict(id=r["id"],status="stopping" if r["status"] in LIVE and stopped(server,r) else r["status"],shots=rows,message=r.get("message",""),output=r.get("output",""),
                owner_local=owner_local,count=len(rows),provider=(r.get("cloud") or {}).get("provider","local"),merge=r["merge"],relay=r["relay"])

def static_params(entry):
    p=copy.deepcopy(entry["params"])
    mask=p.pop("segment_mask",None)
    if entry.get("sound"):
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

def normalize_entry(raw,i):
    require(isinstance(raw,dict) and set(raw)<={"title","index","model","params","source","carry","slice","range","pass","sound"} and
            type(raw.get("index")) is int and 0<=raw["index"]<128 and isinstance(raw.get("title"),str) and len(raw["title"])<=180,
            "分镜编号或标题无效")
    e=copy.deepcopy(raw)
    p=e.get("params")
    require(isinstance(p,dict) and p.get("mode") in ("t2v","i2v","flf2v","ref2v","viggle") and isinstance(e.get("model"),str) and len(e["model"])<=256,
            "分镜只支持原有 H3 工作流")
    carry=e.get("carry",0)
    require(type(e.get("pass")) is bool and type(e.get("slice")) is bool and
            (carry is None or type(carry) is int and carry in (0,*TAILS) or type(carry) is str and carry in ("auto","off")),"分镜指令无效")
    if carry=="auto":
        require(i>0 and not e["pass"] and p["mode"] in AUTO_MODES,"自动末帧需要已选的上一镜和支持首帧的生成模式")
        require(not any(x.get("frame")==0 for x in p.get("guides",[])),"自动末帧不能覆盖指定的第 0 帧")
    elif carry in TAILS:
        require(i>0 and not e["pass"] and p["mode"] in ("t2v","ref2v"),"固定尾段需要已选上一镜")
    e["carry"]=carry or 0
    require(not any(k.startswith("license_") for k in p),"受区域或用途限制的独立模型须单镜核对许可")
    require(not any(p.get(x) for x in ("finish_op","finish_source","auto_face","take_edit","magi_refine_source","license_region_confirmed")),"分镜续写只能由已选上一镜生成")
    if not e["pass"]:
        if p.get("seed",-1)==-1:p["seed"]=secrets.randbelow(2**31)
        require(type(p.get("seed")) is int and 0<=p["seed"]<2**31,"种子无效")
    validate_range(e)
    return e

def preflight(server,body):
    require(set(body)=={"op","request","shots","merge","relay","cloud"} and isinstance(body["request"],str) and ID.fullmatch(body["request"]) and
            isinstance(body["shots"],list) and 1<=len(body["shots"])<=128 and type(body["merge"]) is bool and type(body["relay"]) is bool,
            "分镜批量请求无效")
    raw=body["cloud"]
    if all(isinstance(e,dict) and e.get("pass") is True for e in body["shots"]):raw={"provider":"local"}
    require(isinstance(raw,dict) and (raw=={"provider":"local"} or raw.get("provider") in FIXED and not raw.get("tela")),
            "批量云端只支持已验证的固定 Hyperstack / DeepInfra SSH 标准 CUDA 节点；动态 GPU 需单镜确认")
    cfg=ssh_node.options(raw) if raw["provider"]!="local" else None
    with LOCK:
        existing=read(server)
        if existing and existing["id"]==body["request"]:return {"batch":public(server,existing)}
        for token,(deadline,record,review) in list(PENDING.items()):
            if deadline<time.monotonic():PENDING.pop(token,None)
            elif record["id"]==body["request"]:return review
        fd=acquire(server)
        require(fd is not None,"已有分镜批量在运行，请先查看队列")
        os.close(fd)
    rows=[];entries=[];checks={};models_seen={};estimated=0.;total_seconds=0.;count=0;max_download=0
    config_stamp=work_hold.stamp(model_paths.CONFIG)
    config_stamp=list(config_stamp) if config_stamp else None
    for i,raw_entry in enumerate(body["shots"]):
        e=normalize_entry(raw_entry,i);p=e["params"]
        require(not entries or e["index"]>entries[-1]["index"],"分镜编号重复或顺序无效，请重新选择镜头")
        require(not body["relay"] or e["pass"] or p["mode"] in ("ref2v","i2v","flf2v") or e["carry"] in ("auto","off"),"此模式不支持全局尾帧衔接")
        dep=("auto_frame" if e["carry"]=="auto" else "tail" if e["carry"] in TAILS else
             "frame" if body["relay"] and i and not e["pass"] and e["carry"]!="off" else "")
        e["continuation"]=dep
        e["predecessor_index"]=entries[-1]["index"] if dep else None
        result_mode="i2v" if dep=="auto_frame" and p["mode"]=="t2v" else p["mode"]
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
            require(isinstance(seconds,(int,float)) and 0<seconds<=600,"请先指定每镜时长")
            require(dep!="tail" or total_seconds>0 and float(entries[-1]["seconds"])*24>e["carry"],"上一镜太短，无法固定尾段衔接")
            if dep in ("auto_frame","frame") and p["mode"]=="ref2v":
                require(len(p.get("refs",{}).get("images",[]))<9,"下一镜需要留出上一镜尾帧位置")
            expect=dict(backend=spec["backend"],weights=weight_signature(spec),mode=p["mode"],result_mode=result_mode,seconds=seconds,windows=spec.get("windows",1))
            e["expected"]=expect
            if cfg:
                require(spec.get("workbench") and spec["cloud"]==cfg,"批量不能改变已核对的节点或执行方式")
                if expect["weights"] not in checks and ssh_node.storage_kind(spec):
                    checks[expect["weights"]]=ssh_node.storage_preflight(cfg,spec) if ssh_node.storage_kind(spec)=="workspace" else ssh_node.storage_preflight(cfg)
                for name,w in spec["weights"].items():
                    models_seen[fingerprint(w)]=int(w["size"]);max_download+=int(w["size"])
                estimated+=cfg["minutes"]*cfg["rate"]/60
                count+=1
                from colab_workbench import review
                item=review(spec)
            else:item=dict(model=e["model"],seconds=seconds,download=0,uploads=[],prompt=p["prompt"],seed=p["seed"])
        e["seconds"]=seconds
        total_seconds+=seconds
        rows.append(dict(index=e["index"],title=e["title"],model=item.get("model",e["model"]),seconds=seconds,
                         prompt=p.get("prompt","") if not e["pass"] else "",seed=p.get("seed"),
                         canvas=[item.get("width",p.get("width")),item.get("height",p.get("height"))],steps=item.get("steps",p.get("steps")),
                         sampler=item.get("sampler",p.get("sampler_name")),windows=item.get("windows",1),
                         download=item.get("download",0),uploads=item.get("uploads",[]),quality=p.get("quality"),
                         source_range=e["range"] if e.get("slice") else None,assets=list(e["assets"]),
                         continuation=dep,predecessor_index=e["predecessor_index"],result_mode=result_mode,
                         carry=e["carry"],pass_through=e["pass"],notes=item.get("notes",[])))
        entries.append(e)
    require(not body["merge"] or total_seconds<=600,"自动合并最长 600 秒")
    require(config_stamp==(list(work_hold.stamp(model_paths.CONFIG)) if work_hold.stamp(model_paths.CONFIG) else None),"模型路径已变化，请重新核对")
    record=dict(schema=1,id=body["request"],status="queued",cloud=cfg,merge=body["merge"],relay=body["relay"],
                created=time.time(),config_stamp=config_stamp,plans=entries,
                shots=[dict(title=e["title"],index=e["index"],status="queued",progress=0) for e in entries])
    ticket=secrets.token_urlsafe(24)
    target=ssh_node.lookup(cfg)["target"] if cfg else None
    review=dict(ticket=ticket,request=record["id"],shots=rows,count=len(rows),cloud=cfg,paid_count=count,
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
        v=p["refs"]["videos"][0];source=entry["source"]
        v["video"]=op(dict(op="slice",path=source,**entry["range"]))["path"]
        if p.get("soundtrack")==source:p["soundtrack"]=v["video"]
        if v.get("audio"):v["audio"]=op(dict(op="slice",path=v["audio"],**entry["range"]))["path"]
    if mask:p["mask_file"]=op(dict(op="slice",path=p["mask_file"],**mask))["path"]
    dep=entry.get("continuation","")
    if dep=="tail":
        require(previous,"上一镜未成功，不能固定尾段衔接")
        p.update(finish_op="extend",finish_source=previous,overlap=entry["carry"],extend_only=True)
    elif dep in ("frame","auto_frame"):
        require(previous,"上一镜未成功，不能自动承接")
        frame,detail=last_usable_frame(server,previous)
        if row is not None:row["continuation_info"]=detail
        if p["mode"]=="ref2v":
            require(len(p["refs"]["images"])<9,"自动末帧需要一个参考图位置")
            p["refs"]["images"].append(frame)
            p["prompt"]="承接 <Picture "+str(len(p["refs"]["images"]))+"> 画面，以它作为起始构图。"+p["prompt"]
        else:
            if dep=="auto_frame" and p["mode"]=="t2v":p["mode"]="i2v"
            p["image_path"]=frame
    return dict(model=entry["model"],params=p),None

def check_scope(server,rec,entry,body):
    current=work_hold.stamp(model_paths.CONFIG)
    require((list(current) if current else None)==rec["config_stamp"],"模型路径已改变，停止剩余分镜")
    cfg=rec["cloud"]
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
    return spec

def stopped(server,rec):
    p=stopfile(server,rec["id"])
    try:return json.loads(p.read_text()).get("mode") if p.is_file() and not p.is_symlink() else None
    except (OSError,ValueError):return "after"

def run(server,rec,fd):
    outputs=[];failure=None;holds=ExitStack()
    try:
        rec["status"]="running";save(server,rec)
        for i,(entry,row) in enumerate(zip(rec["plans"],rec["shots"])):
            if stopped(server,rec):break
            row["status"]="preparing";save(server,rec)
            while len(server.active())>=8 and not stopped(server,rec):time.sleep(.5)
            if stopped(server,rec):break
            with asset_trash.access(server.RT):
                check_assets(entry)
                if entry.get("continuation"):
                    require(i>0 and rec["shots"][i-1]["status"]=="done" and
                            rec["shots"][i-1].get("output")==outputs[-1] and
                            rec["shots"][i-1]["index"]==entry["predecessor_index"],"实际上一镜未成功，停止衔接")
                body,name=transform(server,entry,outputs[-1] if outputs else None,rec["relay"],row)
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
                                    fingerprint(prepared[1]["_photos"]["weights"])==entry["expected"]["weights"] and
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
            outputs.append(name);row.update(status="done",output=name,progress=100);save(server,rec)
        if not stopped(server,rec) and len(outputs)==len(rec["shots"]):
            if rec["merge"] and len(outputs)>1:
                with work_hold.editing(server.HISTORY,{"op":"merge","names":outputs}):
                    rec["output"]=storyboard.handle({"op":"merge","names":outputs},server.assets)["name"]
            else:rec["output"]=outputs[-1]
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
            holds.close();stopfile(server,rec["id"]).unlink(missing_ok=True);os.close(fd)

def command(server,body):
    require(isinstance(body,dict),"无效分镜请求")
    op=body.get("op")
    if op=="status":require(set(body)=={"op"},"无效请求");return status(server)
    if op=="prepare":
        with asset_trash.access(server.RT):return preflight(server,body)
    if op=="discard":
        require(set(body)=={"op","ticket"} and isinstance(body["ticket"],str),"无效核对")
        with LOCK:PENDING.pop(body["ticket"],None)
        return {"ok":True}
    if op=="confirm":
        require(set(body)=={"op","ticket"} and isinstance(body["ticket"],str),"无效核对")
        digest=hashlib.sha256(body["ticket"].encode()).hexdigest()
        with asset_trash.access(server.RT),LOCK:
            prior=read(server)
            if prior and prior.get("receipt")==digest:return {"batch":public(server,prior)}
            item=PENDING.pop(body["ticket"],None)
            require(item and item[0]>time.monotonic(),"分镜核对已过期")
            _,record,_=item
            if prior and prior["id"]==record["id"]:return {"batch":public(server,prior)}
            fd=acquire(server);require(fd is not None,"已有其他分镜批量正在运行")
            try:
                for entry in record["plans"]:check_assets(entry)
                record["receipt"]=digest
                owner=getattr(server,"QUEUE_OWNER_ID",None)
                if owner:record["owner_session"]=owner
                save(server,record)
                threading.Thread(target=run,args=(server,record,fd),daemon=True,name="storyboard-batch").start()
            except BaseException:os.close(fd);raise
            return {"batch":public(server,record)}
    if op=="stop":
        require(set(body)=={"op","id","mode"} and body["mode"] in ("after","now"),"无效停止请求")
        with LOCK:
            r=read(server)
            require(r and r["id"]==body["id"] and r["status"] in LIVE,"分镜批量已结束")
            if stopped(server,r)!="now":atomic(stopfile(server,r["id"]),{"mode":body["mode"]})
        return {"ok":True}
    raise ValueError("未知分镜批量操作")
