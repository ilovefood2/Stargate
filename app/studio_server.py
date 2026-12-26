"""Loopback-only, single-session job server, no generic filesystem endpoints."""
import sys,os,threading,queue,uuid,shutil,subprocess as sp,time,signal,json,collections,secrets,re,mimetypes,traceback
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlsplit,unquote,parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parent))
if __name__=="__main__":os.chdir(sys.argv[1])
import jobs as j
import model_paths as mp
import image_models as im
import duration
from jobs import ROOT,RT,UPLOADS,HISTORY,require,GIB
from webui import page
os.umask(0o077)
prefix="/"+secrets.token_urlsafe(32)+"/"
guard=threading.RLock()
logs=collections.deque(maxlen=500)
tasks={}
waiting=queue.Queue()
running={}
source_of={}
def active():
    with guard:return [k for k,t in tasks.items() if t["status"] in ("queued","running")]
def note(line):
    with guard:logs.append(time.strftime("%H:%M:%S ")+line[:650]+"\n")
def cancel(k):
    with guard:
        t=tasks.get(k)
        if not t or t["status"] not in ("queued","running"):return
        t.update(status="cancelled",error="已取消")
        proc=running.get(k)
        if proc and proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            def force():
                if proc.poll() is None:
                    try:os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            timer=threading.Timer(4,force)
            timer.daemon=True
            timer.start()
def submit(body):
    # Do not hold the queue lock while the local planner reads a clip or runs.
    timing=duration.apply(body["params"],j.media)
    with guard:
        spec=j.resolve(body)
        require(spec["backend"]!="mps" or j.PY.is_file(),"没有找到 PyTorch 环境")
        require(len(active())<8,"队列已满")
        image=spec["backend"]=="mlx"
        if image:require(not any(tasks[k].get("image") for k in active()),"已有图片任务，请等待完成")
        k=time.strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]
        dest=HISTORY/k
        dest.mkdir()
        settings=dict(body["params"],model=body.get("model",""),backend=spec["backend"])
        if image:settings.update(image_label=im.label(Path(spec["model"])),image_path=spec["model"])
        if spec.get("clip"):settings["encoder_path"]=spec["clip"]
        (dest/"job.json").write_text(json.dumps(settings,ensure_ascii=False,indent=2))
        tasks[k]=dict(image=image,status="queued",note="排队中",progress=0)
        if spec["mode"]=="viggle_2x":source_of[k]=body["params"]["source_video"]
        waiting.put((k,body))
        note(k+" · "+spec["mode"]+" · "+spec["backend"])
        return dict(job_id=k,duration_plan=timing)
def worker():
    while True:
        k,body=waiting.get()
        t=tasks[k]
        dest=HISTORY/k
        try:
            with guard:
                if t['status']=="cancelled":continue
                t.update(status="running",note="启动中")
                proc=sp.Popen([sys.executable,"-ISBu",j.__file__,dest],cwd=ROOT,env=j.g.CLEAN,start_new_session=True,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.STDOUT,encoding="utf8",errors="replace")
                running[k]=proc
            with proc,(dest/"render.log").open("a",encoding="utf8") as log:
                proc.stdin.write(json.dumps(body))
                proc.stdin.close()
                last=""
                for line in proc.stdout:
                    line=line.strip()
                    if t.get("image"):
                        progress=re.search(r"(\d+)%.*?\|\s*(\d+)/(\d+)\s*\[",line)
                        if progress:
                            line="PROGRESS 图片采样 "+progress[2]+"/"+progress[3]
                    if not line or "it/s]" in line or "s/block]" in line:continue
                    print(line,file=log,flush=True)
                    m=re.match(r'PROGRESS (.+) (\d+)/(\d+)',line)
                    with guard:
                        if m and int(m[3])>0:t.update(note=m[1],progress=min(99,round(100*int(m[2])/int(m[3]))))
                        else:
                            if line.startswith(("STAGE ","Metal ·","PLAN ","Apple backend")):t.update(note=line.removeprefix('STAGE ')[:88])
                            last=line
                            note(line)
            with guard:
                if t['status']=="cancelled":
                    (dest/".cancelled").touch(exist_ok=True)
                    continue
                output="image.png" if t["image"] else "video.mp4"
                if proc.returncode or not (dest/output).is_file():raise ValueError(last or f"Worker exit {proc.returncode}")
                result=dict(image=k+".png") if t["image"] else dict(videos=[dict(filename=k+".mp4")])
                t.update(status="done",progress=100,result=result)
        except Exception as e:
            with guard:
                note(str(e))
                if t["status"]!="cancelled":
                    t.update(status="error",error=str(e)[:400])
                    # Handle failures before the worker can emit an ERROR line.
                    try:
                        with (dest/"render.log").open("a",encoding="utf8") as log:
                            print("ERROR 任务失败 · "+str(e).removeprefix("ERROR ")[:400],file=log)
                    except OSError:pass
        finally:
            with guard:
                running.pop(k,None)
                source_of.pop(k,None)
            waiting.task_done()

def release_memory():
    # The MPS worker owns its own buffers. Only trim this service's allocator here.
    import ctypes, gc
    pending=False
    with guard:
        busy=bool(running)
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
        job=HISTORY/key/"job.json"
        require(job.is_file() and not job.is_symlink(),"作品缺少有效任务记录。")
        meta=json.loads(job.read_text())
        require(isinstance(meta,dict) and meta.get("mode")!="test-pattern","该项目不在作品库中。")
        helper=j.g.BIN.with_name("StargateTrash")
        require(helper.is_file(),"找不到废纸篓组件，请重新构建应用。")
        result=sp.run([helper,key],cwd=HISTORY,stdin=sp.DEVNULL,capture_output=True,text=True,env=j.g.CLEAN)
        require(result.returncode==0,result.stderr.strip()[:160] or "移到废纸篓失败。")
        note(key+" · 已移到废纸篓")
        return dict(ok=True)
