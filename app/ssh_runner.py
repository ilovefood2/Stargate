"""Sent as a fixed command to a user-selected DeepInfra Linux node.

No remote service, open port or global pip install. One SSH exec channel
carries a bounded job, progress events, then a length-delimited result.
"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import tempfile
import threading
import time
import zipfile

LIMIT = 16 << 30
BLOCK = 1 << 20
SCRIPTS = {"worker.py","cuda_workbench.py","cuda_media.py","cuda_weights.py",
           "cuda_optim.py","cuda_reuse.py","encoder_merge.py"}


class Stop(Exception):
    pass


def send(line):
    print(line, flush=True)


def inventory():
    if sys.platform != "linux" or platform.machine() not in ("x86_64","amd64"):
        raise Stop("linux")
    if sys.version_info < (3,10) or not hasattr(tarfile,"data_filter"):
        raise Stop("python")
    try:
        import venv, ensurepip
    except ImportError:
        raise Stop("venv") from None
    try:
        rows=sp.check_output(["nvidia-smi","--query-gpu=index,name,uuid,memory.total,memory.free,driver_version",
                              "--format=csv,noheader,nounits"],stderr=sp.DEVNULL,text=True,timeout=10)
    except (OSError,sp.SubprocessError):
        raise Stop("driver") from None
    cards=[]
    for line in rows.splitlines():
        idx,name,uuid,total,free,driver=(v.strip() for v in line.split(","))
        match=re.search(r"\b(H200|H100|B200|B300|A100)\b",name)
        if not match or not re.fullmatch(r"GPU-[a-fA-F0-9-]{36}",uuid):continue
        cards.append(dict(index=int(idx),gpu=match[1],uuid=uuid,total=int(total),free=int(free),
                          driver=int(driver.split(".")[0])))
    if not cards:raise Stop("gpu")
    return dict(cards=cards,python=platform.python_version(),disk=shutil.disk_usage(Path.home()).free)


def private_dir(path):
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.is_symlink() or path.stat().st_uid!=os.getuid() or path.stat().st_mode & 0o077:
        raise Stop("directory")
    return path


def read_request():
    request=json.loads(sys.stdin.buffer.readline(2048))
    if not (0<request["size"]<=LIMIT and 300<=request["seconds"]<=7200 and
            re.fullmatch("[a-f0-9]{64}",request["digest"]) and type(request["cache"]) is bool):
        raise Stop("header")
    return request


def receive_job(req,work):
    source=work/"packet.zip"
    left=req["size"]
    sha=hashlib.sha256()
    with source.open("xb") as dst:
        while left:
            chunk=sys.stdin.buffer.read(min(BLOCK,left))
            if not chunk:raise Stop("disconnect")
            sha.update(chunk)
            dst.write(chunk)
            left-=len(chunk)
    if sha.hexdigest()!=req["digest"]:raise Stop("checksum")
    names=set()
    with zipfile.ZipFile(source) as z:
        for entry in z.infolist():
            name=entry.filename
            if (entry.compress_type!=zipfile.ZIP_STORED or name in names or
                not (name in SCRIPTS or name=="job.json" or
                     re.fullmatch(r"input\d+\.(png|mp4|wav|latent)",name))):
                raise Stop("packet")
            names.add(name)
            with z.open(entry) as src,(work/name).open("xb") as dst:
                shutil.copyfileobj(src,dst,BLOCK)
    if not SCRIPTS.issubset(names) or "job.json" not in names:raise Stop("packet")
    source.unlink()
    job=json.loads((work/"job.json").read_text())
    if job.get("schema")!=2 or job.get("gpu")!=req["gpu"]:raise Stop("packet")
    return job


def monitor(abort):
    # EOF, a cancel byte, or missing replies to our heartbeat stop this job.
    while not abort.is_set():
        try:
            ready=select.select([0],[],[],45)[0]
            if ready and os.read(0,1)==b"+":continue
        except OSError:pass
        abort.set()


def terminate(proc):
    if proc.poll() is not None:return
    with contextlib.suppress(ProcessLookupError):os.killpg(proc.pid,signal.SIGTERM)
    try:proc.wait(timeout=8)
    except sp.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):os.killpg(proc.pid,signal.SIGKILL)
        proc.wait(timeout=5)


def launch(args,work,env,abort,phase):
    if abort.is_set():raise Stop("disconnect")
    send("SG_STAGE "+phase)
    proc=sp.Popen(args,cwd=work,env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,
                  stderr=sp.STDOUT,start_new_session=True)
    heartbeat=time.monotonic()
    pending=b""
    try:
        while True:
            if abort.is_set():raise Stop("disconnect")
            if time.monotonic()-heartbeat>=8:
                send("SG_PING")
                heartbeat=time.monotonic()
            if not select.select([proc.stdout],[],[],.5)[0]:continue
            data=os.read(proc.stdout.fileno(),65536)
            if not data:break
            lines=(pending+data).replace(b"\r",b"\n").split(b"\n")
            pending=lines.pop()[-65536:]
            for line in lines:
                if re.fullmatch(rb"SG_STAGE [A-Za-z0-9 /_.-]{1,80}|SG_PREVIEW [A-Za-z0-9+/=]{40,65536}",line):
                    send(line.decode("ascii"))
        if proc.wait(timeout=10):raise Stop(phase)
    finally:
        terminate(proc)
        proc.stdout.close()


def render(req,job,work,storage,card):
    abort=threading.Event()
    threading.Thread(target=monitor,args=(abort,),daemon=True).start()
    weights=job["weights"]
    flavor="qwen" if "qwen" in weights else "swift" if "swift" in weights else "h3"
    cuda="cu130" if card["driver"]>=580 else "cu128"
    envdir=storage/f"{flavor}-py{sys.version_info.major}{sys.version_info.minor}-{cuda}-291"
    py=envdir/"bin/python"
    marker=envdir/".torch-ready"
    # Only libraries and verified weights can persist. Put runtime caches,
    # model intermediates and all private inputs under this temporary folder.
    env={k:v for k,v in os.environ.items() if k in ("PATH","LD_LIBRARY_PATH","LANG","LC_ALL","CUDA_HOME")}
    env.update(HOME=str(work),TMPDIR=str(work),XDG_CACHE_HOME=str(work/".cache"),
               CUDA_VISIBLE_DEVICES=card["uuid"],SG_GPU_UUID=card["uuid"],
               SG_MODEL_DIR=str(private_dir(storage/"models")),PIP_NO_INPUT="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1",HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    def run(command,phase):launch(command,work,env,abort,phase)
    if not (py.is_file() and marker.is_file()):
        run([sys.executable,"-I","-m","venv",str(envdir)],"venv")
        run([str(py),"-I","-m","pip","install","--no-cache-dir","--quiet","torch==2.9.1",
             "torchvision==0.24.1","--index-url","https://download.pytorch.org/whl/"+cuda],"torch")
        marker.touch()
    env["PATH"]=str(py.parent)+":"+env.get("PATH","/usr/bin:/bin")
    run([str(py),"-Iu","worker.py"],"inference")


def send_result(work):
    path=work/"result.zip"
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=LIMIT:
        raise Stop("output")
    sha=hashlib.sha256()
    with path.open("rb") as src:
        while chunk:=src.read(BLOCK):sha.update(chunk)
        send(f"SG_RESULT {src.tell()} {sha.hexdigest()}")
        src.seek(0)
        shutil.copyfileobj(src,sys.stdout.buffer,BLOCK)
        sys.stdout.buffer.flush()


def serve():
    os.umask(0o077)
    req=read_request()
    def stop(*_):raise Stop("timeout")
    signal.signal(signal.SIGALRM,stop)
    signal.signal(signal.SIGHUP,stop)
    signal.signal(signal.SIGTERM,stop)
    signal.alarm(req["seconds"])
    info=inventory()
    card=next((x for x in info["cards"] if x["uuid"]==req["uuid"] and x["index"]==req["index"]
               and x["gpu"]==req["gpu"]),None)
    if not card:raise Stop("changed")
    if card["driver"]<525:raise Stop("driver")
    root=private_dir(Path.home()/".cache"/"stargate-ssh-v1")
    # Cache writes and environment setup are serialized for this Linux account.
    with (root/"render.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Stop("busy") from None
        with tempfile.TemporaryDirectory(prefix="job-",dir=root) as tmp:
            work=Path(tmp)
            storage=root if req["cache"] else work
            if shutil.disk_usage(root).free<req["size"]*2+(5<<30):raise Stop("disk")
            send("SG_READY")
            job=receive_job(req,work)
            render(req,job,work,storage,card)
            send_result(work)
    signal.alarm(0)
    send("SG_DONE")


if __name__=="__main__":
    try:
        if sys.argv[1]=="probe":send("SG_INFO "+json.dumps(inventory(),separators=(",",":")))
        elif sys.argv[1]=="render":serve()
        else:raise Stop("header")
    except Stop as exc:
        send("SG_ERROR "+str(exc))
        raise SystemExit(1)
    except Exception:
        send("SG_ERROR runner")
        raise SystemExit(1)
