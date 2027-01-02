"""Loopback-only, single-session job server, no generic filesystem endpoints."""
import sys,os,threading,queue,uuid,shutil,subprocess as sp,time,signal,json,collections,secrets,re,mimetypes,traceback
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlsplit,unquote,parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parent))
if __name__=="__main__":os.chdir(sys.argv[1])
import work_hold, fcntl
from contextlib import ExitStack
PICKER_KEY=os.environ.pop("STARGATE_RELAY_KEY","")
import relay_files
import jobs as j
import takes
import model_paths as mp
import image_models as im
import duration
import cloud
import colab_lease
import materials
import asset_trash
import inspiration
import optional_weights
import storyboard, model_scan, finishing, mcp_local, refmods, batch_jobs, storyboard_queue
from glimmer import Assistant
from jobs import ROOT,RT,UPLOADS,HISTORY,require,GIB
from webui import page
os.umask(0o077)
prefix="/"+secrets.token_urlsafe(32)+"/"
# Non-secret session identity for project-owned batch records. Never share
# the HTTP capability prefix or impersonate another service.
QUEUE_OWNER_ID=uuid.uuid4().hex
guard=threading.RLock()
dispatch=threading.Condition(guard)
queue_paused=False
assets=materials.Library(UPLOADS)
asset_session=None
glimmer=Assistant()
logs=collections.deque(maxlen=500)
tasks={}
waiting=queue.Queue()
running={}
source_of={}
releasing_colab=False

def colab_busy():
    with guard:
        return releasing_colab or any(tasks[k].get("colab") for k in set(active())|set(running) if k in tasks)

def failed_colab_allocation():
    # Use only this instance's last Colab job. A new submission or success
    # supersedes the notice, even when other instances share the output folder.
    with guard:
        for key in reversed(tasks):
            task=tasks[key]
            if task.get("colab"):
                return key if task.get("status")=="error" and task.get("allocation_failed") else None


def forget_public(body):
    require(set(body)=={"name","confirmed"} and body["confirmed"] is True,"请先核对并终止 Colab 会话")
    with guard,colab_lease.exclusive():
        require(not colab_busy(),"请先等待 Colab 任务结束")
        item=colab_lease.read()
        require(item and "public_project" in item and item["state"]=="check" and item["name"]==body["name"],
                "无法清除记录，请先尝试释放并核对当前环境")
        colab_lease.clear(item)
    return dict(ok=True)


def release_colab(body):
    global releasing_colab
    require(set(body)=={"name"} and type(body["name"]) is str,"请指定当前 Colab 环境")
    with guard:
        require(not colab_busy(),"有 Colab 任务正在运行或排队，请等待完成后再释放")
        releasing_colab=True
    try:
        result=cloud.release_colab(body["name"])
        note("Colab · "+body["name"]+(" · 当前账号已无此环境" if result["absent"] else " · 已释放"))
        return result
    finally:
        with guard:releasing_colab=False

def active():
    with guard:return [k for k,t in tasks.items() if t["status"] in ("queued","running") or (t["status"]=="cancelled" and k in running)]
def log_focus():
    """Only this service's worker can choose the log to follow. History is shared."""
    with guard:
        # A cancelled worker can still be logging while it cleans up.
        for key,task in tasks.items():
            if task["status"]=="running" or key in running:
                return dict(job=key,status="cancelling" if task["status"]=="cancelled" else task["status"])
        for key,task in tasks.items():
            if task["status"]=="queued":
                return dict(job=key,status="queued")
        # Stay on our most recently finished task between jobs. Never use
        # another process's timestamps or a never-started queue cancellation.
        last=max((k for k,t in tasks.items() if "started" in t),
                 key=lambda k:tasks[k]["started"],default=None)
        return dict(job=last,status=tasks[last]["status"] if last else "idle")

def note(line):
    with guard:logs.append(time.strftime("%H:%M:%S ")+line[:650]+"\n")
def image_progress(line):
    # Both Qwen 2.1 entry points use a bare tqdm(range(...)). Ignore file downloads.
    clean=re.sub(r"\x1b\[[0-9;]*[A-Za-z]","",line).strip()
    m=re.match(r"^(?:[^|]*?(?:steps?|sampling|denoising)\s*:?\s*)?\d{1,3}%\s*\|[^|]*\|\s*(\d+)\s*/\s*(\d+)\s*\[",clean,re.I)
    if m and 0<=int(m[1])<=int(m[2]) and int(m[2])>0:
        return f"PROGRESS 图片采样 {m[1]}/{m[2]}"
    return clean

