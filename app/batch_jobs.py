"""Inspect local history and operate only on explicitly selected job IDs."""
import re, os
import work_hold, relay_files, relay_local
from pipeline import require

ID = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}")
LIVE = {"running", "queued", "cancelling", "other"}
MODES = {"t2v", "ref2v", "i2v", "flf2v", "viggle", "image", "magi2", "metal_scale", "viggle_2x"}
EXCLUDE = {"cloud_render", "model", "backend", "encoder_path", "image_label", "image_path_meta",
           "model_file", "vae_file", "audio_vae_file", "lora_file", "sampling_canvas",
           "auto_relay", "auto_face", "duration_plan", "cloud", "ticket", "take", "take_import", "take_edit"}

def metadata(s, key):
    require(isinstance(key,str) and ID.fullmatch(key),"任务编号无效")
    folder=s.HISTORY/key
    record=folder/"job.json"
    require(not folder.is_symlink() and not record.is_symlink() and folder.resolve().parent==s.HISTORY.resolve(),
            "任务路径无效")
    meta=s.im.json_file(record)
    require(isinstance(meta,dict) and not meta.get("diagnostic") and meta.get("mode") not in ("test-pattern","test_viggle"),
            "任务记录不可用")
    return folder,meta

def last_message(folder,markers):
    log=folder/"render.log"
    if not log.is_symlink() and log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0,os.fstat(stream.fileno()).st_size-8192))
            for line in reversed(stream.read().decode("utf8","replace").splitlines()):
                if line.startswith(markers):return line.split(" ",1)[1][:400]
    return ""

def read(s,key):
    folder,meta=metadata(s,key)
    with s.guard:
        job=s.job_status(key) if key in s.tasks else {}
        own=job.get("status") in LIVE
    image=meta.get("mode")=="image"
    suffix=".png" if image else ".mp4"
    media=folder/("image.png" if image else "video.mp4")
    has=not media.is_symlink() and media.is_file() and media.stat().st_size>0
    status=job.get("status")
    error=job.get("error","")
    if not own:
        if work_hold.writing(folder):
            status="other"
            job["note"]=last_message(folder,("STAGE ","PROGRESS "))
        elif (folder/".cancelled").exists():status="cancelled"
        elif has:status="done"
        elif not status or status=="done":
            error=last_message(folder,("ERROR ",))
            status="error" if error else "unfinished"
    cloud=meta.get("cloud_render") or {}
    provider=cloud.get("provider") or job.get("provider") or ("cloud" if meta.get("backend")=="cloud" else "local")
    mode=meta.get("mode","")
    retry=bool(status not in LIVE and mode in MODES and not meta.get("take") and not meta.get("character_sheet")
               and not meta.get("finish_op") and (meta.get("model") or mode in ("image","metal_scale","viggle_2x"))
               and not (mode=="magi2" and not meta.get("magi_mode")))
    row=dict(id=key,mode=mode,image=image,status=status,provider=provider,gpu=cloud.get("gpu",""),
             prompt=str(meta.get("prompt",""))[:420],model=str(meta.get("model") or meta.get("image_label") or "")[:160],
             seed=meta.get("seed"),seconds=meta.get("seconds"),steps=meta.get("steps"),
             name=key+suffix if has and status not in LIVE else "",retry=retry,error=str(error)[:400])
    for field in ("can_reveal_relay","progress","note","step","total","elapsed","ahead","waiting_for","release_warning","released","progress_age","video_step_average","video_sampling_left"):
        if field in job:row[field]=job[field]
    if mode=="viggle_2x":
        row["external"]=bool(relay_files.MEDIA.fullmatch(str(meta.get("source_video",""))))
        row["relay_file"]=relay_files.receipt(folder) or job.get("relay_file",{})
        row["relay_output"]=meta.get("relay_output","2×")
        row["model"]="LTX Upscale" if provider=="deepinfra" else "RelayVSR"
        if status!="done":
            idx=relay_local.read_index(folder)
            if type(idx.get("frames")) is int and type(idx.get("total")) is int:
                row.update(saved_frames=idx["frames"],total_frames=idx["total"])
                if isinstance(idx.get("tiles"),dict):row["saved_tiles"]=len(idx["tiles"])
    return row,meta