def history():
    items=[]
    allowed=j.catalog()[0]
    for path in sorted(HISTORY.glob("*/video.mp4"),reverse=True):
        name=path.parent.name+".mp4"
        try:
            j.video_file(name)
            data=json.loads((path.parent/"job.json").read_text())
            if data.get("mode")=="test-pattern":continue
            if not isinstance(data,dict) or data.get("model") not in allowed:data={"mode":data.get("mode","")} if isinstance(data,dict) else {}
            items.append(dict(name=name,settings=data))
        except Exception:continue
    return dict(items=items)
def latest_video():
    for record in sorted(HISTORY.glob("*/job.json"),reverse=True):
        if record.is_symlink() or record.parent.is_symlink():continue
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}",record.parent.name):continue
        try:
            job=im.json_file(record)
            if job.get("diagnostic") or job.get("mode") not in ("t2v","ref2v","i2v","flf2v"):continue
            if not isinstance(job.get("prompt"),str):continue
            j.resolve(dict(model=job["model"],params=job.copy()))
            return job
        except (KeyError,AttributeError,OSError,TypeError,ValueError) as e:
            raise ValueError("最近一次任务的模型或素材不可用，请检查路径。") from e
    raise ValueError("没有可恢复的视频任务")

def machine():
    def call(*argv):return sp.check_output(argv,encoding="utf8").strip()
    total=int(os.environ.get("STARGATE_RAM",0))
    try:raw=call("/usr/bin/vm_stat")
    except Exception:return dict(ok=True,gpu=os.getenv("STARGATE_GPU","Apple Silicon"))
    size=int(re.search(r'page size of (\d+)',raw)[1])
    mem={k:int(n)*size for k,n in re.findall(r"^([^:]+):\s+(\d+)",raw,re.M)}
    used=sum(mem.get(x,0) for x in ("Pages active","Pages wired down","Pages occupied by compressor"))
    return dict(ok=True,gpu=os.getenv("STARGATE_GPU","Apple Silicon"),ram_total=total,ram_used=used)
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
            if key=="upload":
                ext=params.get("ext",[""])[0]
                require(ext in "jpg jpeg heic png bmp tiff webp gif mp4 m4v mov avi webm mkv mp3 flac ogg wav aac m4a aiff".split(),"不支持的媒体类型")
                require(0<size<=2*GIB,"文件为空或超过 2 GiB")
                j.g.room(UPLOADS,size+4*GIB)
                name=uuid.uuid4().hex+"."+ext
                with (UPLOADS/name).open("xb") as f:
                    while size:
                        buf=self.rfile.read(min(1<<20,size))
                        require(buf,"素材传输中断")
                        size-=len(buf)
                        f.write(buf)
                return dict(path=name)
            require(0<=size<128*1024,"请求过大")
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
            if key=="generate":return submit(json.loads(self.rfile.read(size)))
            if key.startswith("cancel/"):cancel(key[7:]);return dict(ok=True)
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
            if key=="model-paths":
                try:return dict(items=mp.describe(mp.read()))
                except ValueError as e:return dict(items=mp.describe({}),error=str(e))
            if key=="health":return dict(comfy_connected=j.g.BIN.is_file() and (j.BASE/"tokenizer").exists(),active=[k for k in active() if not tasks[k].get("image")])
            if key=="last-video":return latest_video()
            if key=="images":
                return dict(items=im.gallery(),model=mp.describe(mp.read())["image"],
                            active=next((k for k in active() if tasks[k].get("image")),None))
            if key=="system":return machine()
            if key=="history":return history()
            if key in ("models","loras","text_encoders","vae"):
                result={key:j.catalog_ui()[key]}
                if key=="models":result["paths"]=mp.describe(mp.read())
                return result
            if key=="logs":
                with guard:return dict(exists=True,lines=list(logs)[-300:])
            if key.startswith("job/"):
                with guard:return tasks.get(key[4:],dict(status="error",error="任务不存在")).copy()
        raise FileNotFoundError
    def route(self):
        try:
            self.connection.settimeout(60)
            parsed=urlsplit(self.path)
            host=f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host")!=host or not parsed.path.startswith(prefix):raise FileNotFoundError
            if self.command=='POST' and self.headers.get("Origin")!="http://"+host:raise FileNotFoundError
            key=unquote(parsed.path[len(prefix):]) or "index.html"
            if key.startswith("api/asset/") and self.command!="POST":
                p=Path(j.media(key[len("api/asset/"):]))
                kind=mimetypes.guess_type(p.name)[0]
                require(kind in ("image/jpeg","image/png","image/webp","image/heic","image/heif","image/gif","image/bmp","image/tiff","video/mp4","video/quicktime","video/webm"),"素材无法预览")
                return self.stream(p,kind)
            if key.startswith("api/still/") and self.command!="POST":
                return self.stream(im.image_file(key[len("api/still/"):]),"image/png")
            if key.startswith("api/output/") and self.command!="POST":return self.stream(j.video_file(key[11:]))
            if key.startswith("api/"):
                data=self.api(key[4:],parse_qs(parsed.query))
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
    for d in (HISTORY,UPLOADS,mp.WEIGHTS):d.mkdir(exist_ok=True,parents=True)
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
        http.server_close()
        for k in active():cancel(k)
        for p in list(running.values()):
            try:p.wait(timeout=5)
            except sp.TimeoutExpired:pass
if __name__=="__main__":main()