def stage(t,line):
    # Duplicate boundary reports are not new work. Only changed stage/count
    # updates the clock, not an ordinary log line or health poll.
    def mark(key):
        if t.get("_progress_key") != key:
            t.update(_progress_key=key, _progress_stamp=time.monotonic())

    def clear_video_timing():
        t.pop("_video_timing",None)

    if line.startswith("INPUT "):
        clear_video_timing()
        mark(("input",line[6:86]))
        t.update(input_stage=line[6:86],note=line[6:86],step=None,total=None,progress=0)
        return True
    # Use measured renderer timings for a per-pass estimate. An enqueued
    # denoise step is not a guarantee that the final output is ready.
    timing=re.fullmatch(r"TIMING 采样 (\d+)/(\d+) · 本步 ([\d.]+) s · 累计 ([\d.]+) s · 平均 ([\d.]+) s/步",line)
    if timing:
        done,total=int(timing[1]),int(timing[2])
        try:average=float(timing[5])
        except ValueError:return False
        if not t.get("image") and 0<done<=total and 0<average<86400:
            previous=t.get("_video_timing")
            if not previous or previous[:2]!=(done,total):
                t["_video_timing"]=(done,total,average)
                mark(("sample",done,total))
        return False  # Keep the timing line in the normal task log.
    if not line.startswith(("PROGRESS video VAE encoder ","PROGRESS Qwen vision ")):
        if line.startswith(("PROGRESS ","STAGE ")):t.pop("input_stage",None)
    if line.startswith("STAGE 人物设定图 "):
        t["sheet_view"]=line[6:]
        t.pop("sampling",None)
        t.pop("first_step",None)
    elif line.startswith("STAGE 合成人物设定图"):
        t.pop("sheet_view",None)
    m=re.match(r'PROGRESS (.+) (\d+)/(\d+)',line)
    if m and 0<=int(m[2])<=int(m[3]) and int(m[3])>0:
        current,total=int(m[2]),int(m[3])
        sampling=m[1] in ("denoise","denoise enqueue")
        if not sampling or current==0:
            clear_video_timing()
        mark(("sample" if sampling else m[1],current,total))
        t.update(note=m[1],step=current,total=total,progress=min(99,(200*current+total)//(2*total)))
        if m[1]=="图片采样" and current<total:
            t.setdefault("sampling",time.monotonic())
            t.setdefault("first_step",current)
        return True
    if line.startswith(("STAGE ","Metal ·","PLAN ","Apple backend")):
        clear_video_timing()
        mark(("stage",line[:88]))
        t.update(note=line.removeprefix("STAGE ")[:88],step=None,total=None,progress=0)
    return False

def waiting_detail(k):
    ids=active()
    ahead=ids.index(k)
    if queue_paused:return ahead,"队列暂停，等待恢复"
    if not ahead:return 0,"等待启动"
    other=tasks[ids[0]]
    if other["status"]!="running":return ahead,"等待前方任务启动"
    label="图片" if other["image"] else "视频"
    name=other["note"]
    desc={"denoise enqueue":"采样已提交","denoise":"采样","text encoder":"提示词编码",
          "precompute AdaLN":"预计算","Qwen vision":"参考图编码","video VAE encoder":"视频编码",
          "load transformer core":"加载主模型","audio VAE":"音频解码","encode":"封装"}.get(name,name)
    counts=f' {other["step"]}/{other["total"]}' if other.get("total") else ""
    return ahead,label+" · "+desc+counts

def update_waiting_logs():
    # Called under guard. A queued image has its own log even while video owns the GPU.
    for k,t in tasks.items():
        if not t.get("image") or t["status"]!="queued":continue
        ahead,detail=waiting_detail(k)
        value=f"排队中 · 前方 {ahead} 项 · {detail}"
        if t.get("waiting_line")==value:continue
        t["waiting_line"]=value
        try:
            with (HISTORY/k/"render.log").open("a",encoding="utf8") as log:
                print("STAGE "+value,file=log)
        except OSError:pass

def job_status(k):
    with guard:
        t=tasks.get(k)
        if not t:
            return dict(status="unavailable",owned=False,error="当前工作台无法读取该任务状态，请在任务管理或原工作台核对。")
        data=t.copy()
        data["owned"]=True
        data.pop("_publishing",None)
        for key in ("_hold","_fds","relay_cloud","_relay_grant","_relay_output"):data.pop(key,None)
        if t["status"]=="done" and k in running:
            data.update(status="running",note="正在准备后续任务",step=None,total=None)
            data.pop("finished",None)
        if t["status"]=="cancelled" and k in running:
            data.update(status="cancelling",note="正在停止并核对清理状态")
            data.pop("finished",None)
        if t["status"]=="running" and t.get("live_preview"):
            try:data["preview_version"]=str((HISTORY/k/"preview.jpg").stat().st_mtime_ns)
            except OSError:pass
        data.pop("waiting_line",None)
        data.pop("face_plan",None)
        end=data.pop("finished",time.monotonic())
        queued=data.pop("queued_at",end)
        start=data.pop("started",None)
        sample=data.pop("sampling",None)
        first=data.pop("first_step",0)
        data.pop("_progress_key",None)
        updated=data.pop("_progress_stamp",None)
        video_timing=data.pop("_video_timing",None)
        data["elapsed"]=max(0,int(end-(start if start is not None else queued)))
        if data["status"]=="running":
            if updated is not None or start is not None:
                data["progress_age"]=max(0,int(end-(updated if updated is not None else start)))
            if video_timing and data.get("note") in ("denoise","denoise enqueue"):
                done,total,average=video_timing
                if done==data.get("step") and total==data.get("total") and done>=2 and done<total:
                    data["video_step_average"]=round(average,1)
                    data["video_sampling_left"]=max(1,round((total-done)*average))
        if t["status"]=="queued":
            data["ahead"],data["waiting_for"]=waiting_detail(k)
        if t["status"]=="running" and t.get("note")=="图片采样" and sample is not None:
            done=t["step"]-first
            if done>=2 and t["step"]<t["total"]:
                data["sampling_left"]=max(1,round((end-sample)*(t["total"]-t["step"])/done))
        return data

def cancel(k):
    with guard:
        t=tasks.get(k)
        if not t or t["status"] not in ("queued","running") or t.get("_publishing"):return False
        if t["status"]=="queued":release_holds(t)
        (HISTORY/k/".cancelled").touch(exist_ok=True)
        t.update(status="cancelled",error="已取消",finished=time.monotonic())
        dispatch.notify_all()
        note(k+" · 已取消")
        update_waiting_logs()
        proc=running.get(k)
        if proc and proc.poll() is None:
            # The cloud bridge owns cleanup. Forward exactly one termination
            # through jobs.py and give the provider time to release the GPU.
            try:
                if t.get("cloud"):proc.terminate()
                else:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            def force():
                if proc.poll() is None:
                    try:os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            timer=threading.Timer(190 if t.get("cloud") else 4,force)
            timer.daemon=True
            timer.start()
        return True

def release_holds(task):
    task.pop("_relay_grant",None)
    hold=task.pop("_hold",None)
    task.pop("_fds",None)
    if hold:hold.close()


def submit(body,*,ticket=None):
    # Do not hold the queue lock while the local planner reads a clip or runs.
    if ticket is not None:
        body,timing=cloud.consume(ticket)
    else:
        require(isinstance(body,dict) and "cloud" not in body,"云端任务需要逐次确认")
        timing=duration.apply(body["params"],j.media)
    # Pin source directories before probing. Transfer the open descriptors
    # to the queued task only when admission succeeds.
    with ExitStack() as holds:
        names=work_hold.sources(body)
        fds=work_hold.read_sources(holds,HISTORY,names)
        config=work_hold.stamp(mp.CONFIG)
        spec=j.resolve(body)
        if spec.get("character_sheet"):
            import character_sheet
            character_sheet.check_references(spec)
        if spec.get("workbench"):
            require(cloud.hashes(spec)==body["_photos"],"待上传内容或模型发生变化，请重新确认")
        with guard:
            require(config==work_hold.stamp(mp.CONFIG),"模型设置已变更，请重新提交")
            return admit(body,timing,spec,ticket,names,fds,holds)


def admit(body,timing,spec,ticket,names,fds,holds):
    require(not refmods.busy(),"RefMod 正在提取，请稍后提交生成任务")
    require(not glimmer.local_busy() or "cloud" in body,"请先等待或停止本机 AI 助手")
    # One-shot request, deliberately absent from reusable job.json/presets.
    relay=body.get("auto_relay",False)
    face=body.pop("auto_face",False) if ticket is None else False
    require(type(face) is bool,"自动修脸设置无效")
    if face:
        p=body["params"]
        require(not relay and p["mode"]=="ref2v" and spec["backend"]=="metal" and
                not spec.get("longform") and not spec.get("finish_op") and spec["seconds"]<=15 and
                p.get("refs",{}).get("images") and "hyperflow" not in body["model"].lower(),
                "自动修脸需要本机 H3 参考生成、第一张人物图和不超过 15 秒的片段，不能同时自动超分")
    if spec.get("cloud",{}).get("provider")=="colab":
        require(not releasing_colab,"Colab 正在释放，请稍后重新提交")
        colab_lease.match(spec["cloud"])
    if not spec.get("workbench"):body.pop("auto_relay",None)
    require(type(relay) is bool and (not relay or
            (spec.get("local_backend",spec["backend"])=="metal" and spec.get("refine") and not spec.get("finish_op"))),
            "自动超分需要启用潜空间二采")
    require(spec["backend"] not in ("mps","ideogram") or j.PY.is_file(),"没有找到 PyTorch 环境")
    require(len(active())<8,"队列已满")
    image=spec["mode"]=="image"
    if image:require(not any(tasks[k].get("image") for k in active()),"已有图片任务，请等待完成")
    grant=relay_files.claim(body)
    k=time.strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]
    dest=HISTORY/k
    dest.mkdir()
    if grant:relay_files.record(dest,dict(original=grant[2]))
    fds.append(holds.enter_context(work_hold.hold(dest,exclusive=True)))
    settings=dict(body["params"],model=body.get("model",""),backend=spec["backend"])
    for key in tuple(settings):
        if key.startswith("license_"):settings.pop(key,None)
    if spec.get("requested_canvas"):
        settings["sampling_canvas"]=[spec["width"],spec["height"]]
    if "take_import" in body:
        settings=dict(mode="excerpt",width=spec["width"],height=spec["height"],
                      seconds=spec["seconds"],source=body["take_import"])
    if spec.get("take_hd"):
        settings.update(width=spec["take_hd"]["width"],height=spec["take_hd"]["height"])
    if spec.get("export_range"):
        first,last=spec["export_range"]
        if first or last!=spec["frames"]:
            settings=dict(mode="excerpt",length=last-first,seconds=(last-first)/24,
                          width=spec["width"],height=spec["height"],sources=[body["take_edit"]["source"]])
    if "take_edit" in body:
        settings.update(take=body["take_edit"],finish_op="take")
    if spec["backend"]=="cloud":
        if spec.get("workbench"):
            settings["cloud_render"]=dict(spec["cloud"],steps=spec.get("steps"),sampler=spec.get("sampler"),
                weights=spec["weight_names"],windows=spec["windows"])
            if settings["cloud_render"].pop("public_project",None):
                settings["cloud_render"]["allocation_api"]="public"
            if spec.get("tela"):
                settings.update(width=spec["width"],height=spec["height"],seed=spec["seed"])
                settings["cloud_render"]["engine"]="tela"
            if "cuda" in spec:settings["cloud_render"]["cuda"]=spec["cuda"]
        else:settings["cloud_render"]=dict(spec["cloud"],steps=4,sampler="euler")
    if image:
        if spec.get("image_engine")=="moss":
            label=spec["image_label"]
            settings.update(steps=spec["steps"],seed=spec["seed"])
        elif spec["backend"]=="ideogram":label="Ideogram 4.6 dev"
        elif spec.get("api_kind") or spec.get("tela"):label=spec["weight_names"]["base"]
        elif spec.get("local_backend",spec["backend"])=="h3_image":label="MiniMax H3 Image"
        else:label=im.label(Path(spec["model"]))
        settings.update(image_label=label,image_path=spec["model"])
        settings.update({key:spec[key] for key in im.IMAGE_FIELDS if key in spec})
    if spec.get("clip"):settings["encoder_path"]=spec.get("donor",spec["clip"])
    for field in ("model","vae","audio_vae","lora"):
        if spec.get(field):settings[field+"_file"]=Path(spec[field]).name
    (dest/"job.json").write_text(json.dumps(settings,ensure_ascii=False,indent=2))
    tasks[k]=dict(image=image,backend=spec["backend"],live_preview=bool(spec.get("live_preview")),status="queued",note="排队中",progress=0,queued_at=time.monotonic())
    tasks[k].update(_fds=tuple(fds),_hold=holds.pop_all())
    if spec["mode"] in ("viggle_2x","metal_scale"):tasks[k]["upscale"]=True
    if grant:tasks[k]["_relay_grant"]=grant
    if spec["backend"]=="cloud":
        tasks[k].update(cloud=True,provider=spec["cloud"]["provider"],web_runtime=bool(spec["cloud"].get("web")),colab=spec["cloud"]["provider"]=="colab",cloud_rate=spec["cloud"]["rate"],
                        cloud_unit="CU" if spec["cloud"]["provider"]=="colab" else "USD")
    if face:
        tasks[k]["face_plan"]=(body["model"],p["refs"]["images"][0],p["seed"],p.get("lora_name")==j.PIKA)
    if relay:
        tasks[k]["auto_relay"]=True
        if spec.get("workbench"):tasks[k]["relay_cloud"]=spec["cloud"]
    if image:update_waiting_logs()
    if names:source_of[k]=names[0]
    waiting.put((k,body))
    note(k+" · "+spec["mode"]+" · "+spec["backend"])
    return dict(job_id=k,duration_plan=timing)

def queue_face(k):
    """Queue a separate, cancellable portrait correction. Never overwrite the first render."""
    with guard:
        t=tasks[k]
        if t["status"]!="done" or "face_plan" not in t:return
        model,portrait,seed,pika=t.pop("face_plan")
    try:
        src=HISTORY/k/"video.mp4"
        require(not src.is_symlink() and src.is_file(),"找不到源视频")
        with src.open("rb") as fp:
            upload=assets.receive(fp,src.stat().st_size,"mp4",k+".mp4")
        p=dict(mode="viggle",swap_engine="metal",swap_goal="face",swap_mask="faces",
               face_crop=True,crop_size=512,face_target="largest",short_edge=736,swap_window=243,
               swap_audio="source",source_video=upload["path"],ref_images=[portrait],
               prompt="Match the face of the main performer in <Video 1> to the portrait in <Picture 1>. "
                      "Keep expression, timing, gaze, hair, lighting, natural skin texture and lip motion.",
               seed=seed,sampler_name="euler",steps=6 if pika else 20,lora_name=j.PIKA if pika else None)
        child=submit(dict(model=model,params=p))["job_id"]
        with guard:
            t["face_job"]=child
            tasks[child]["face_source"]=k
        message="原片已保留，自动修脸已排队 · "+child
    except Exception as exc:
        message="原片已保留，自动修脸未排队 · "+str(exc)[:240]
        t["face_error"]=message
    note(k+" · "+message)
    try:
        with (HISTORY/k/"render.log").open("a",encoding="utf8") as log:
            print("STAGE "+message,file=log)
    except OSError:pass


def queue_relay(k):
    """Consume a successful refinement's one-shot request under the queue lock."""
    with guard:
        t=tasks[k]
        if t["status"]!="done" or not t.pop("auto_relay",False):return
    try:
        request=dict(params=dict(mode="viggle_2x",source_video=k+".mp4",seed=-1))
        if "relay_cloud" in t:
            # Parent review explicitly covers this derivative and its compute charge.
            request["cloud"]=t["relay_cloud"]
            review=cloud.prepare(request,j.media)
            child=submit(None,ticket=review["ticket"])["job_id"]
        else:child=submit(request)["job_id"]
    except Exception as exc:
        message="二采成片已保留，RelayVSR 2× 未排队 · "+str(exc)[:240]
        t["relay_error"]=message
    else:
        with guard:
            t["relay_job"]=child
            tasks[child]["relay_source"]=k
        message="二采成片已保留，RelayVSR 2× 已排队 · "+child
    note(k+" · "+message)
    try:
        with (HISTORY/k/"render.log").open("a",encoding="utf8") as log:
            print("STAGE "+message,file=log)
    except OSError:pass


queue_renderer=j.QueueRenderer()

def worker():
    while True:
        try:k,body=waiting.get(timeout=30 if queue_renderer.session else None)
        except queue.Empty:
            with guard:queue_renderer.close()
            continue
        t=tasks[k]
        dest=HISTORY/k
        try:
            with dispatch:
                while queue_paused and t["status"]=="queued":dispatch.wait()
                if t['status']=="cancelled":continue
                t.update(status="running",note="启动中",started=time.monotonic())
                update_waiting_logs()
                if t["image"]:
                    with (dest/"render.log").open("a",encoding="utf8") as log:
                        print("STAGE 检查图片模型",file=log)
            options=queue_renderer.prepare(body)
            with guard:
                if t["status"]=="cancelled":continue
                if t.get("_fds"):
                    options["pass_fds"]=tuple(options.get("pass_fds",()))+t["_fds"]
                proc=sp.Popen([sys.executable,"-ISBu",j.__file__,dest],cwd=ROOT,**options,start_new_session=True,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.STDOUT,encoding="utf8",errors="replace")
                running[k]=proc
            with proc,(dest/"render.log").open("a",encoding="utf8") as log:
                proc.stdin.write(json.dumps(body))
                proc.stdin.close()
                last=""
                for line in proc.stdout:
                    line=line.strip()
                    if t["image"]:line=image_progress(line)
                    if not line or "it/s]" in line or "s/block]" in line:continue
                    print(line,file=log,flush=True)
                    with guard:
                        if t["image"] and line.startswith("MEMORY "):
                            t["memory"]=line[7:100]
                            continue
                        if not stage(t,line):
                            last=line
                            note(line)
                        elif t["note"]=="图片采样" and t["step"]==t["total"]:
                            line="STAGE 解码图片"
                            print(line,file=log,flush=True)
                            stage(t,line)
                        if not t["image"] and line.startswith(("PROGRESS ","STAGE ")):update_waiting_logs()
            with guard:
                grant=t.pop("_relay_grant",None)
                publish=grant and not proc.returncode and (dest/"video.mp4").is_file() and t["status"]!="cancelled"
                if publish:t.update(_publishing=True,note="保存到原视频目录",progress=99)
            if publish:
                receipt=dict(original=grant[2])
                try:
                    receipt["saved"]=relay_files.save(grant,dest/"video.mp4",body["params"].get("relay_output","2x"))
                except (OSError,ValueError):
                    receipt["warning"]="未能写入原目录，已保留作品库成片，请另存为。"
                try:
                    relay_files.record(dest,receipt)
                except OSError:note("无法记录外部视频保存状态")
                with guard:
                    t.update(relay_file=receipt)
                    if receipt.get("saved"):
                        t["_relay_output"]=grant[0]/receipt["saved"]
                        t["can_reveal_relay"]=True
            with guard:
                if t.get("cloud"):
                    try:
                        report=json.loads((dest/"cloud-usage.json").read_text())
                        for field in ("remote_cleanup","released","retained","no_active_sessions","allocation"):
                            if field in report:t[field]=report[field]
                        t["allocation_failed"]=(report.get("provider")=="colab" and
                                                report.get("allocation") in ("unavailable","rejected","unknown") and
                                                report.get("allocation_http") in (412,502,503,504))
                        t["release_warning"]=report.get("released") is False and not report.get("retained") and not report.get("no_active_sessions")
                    except (OSError,ValueError):
                        pass
                if t['status']=="cancelled":
                    (dest/".cancelled").touch(exist_ok=True)
                    continue
                output="image.png" if t["image"] else "video.mp4"
                if proc.returncode or not (dest/output).is_file():raise ValueError(last or f"Worker exit {proc.returncode}")
                result=dict(image=k+".png") if t["image"] else dict(videos=[dict(filename=k+".mp4")])
                # Allow automatic follow-ups to read the finished movie while
                # the parent still protects it from deletion.
                if t.get("_fds"):fcntl.flock(t["_fds"][-1],fcntl.LOCK_SH)
                t.update(status="done",progress=100,result=result,finished=time.monotonic())
            # Source locks protect the parent through handoff. Do not hold
            # the UI queue lock across large copies or cloud preflight calls.
            if t.get("auto_relay"):queue_relay(k)
            if t.get("face_plan"):queue_face(k)
        except Exception as e:
            with guard:
                note(str(e))
                if t["status"]!="cancelled":
                    t.update(status="error",error=str(e)[:400],finished=time.monotonic())
                    # Handle failures before the worker can emit an ERROR line.
                    try:
                        with (dest/"render.log").open("a",encoding="utf8") as log:
                            print("ERROR 任务失败 · "+str(e).removeprefix("ERROR ")[:400],file=log)
                    except OSError:pass
        finally:
            with guard:
                if t.get("status")!="done":queue_renderer.close()
                running.pop(k,None)
                if t["status"]=="cancelled":t["finished"]=time.monotonic()
                release_holds(t)
                if t.get("live_preview"):
                    for file in ("preview.jpg","preview.jpg.part"):
                        try:(dest/file).unlink(missing_ok=True)
                        except OSError:pass
                source_of.pop(k,None)
                update_waiting_logs()
            waiting.task_done()

def release_memory():
    # The MPS worker owns its own buffers. Only trim this service's allocator here.
    import ctypes, gc
    pending=False
    with guard:
        busy=bool(running)
        if not busy and not any(t.get("status")=="running" for t in tasks.values()):queue_renderer.close()
        for key in running:
            # Only MPS jobs create request.json in a per-job scratch folder.
            for config in (HISTORY/key).glob(".scratch-*/request.json"):
                if config.parent.is_symlink() or config.is_symlink():continue
                try:
                    with config.with_name(".trim-mps").open("xb"):pass
                except FileExistsError:pass
                except OSError:continue
                pending=True
    gc.collect()
    released=0
    if sys.platform=="darwin":
        trim=getattr(ctypes.CDLL(None),"malloc_zone_pressure_relief",None)
        if trim:
            trim.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
            trim.restype=ctypes.c_size_t
            released=trim(None,0)
    status=f"本地服务回收 {released/1048576:.1f} MiB" if released>=1048576 else "已检查服务内存，回收量不足 1 MiB"
    if pending:status+="。已请求在推理间隙清理 MPS 缓存"
    elif busy:status+="。运行中的模型将在任务结束时释放"
    else:status+="。当前没有驻留模型"
    note(status)
    return dict(ok=True,released_bytes=released,mps_requested=pending,message=status)

def trash_assets(body,*,confirmed=False):
    require(asset_session is not None,"素材移除服务不可用，请重新打开项目。")
    require(isinstance(body,dict) and set(body)==({"paths","protected","token"} if confirmed else {"paths","protected"}),"素材移除请求无效")
    paths,protected=body["paths"],body["protected"]
    require(Path(UPLOADS).resolve()==(RT/"uploads").resolve() and not UPLOADS.is_symlink() and
            HISTORY.resolve()==j.g.HISTORY and HISTORY.parent==ROOT/"outputs","项目路径异常，已阻止移除。")
    with asset_session.exclusive(), asset_trash.access(RT,exclusive=True):
        with guard:
            require(not running and not active() and not glimmer.busy() and not refmods.busy(),"请等所有任务和 AI 助手完成后再移除素材。")
            require(mcp_local.SESSION is None,"请先关闭 MCP 助手连接，再移除素材。")
            with cloud.LOCK:
                require(not any(record[0]>time.monotonic() for record in cloud.PENDING.values()),"请先完成或取消云端任务确认，再移除素材。")
        require(not asset_trash.other_sessions(ROOT,HISTORY),"请先关闭此项目的其他 Stargate 窗口或旧版任务，再移除素材。")
        if not confirmed:return asset_trash.preview(assets,HISTORY,RT,paths,protected)
        helper=j.g.BIN.with_name("StargateTrash")
        result=asset_trash.execute(assets,HISTORY,RT,paths,protected,body["token"],lambda name,sig:asset_trash.move_native(UPLOADS,name,sig,helper))
        note("已移到废纸篓："+str(result["moved_files"])+" 份项目素材副本")
        return result


def trash_work(name):
    """Serialize removals with queue admission. Never permanently erase a file."""
    with guard:
        require(HISTORY.resolve()==j.g.HISTORY and HISTORY.parent==ROOT/"outputs","作品库路径异常，已取消删除。")
        if isinstance(name,str) and name.endswith(".png"):im.image_file(name)
        else:j.video_file(name)
        key=name[:-4]
        require(key not in running and key not in active(),"作品仍在生成，请稍后再试。")
        require(not any(src==name and (k in running or k in active())
                        for k,src in source_of.items()),"该作品正在排队或用于放大，请稍后再试。")
        require(not work_hold.legacy_busy(HISTORY,key,source=True),"旧版 Stargate 正在生成，请等旧版队列结束再移除作品")
        return move_locked(key)


def move_locked(key,*,record_only=False):
    with work_hold.hold(HISTORY/key,exclusive=True):
        job=HISTORY/key/"job.json"
        require(job.is_file() and not job.is_symlink(),"作品缺少有效任务记录。")
        meta=json.loads(job.read_text())
        require(isinstance(meta,dict) and meta.get("mode")!="test-pattern","该项目不在作品库中。")
        helper=j.g.BIN.with_name("StargateTrash")
        require(helper.is_file(),"找不到废纸篓组件，请重新构建应用。")
        args=[helper,key]
        if record_only:
            require(not any((HISTORY/key/name).exists() or (HISTORY/key/name).is_symlink()
                            for name in ("video.mp4","image.png")),"任务已有作品，请刷新后重新选择")
            args=[helper,"--record",key]
        result=sp.run(args,cwd=HISTORY,stdin=sp.DEVNULL,capture_output=True,text=True,env=j.g.CLEAN)
        require(result.returncode==0,result.stderr.strip()[:160] or "移到废纸篓失败。")
        note(key+" · 已移到废纸篓")
        return dict(ok=True)
def cloud_timing(folder):
    path=folder/"cloud-usage.json"
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size>256*1024:return {}
        usage=json.loads(path.read_text())
        match=usage["comparison"]
        if not all(re.fullmatch("[0-9a-f]{64}",match[k]) for k in ("inputs","weights")):return {}
        if usage["engine"] not in ("CUDA","tela") or usage["gpu"] not in ("H100","H200"):return {}
        if usage["provider"] not in ("hyperstack","deepinfra_ssh"):return {}
        stats={k:usage[k] for k in ("engine","gpu","provider","elapsed_sec")}
        stats.update(inputs=match["inputs"],weights=match["weights"])
        if not 0<=stats["elapsed_sec"]<86400:return {}
        if usage.get("windows"):
            seconds=sum(win["seconds"] for win in usage["windows"])
            if 0<seconds<86400:stats["window_sec"]=round(seconds,2)
        if "build_cache_hit" in usage:
            stats["cached"]=usage["build_cache_hit"] is True
            stats["build_sec"]=int(usage["build_check_sec"])
        return {"timing":stats}
    except (OSError,KeyError,ValueError,TypeError,OverflowError,AttributeError):return {}


def history():
    items=[]
    allowed=j.catalog()[0]
    with guard:busy=set(active()) | set(running)
    for path in sorted(HISTORY.glob("*/video.mp4"),reverse=True):
        if path.parent.name in busy:continue
        name=path.parent.name+".mp4"
        try:
            j.video_file(name)
            if work_hold.writing(path.parent):continue
            data=json.loads((path.parent/"job.json").read_text())
            if data.get("mode")=="test-pattern":continue
            if not isinstance(data,dict) or (data.get("model") not in allowed and data.get("backend")!="cloud" and data.get("mode") not in ("montage","excerpt","finish","metal_scale","face_preview","magi2","diffusers_video")):data={"mode":data.get("mode","")} if isinstance(data,dict) else {}
            take=takes.summary(path.parent)
            timing=cloud_timing(path.parent) if data.get("cloud_render") else {}
            items.append(dict(name=name,settings=data,cover_version=materials.cover_version(path),
                              **timing,**({"take":take} if take else {})))
        except Exception:continue
    return dict(items=items)
def templates(body=None):
    file=RT/"prompt-templates.json"
    require(not file.is_symlink(),"模板路径无效")
    if body is None:
        if not file.is_file():return {"items":[]}
        require(file.stat().st_size<=128*1024,"模板过大")
        body=json.loads(file.read_text("utf8"))
        save=False
    else:save=True
    values=body.get("items") if isinstance(body,dict) else None
    require(isinstance(values,list) and len(values)<=100,"最多 100 个模板")
    seen=set()
    for row in values:
        require(isinstance(row,dict) and set(row)=={"name","prompt"} and
                all(isinstance(row[k],str) and row[k].strip() and len(row[k])<=n and
                    "\0" not in row[k] for k,n in (("name",60),("prompt",8000))),"模板格式无效")
        require(row["name"] not in seen,"模板名称重复")
        seen.add(row["name"])
    result={"items":values}
    if save:
        raw=json.dumps(result,ensure_ascii=False).encode()
        require(len(raw)<=128*1024,"本机提示词模板总大小上限 128 KiB")
        scratch=file.with_suffix("."+uuid.uuid4().hex+".tmp")
        with scratch.open("xb") as f:f.write(raw)
        scratch.replace(file)
    return result

def latest_video():
    for record in sorted(HISTORY.glob("*/job.json"),reverse=True):
        if record.is_symlink() or record.parent.is_symlink():continue
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}",record.parent.name):continue
        try:
            job=im.json_file(record)
            if job.get("diagnostic") or job.get("finish_op") or job.get("mode") not in ("t2v","ref2v","i2v","flf2v","viggle"):continue
            if not isinstance(job.get("prompt"),str):continue
            if job.get("backend")=="cloud" and job.get("cloud_render",{}).get("profile") in ("workbench","hosted"):
                j.resolve(dict(model=job["model"],params=job.copy()),remote=True)
            else:j.resolve(dict(model=job["model"],params=job.copy()))
            return job
        except (KeyError,AttributeError,OSError,TypeError,ValueError) as e:
            raise ValueError("最近一次任务的模型或素材不可用，请检查路径。") from e
    raise ValueError("没有可恢复的视频任务")