def listing(s):
    rows=[]
    for folder in s.HISTORY.iterdir():
        if not ID.fullmatch(folder.name) or folder.is_symlink():continue
        try:rows.append(read(s,folder.name)[0])
        except (OSError,ValueError,TypeError,AttributeError,KeyError):continue
    # Sort live tasks at the top, with queued tasks in actual worker order.
    rows.sort(key=lambda r:r["id"],reverse=True)
    rows.sort(key=lambda r:({"running":0,"cancelling":0,"queued":1,"other":2}.get(r["status"],3),r.get("ahead",0)))
    with s.guard:return dict(paused=s.queue_paused,items=rows)

def retry_recipe(s,key):
    row,meta=read(s,key)
    require(row["retry"],"任务已变化或不能直接重试")
    params={k:v for k,v in meta.items() if k not in EXCLUDE and not k.startswith("_")}
    # The destination and any new spending ticket must come from the open workbench.
    if row["image"]:params.pop("image_path",None)
    if row["mode"]=="viggle_2x":
        params.pop("relay_resume",None)
        if (row.get("saved_frames") or row.get("saved_tiles")) and row["provider"]=="local":params["relay_resume"]=key
    if "seconds" in params:params["duration_mode"]="manual"
    return dict(provider=row["provider"],image=row["image"],body=dict(model=meta.get("model",""),params=params))

def trash(s,key,expected):
    row,_=read(s,key)
    require(row["status"]==expected,"任务状态已改变，请刷新")
    require(row["status"] not in LIVE,"任务仍在使用")
    if row["name"]:return s.trash_work(row["name"])
    with s.guard:
        require(key not in s.running and key not in s.active(),"任务正在运行")
        require(s.HISTORY.resolve()==s.j.g.HISTORY and s.HISTORY.parent==s.ROOT/"outputs","任务库路径异常")
        require(not work_hold.legacy_busy(s.HISTORY,key,source=True),"旧版正在生成，暂不可清理")
        return s.move_locked(key,record_only=True)

def command(s,body):
    require(type(body) is dict,"请求格式无效")
    action=body.get("action")
    if action=="pause":
        require(type(body.get("paused")) is bool,"暂停状态无效")
        with s.dispatch:
            s.queue_paused=body["paused"]
            s.dispatch.notify_all()
            s.update_waiting_logs()
        return dict(paused=s.queue_paused)
    if action=="recipe":return retry_recipe(s,body.get("id"))
    if action=="reveal-relay":
        # Only the native selection and completed copy can supply a path.
        with s.guard:
            task=s.tasks.get(body.get("id"),{})
            path=task.get("_relay_output")
            require(task.get("status")=="done" and path and not path.is_symlink() and path.is_file(),
                    "原目录中的成片不可用，请在作品库查看")
        s.sp.run(["/usr/bin/open","-R",str(path)],check=True,timeout=10)
        return dict(ok=True)
    require(action in ("cancel","trash"),"批量操作无效")
    items=body.get("items")
    require(type(items) is list and 0<len(items)<=128,"每次请选择 1–128 项")
    seen=set()
    for item in items:
        require(isinstance(item,dict) and isinstance(item.get("id"),str) and ID.fullmatch(item["id"])
                and item["id"] not in seen and isinstance(item.get("status"),str),"任务编号无效或重复")
        seen.add(item["id"])
    results=[]
    for item in items:
        key=item["id"]
        try:
            if action=="cancel":
                with s.guard:
                    require(item["status"] in ("running","queued") and
                            s.tasks.get(key,{}).get("status")==item["status"],"任务状态已改变，请刷新")
                    require(s.cancel(key),"该任务已停止")
                    pending=key in s.running
            else:
                trash(s,key,item["status"])
                pending=False
            results.append(dict(id=key,ok=True,pending=pending))
        except (ValueError,OSError,KeyError,TypeError) as e:
            results.append(dict(id=key,ok=False,error=str(e)[:180]))
    return dict(results=results)