def machine():
    def call(*argv):return sp.check_output(argv,encoding="utf8",timeout=2).strip()
    result=dict(ok=True,gpu=os.getenv("STARGATE_GPU","Apple Silicon"))
    total=int(os.environ.get("STARGATE_RAM",0))
    try:
        raw=call("/usr/bin/vm_stat")
        size=int(re.search(r'page size of (\d+)',raw)[1])
        mem={k:int(n)*size for k,n in re.findall(r"^([^:]+):\s+(\d+)",raw,re.M)}
        used=sum(mem.get(x,0) for x in ("Pages active","Pages wired down","Pages occupied by compressor"))
        if total>0:result.update(ram_total=total,ram_used=min(total,used))
    except (OSError,ValueError,TypeError,sp.SubprocessError):pass
    try:
        raw=call("/usr/sbin/sysctl","-n","vm.swapusage")
        match=re.search(r"used =\s*([\d.]+)([KMG])",raw)
        if match:result["swap_used"]=round(float(match[1])*{"K":1024,"M":1024**2,"G":1024**3}[match[2]])
    except (OSError,ValueError,sp.SubprocessError):pass
    try:
        from resource_guard import pressure_level
        result["pressure"]={1:"normal",2:"warn",4:"critical"}.get(pressure_level(),"unknown")
    except (OSError,ImportError):pass
    try:result["disk_free"]=shutil.disk_usage(ROOT).free
    except OSError:pass
    return result

def sample():
    key=time.strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]
    d=HISTORY/key
    d.mkdir()
    sp.run(["ffmpeg","-v","error","-nostdin","-n","-f","lavfi","-i","testsrc2=size=96x64:rate=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","0.25","-pix_fmt","yuv420p","-c:v","libx264","-c:a","aac",d/"video.mp4"],check=True,env=j.g.CLEAN,timeout=10)
    (d/"job.json").write_text('{"mode":"test-pattern"}')
    return submit(dict(params=dict(mode="viggle_2x",source_video=key+".mp4",seed=42)))
def sample_model(kind):
    """One-second Metal checks using only synthetic input, never the user's draft."""
    require(shutil.disk_usage(ROOT).free >= 12 * GIB, "测试至少需要 12 GiB 可用空间")
    params = dict(diagnostic=True, seed=42, steps=4, width=320, height=192,
                  sampler_name="euler", seconds=1, quality="native", lora_strength=1.)
    if kind == "test_int8":
        params.update(mode="t2v", prompt="A yellow leaf floating on a pond with gentle ripples.",
                      lora_name=mp.T4)
        return submit(dict(model=j.FL_INT8, params=params))
    require(kind=="test_ref_turbo" and j.REF_TURBO in j.catalog()[3], "找不到 Ref2V Turbo 4 步权重")
    image=UPLOADS/(uuid.uuid4().hex+".png")
    try:
        j.g.ff("-f","lavfi","-i","testsrc2=size=320x192:rate=1","-frames:v","1",image)
        params.update(mode="ref2v", refs=dict(images=[image.name],videos=[],audios=[]),
                      prompt="The colored shapes in <Picture 1> move gently to the right.",
                      lora_name=j.REF_TURBO)
        return submit(dict(model=j.REF, params=params))
    except Exception:
        image.unlink(missing_ok=True)
        raise

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def headers_out(self,kind,size,status=200,more=None):
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(size))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; connect-src 'self'; media-src 'self' blob: data:; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        for k,v in (more or {}).items():self.send_header(k,v)
        self.end_headers()
    def send_body(self,b,kind="application/json",status=200):
        self.headers_out(kind,len(b),status)
        if self.command!="HEAD":self.wfile.write(b)
    def stream(self,path,kind="video/mp4"):
        size=os.stat(path).st_size
        more={"Accept-Ranges":"bytes"}
        a,b,status=0,size-1,200
        if "Range" in self.headers:
            m=re.fullmatch(r"bytes=(\d*)-(\d*)",self.headers["Range"])
            if not m or not any(m.groups()):return self.headers_out('video/mp4',0,416,{'Content-Range':f'bytes */{size}'})
            if m[1]:a=int(m[1]);b=min(b,int(m[2] or b))
            else:a=max(0,size-int(m[2]))
            if a>b:return self.headers_out('video/mp4',0,416,{'Content-Range':f'bytes */{size}'})
            more["Content-Range"]=f"bytes {a}-{b}/{size}"
            status=206
        with open(path,"rb") as f:
            self.headers_out(kind,b-a+1,status,more)
            if self.command=="HEAD":return
            f.seek(a)
            while f.tell()<=b:
                data=f.read(min(256<<10,b+1-f.tell()))
                if not data:break
                self.wfile.write(data)
    def api(self,key,params):
        if self.command=="POST":
            size=int(self.headers.get("Content-Length","0"))
            if key=="inspiration":
                require(self.headers.get_content_type()=="application/json" and 0<size<=inspiration.LIMIT+4096,
                        "灵感库请求格式无效或超过 8 MiB")
                return inspiration.save(RT/"ui",json.loads(self.rfile.read(size)),j.media)
            if key=="relay-import":
                require(PICKER_KEY and secrets.compare_digest(self.headers.get("X-Stargate-Picker",""),PICKER_KEY)
                        and 0<size<=16384,"请选择外部视频")
                return relay_files.register(json.loads(self.rfile.read(size))["source"],assets)
            if key=="upload":
                group=params.get("group",[""])[0]
                return assets.receive(self.rfile,size,params.get("ext",[""])[0],
                                      params.get("name",[""])[0],int(group) if group else None)
            if key in ("storyboard-bundle-preview","storyboard-bundle-import"):
                import storyboard_bundle
                require(self.headers.get_content_type()=="application/zip","请选择 ZIP 分镜包")
                require(not params if key.endswith("preview") else set(params)=={"digest"} and len(params["digest"])==1,"分镜包核对参数无效")
                return storyboard_bundle.receive(self.rfile,size,assets,params["digest"][0] if key.endswith("import") else None)
            if key=="director-series":
                import director_series
                require(self.headers.get_content_type()=="application/json" and 0<size<=director_series.LIMIT,"长剧项目数据无效或过大")
                return director_series.command(RT,json.loads(self.rfile.read(size)))
            if key=="storyboard-batch":
                require(self.headers.get_content_type()=="application/json" and 0<size<=storyboard_queue.LIMIT,"分镜请求格式无效或过大")
                return storyboard_queue.command(sys.modules[__name__],json.loads(self.rfile.read(size)))
            limit=12288 if key=="glimmer" else 1024 if key in ("generate","takes","video-plan") else 512 if key in ("assistant","cloud/prepare") else 128
            require(0<=size<limit*1024,"请求过大")
            if key in ("sheet-recovery/manual-finish","sheet-recovery/manual-profile"):
                require(self.headers.get_content_type()=="application/json" and 0<size<=512,"人工核对请求无效")
                import sheet_recovery
                body=json.loads(self.rfile.read(size))
                require(isinstance(body,dict) and body.get("confirmed") is True,"请人工核对并确认完整单人视角")
                if key=="sheet-recovery/manual-profile":
                    return sheet_recovery.manual_profile(body.get("job"),body.get("candidate"),body["confirmed"])
                return sheet_recovery.manual_finish(body.get("job"),body.get("candidate"),body["confirmed"])
            if key=="sheet-recovery/discard":
                require(self.headers.get_content_type()=="application/json" and 0<size<=256,"设定图恢复请求无效")
                import sheet_recovery
                body=json.loads(self.rfile.read(size))
                require(isinstance(body,dict) and body.get("confirmed") is True,"请确认移除当前任务的恢复分栏")
                return sheet_recovery.discard(body.get("job"))
            if key=="tasks":
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                return batch_jobs.command(sys.modules[__name__],json.loads(self.rfile.read(size)))
            if key=="video-plan":
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                return j.video_plan(json.loads(self.rfile.read(size)))
            if key in ("materials/trash-plan","materials/trash"):
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                return trash_assets(json.loads(self.rfile.read(size)),confirmed=key=="materials/trash")
            if key in ("materials","last-frame"):
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                payload=json.loads(self.rfile.read(size))
                if key=="materials":return assets.change(payload)
                name=payload["name"]
                with work_hold.editing(HISTORY,payload):
                    video=j.video_file(name)
                    require(name[:-4] not in active(),"作品仍在生成，请稍后再试")
                    return assets.last_frame(video,name[:-4]+" · 尾帧.png")
            if key=="reference-face":
                require(self.headers.get_content_type()=="application/json" and 0<size<1024,"请检查人脸增强参数")
                import reference_face
                return reference_face.preview(json.loads(self.rfile.read(size)),j.media)
            if key=="optional-weights":
                require(self.headers.get_content_type()=="application/json" and size<256,"下载请求无效")
                return optional_weights.control(json.loads(self.rfile.read(size)).get("action"))
            if key in ("model-scan","storyboard","finish","skills","assistant","refmods","templates","glimmer"):
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                body=json.loads(self.rfile.read(size))
                require(isinstance(body,dict),"请求格式无效")
                if key=="templates":
                    with guard:return templates(body)
                if key=="refmods":
                    with guard:
                        require(body.get("action")!="extract" or not glimmer.local_busy(),"请先等待或停止本机 AI 助手")
                        return refmods.handle(body,j.media,active)
                if key=="glimmer":
                    if body.get("action")=="check":return glimmer.handle(body,False)
                    if body.get("action") in ("settings","save","forget","test","director-settings"):
                        return glimmer.settings(body)
                    with guard:
                        occupied=refmods.busy() or any(not tasks[k].get("cloud") for k in set(active()) | set(running))
                        return glimmer.handle(body,occupied)
                if key=="skills":
                    import creative
                    return creative.handle(body,RT)
                if key=="assistant":return mcp_local.panel(body,sys.modules[__name__])
                if key=="model-scan":return model_scan.scan(body)
                with work_hold.editing(HISTORY,body):
                    if key=="storyboard":return storyboard.handle(body, assets)
                    return finishing.handle(body, assets)
            if key=="cache":
                require(self.headers.get_content_type()=="application/json" and 0<size<512,"缓存请求无效")
                import scale
                body=json.loads(self.rfile.read(size))
                with guard:
                    require(isinstance(body,dict),"缓存请求无效")
                    if body:
                        require(not active() and not running,"请等待队列完成后再处理缓存")
                        with j.g.model_lock():return scale.manage_cache(body)
                    return scale.manage_cache({})
            if key=="model-paths":
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                data=json.loads(self.rfile.read(size))
                with guard:
                    require(not running and not active(),"有任务运行或排队，完成后再保存路径。")
                    cfg=mp.save(data["paths"])
                    note("已更新模型路径")
                    return dict(items=mp.describe(cfg))
            if key=="history/trash":
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                return trash_work(json.loads(self.rfile.read(size))["name"])
            if key=="duration":
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                return duration.plan(json.loads(self.rfile.read(size)),j.media)
            if key in ("cloud/prepare","cloud/confirm","cloud/discard","cloud/usage","cloud/deepinfra","cloud/switch","cloud/ssh-probe","cloud/ltx25-access","cloud/release","cloud/web","cloud/web-probe","cloud/public-check","cloud/forget-public"):
                require(self.headers.get_content_type()=="application/json","请求格式无效")
                body=json.loads(self.rfile.read(size))
                require(isinstance(body,dict),"云端请求无效")
                if key=="cloud/usage":return cloud.check_colab()
                if key=="cloud/forget-public":return forget_public(body)
                if key=="cloud/public-check":return cloud.check_project(body)
                if key=="cloud/web-probe":return cloud.probe_web_runtime(body)
                if key=="cloud/web":
                    require(not body,"网页会话查询无效")
                    return cloud.web_query("list")
                if key=="cloud/release":return release_colab(body)
                if key=="cloud/ltx25-access":
                    import ssh_node
                    return ssh_node.ltx25_access(body)
                if key=="cloud/ssh-probe":
                    import ssh_node
                    return ssh_node.probe(body)
                if key=="cloud/deepinfra":
                    import deepinfra
                    return deepinfra.check()
                if key=="cloud/switch":
                    with guard:
                        require(not active() and not running,"请等队列清空后切换账号")
                        if body.get("provider")!="deepinfra":
                            require(not releasing_colab and not colab_lease.read(),"请先手动释放 Colab 环境再切换账号")
                    return dict(ok=True)
                if key=="cloud/prepare":return cloud.prepare(body,j.media)
                ticket=body.get("ticket")
                require(isinstance(ticket,str) and set(body)=={"ticket"},"云端确认无效")
                if key=="cloud/discard":
                    cloud.consume(ticket)
                    return dict(ok=True)
                return submit(None,ticket=ticket)
            if key in ("generate","takes"):
                body=json.loads(self.rfile.read(size))
                require(isinstance(body,dict) and "take_edit" not in body and "take_import" not in body,"镜头操作无效")
                if key=="takes":
                    require(self.headers.get_content_type()=="application/json","请求格式无效")
                    if body.get("action")=="rename":
                        with guard:return takes.rename(body)
                    body=takes.request(body)
                return submit(body)
            if key.startswith("cancel/"):
                with guard:
                    job=key[7:]
                    return dict(ok=cancel(job),pending=job in running)
            if key=="clear_vram":return release_memory()
            if key=="test_relay":return sample()
            if key=="test_viggle":return submit(dict(params=dict(mode="test_viggle",seed=42)))
            if key in ("test_int8","test_ref_turbo"):
                return sample_model(key)
            if key=="test_metal":
                cfg=mp.read()
                model=mp.custom_id("fl2va",cfg["fl2va"]) if "fl2va" in cfg else j.FL
                adapter=None if cfg.get("fl2va",{}).get("flash") else j.PI4
                return submit(dict(model=model,params=dict(mode="t2v",diagnostic=True,prompt="Morning sun shines through golden ginkgo leaves. A gentle breeze moves the leaves. Soft rustling sounds.",width=672,height=384,seconds=1,length=39,steps=4,sampler_name="euler",lora_name=adapter,lora_strength=1.,seed=42,quality="native")))
        else:
            if key=="tasks":return batch_jobs.listing(sys.modules[__name__])
            if key=="cloud":return dict(cloud.status(),colab_busy=colab_busy(),colab_failed=failed_colab_allocation())
            if key=="model-paths":
                try:return dict(items=mp.describe(mp.read()))
                except ValueError as e:return dict(items=mp.describe({}),error=str(e))
            if key=="health":return dict(colab_runtime=colab_lease.public(),colab_busy=colab_busy(),colab_failed=failed_colab_allocation(),comfy_connected=j.g.BIN.is_file() and (j.BASE/"tokenizer").exists(),active=[k for k in active() if not tasks[k].get("image")])
            if key=="inspiration":return inspiration.load(RT/"ui")
            if key=="materials":return assets.list()
            if key=="optional-weights":return optional_weights.status()
            if key=="magi2-status":
                import magi
                return magi.status()
            if key=="templates":return templates()
            if key=="last-video":return latest_video()
            if key=="images":
                with guard:current=next((k for k in active() if tasks[k].get("image")),None)
                config=mp.describe(mp.read())
                import local_extras
                return dict(items=im.gallery(),ideogram=local_extras.image_info(),moss=config.get("moss"),model=config["image"],h3=config.get("h3image"),
                            active=current,unfinished=None if current else im.unfinished(),
                            recoverable=None if current else im.recovery_available())
            if key=="system":return machine()
            if key=="history":return history()
            if key.startswith("asset-cover/"):
                return materials.asset_cover(j.media(key[len("asset-cover/"):]))
            if key.startswith("still-cover/"):
                return materials.image_cover(im.image_file(key[len("still-cover/"):]))
            if key.startswith("history/cover/"):
                return materials.video_cover(j.video_file(key[len("history/cover/"):]))
            if key in ("models","loras","text_encoders","vae","catalog"):
                catalog=j.catalog_ui(remote=True) if params.get("colab")==["1"] else j.catalog_ui()
                result=catalog.copy() if key=="catalog" else {key:catalog[key]}
                if key in ("models","catalog"):result.update(paths=mp.describe(mp.read()),encoder_paths=catalog.get("encoder_paths",{}))
                return result
            if key=="log-focus":return log_focus()
            if key=="logs":
                with guard:return dict(exists=True,lines=list(logs)[-300:])
            if key.startswith("job/"):
                return job_status(key[4:])
        raise FileNotFoundError
    def route(self):
        try:
            self.connection.settimeout(60)
            parsed=urlsplit(self.path)
            host=f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host")!=host or not parsed.path.startswith(prefix):raise FileNotFoundError
            if self.command=='POST' and self.headers.get("Origin")!="http://"+host:raise FileNotFoundError
            key=unquote(parsed.path[len(prefix):]) or "index.html"
            if key.startswith("api/preview/") and self.command!="POST":
                k=key[len("api/preview/"):]
                if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",k):raise FileNotFoundError
                with guard:
                    if not tasks.get(k,{}).get("live_preview"):raise FileNotFoundError
                return self.stream(j.location("preview.jpg",HISTORY/k),"image/jpeg")
            if key.startswith("api/asset/") and self.command!="POST":
                p=Path(j.media(key[len("api/asset/"):]))
                return self.stream(p,materials.content_type(p.name))
            if key.startswith("api/sheet-recovery/") and self.command!="POST":
                import sheet_recovery
                parts=key[len("api/sheet-recovery/"):].split("/")
                if len(parts)!=2 or not sheet_recovery.JOB.fullmatch(parts[0]):raise FileNotFoundError
                with work_hold.hold(HISTORY/parts[0]):
                    return self.stream(sheet_recovery.image_path(*parts),"image/png")
            if key.startswith("api/still/") and self.command!="POST":
                return self.stream(im.image_file(key[len("api/still/"):]),"image/png")
            if key.startswith("api/output/") and self.command!="POST":return self.stream(j.video_file(key[11:]))
            if key.startswith("api/"):
                # All normal mutations can proceed together, but not while a
                # confirmed media removal holds exclusive access. Cancellation
                # remains available; it cannot create a media reference.
                if self.command=="POST" and key not in ("api/materials/trash-plan","api/materials/trash","api/clear_vram","api/storyboard-batch") and not key.startswith("api/cancel/"):
                    with asset_trash.access(RT):data=self.api(key[4:],parse_qs(parsed.query))
                else:data=self.api(key[4:],parse_qs(parsed.query))
                return self.send_body(json.dumps(data,ensure_ascii=False).encode())
            if self.command=="POST":raise FileNotFoundError
            self.send_body(page(key),mimetypes.guess_type(key)[0] or "application/octet-stream")
        except (BrokenPipeError,ConnectionResetError,TimeoutError):pass
        except FileNotFoundError:self.send_body(b'Not found',"text/plain",404)
        except Exception as e:
            note(str(e))
            self.send_body(str(e).encode(),"text/plain; charset=utf-8",400)
    do_GET=do_POST=do_HEAD=route
def main():
    global asset_session
    for d in (HISTORY,UPLOADS,mp.WEIGHTS):d.mkdir(exist_ok=True,parents=True)
    asset_session=asset_trash.SessionLease(RT)
    import ssh_node
    private_profiles=ssh_node.session_profiles()
    page("index.html")
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    parent=os.getppid()
    def stop(*args):
        for k in active():cancel(k)
        raise SystemExit()
    signal.signal(signal.SIGTERM,stop)
    threading.Thread(target=worker,daemon=True).start()
    http.timeout=.6
    print(f"http://127.0.0.1:{http.server_port}{prefix}",flush=True)
    try:
        while os.getppid()==parent:http.handle_request()
    finally:
        glimmer.stop()
        refmods.stop()
        mcp_local.shutdown()
        http.server_close()
        for k in active():cancel(k)
        for k,p in list(running.items()):
            try:p.wait(timeout=195 if tasks.get(k,{}).get("cloud") else 5)
            except sp.TimeoutExpired:pass
        with guard:queue_renderer.close()
        if asset_session:asset_session.close();asset_session=None
        ssh_node.close_session_profiles(private_profiles)
if __name__=="__main__":main()
