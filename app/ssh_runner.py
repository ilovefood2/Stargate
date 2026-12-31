"""Sent as a fixed command to a user-selected Linux GPU node.

No open network port or global pip install. An optional local engine expires after 90 seconds idle. One SSH exec channel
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
import socket
import stat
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


def has_venv():
    try:
        import venv, ensurepip
        return True
    except ImportError:
        return False


def inventory():
    if sys.platform != "linux" or platform.machine() not in ("x86_64","amd64"):
        raise Stop("linux")
    if sys.version_info < (3,10) or not hasattr(tarfile,"data_filter"):
        raise Stop("python")
    try:
        rows=sp.check_output(["nvidia-smi","--query-gpu=index,name,uuid,memory.total,memory.free,driver_version",
                              "--format=csv,noheader,nounits"],stderr=sp.DEVNULL,text=True,timeout=10)
    except (OSError,sp.SubprocessError):
        raise Stop("driver") from None
    cards=[]
    for line in rows.splitlines():
        idx,name,uuid,total,free,driver=(v.strip() for v in line.split(","))
        match=re.search(r"\b(H200|H100|B200|B300|A100|L4|L40|L40S|A4000|RTX PRO 6000|3090|4090|5090|A6000)\b",name)
        if not match or not re.fullmatch(r"GPU-[a-fA-F0-9-]{36}",uuid):continue
        cards.append(dict(index=int(idx),gpu=match[1],uuid=uuid,total=int(total),free=int(free),
                          driver=int(driver.split(".")[0])))
    if not cards:raise Stop("gpu")
    return dict(cards=cards,python=platform.python_version(),disk=shutil.disk_usage(Path.home()).free,
                venv=has_venv())


def private_dir(path):
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.is_symlink() or path.stat().st_uid!=os.getuid() or path.stat().st_mode & 0o077:
        raise Stop("directory")
    return path


def read_request():
    request=json.loads(sys.stdin.buffer.readline(2048))
    if not (0<request["size"]<=LIMIT and 300<=request["seconds"]<=7200 and
            re.fullmatch("[a-f0-9]{64}",request["digest"]) and type(request["cache"]) is bool
            and request.get("storage","") in ("","magi","bf16")):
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
                not (name in SCRIPTS or name in ("job.json","tela_worker.py","tela_sm80.py","tela_session.py","state.safetensors","magi_fetch.py","magi_files.json","magi_install.sh") or
                     re.fullmatch(r"input\d+\.(png|mp4|wav|latent)",name))):
                raise Stop("packet")
            names.add(name)
            with z.open(entry) as src,(work/name).open("xb") as dst:
                shutil.copyfileobj(src,dst,BLOCK)
    if not {"worker.py","job.json"}.issubset(names):raise Stop("packet")
    source.unlink()
    job=json.loads((work/"job.json").read_text())
    if job.get("schema")!=2 or job.get("gpu")!=req["gpu"]:raise Stop("packet")
    if job.get("magi2"):
        if (job.get("tela") or len(job.get("parts",[]))!=1 or job.get("weights") or
            not {"magi_fetch.py","magi_files.json","magi_install.sh"}.issubset(names)):raise Stop("packet")
    elif not SCRIPTS.issubset(names):raise Stop("packet")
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
    try:
        proc=sp.Popen(args,cwd=work,env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,
                      stderr=sp.STDOUT,start_new_session=True)
    except OSError:
        raise Stop(phase) from None
    heartbeat=time.monotonic()
    pending=b""
    failure=phase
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
                if phase=="inference":
                    failure=WEIGHT_FAILURES.get(line,failure)
                if phase=="magi_setup":
                    failure=SETUP_FAILURES.get(line,failure)
                if re.fullmatch(rb"SG_STAGE [A-Za-z0-9 /_.-]{1,80}|SG_PREVIEW [A-Za-z0-9+/=]{40,65536}",line):
                    send(line.decode("ascii"))
        status=proc.wait(timeout=10)
        if phase=="magi_fetch" and status==73:raise Stop("magi_space")
        if status:raise Stop(failure)
    finally:
        terminate(proc)
        proc.stdout.close()


# Minimal Ubuntu images may lack ensurepip or the entire venv package.
# Run the one-off download under the same cancellable heartbeat as pip.
# The helper lives inside the temporary job directory, never on the system PATH.
UV_DOWNLOAD=r"""
import hashlib, io, shutil, urllib.request, zipfile
from pathlib import Path
url=("https://files.pythonhosted.org/packages/82/2e/71128f4d8235d7d82560f0c9ab305f26880a2122e4402f464dff7aae14f1/"
     "uv-0.14.0-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl")
with urllib.request.urlopen(url,timeout=45) as src:
    data=src.read(24<<20)
if hashlib.sha256(data).hexdigest()!="db600d1278ae358b79cad74f956e1e147a9d234303dbf67c2749bb9f0446bb66":
    raise ValueError("uv checksum mismatch")
with zipfile.ZipFile(io.BytesIO(data)) as wheel:
    tool=next(name for name in wheel.namelist() if name.endswith(".data/scripts/uv"))
    with wheel.open(tool) as src, Path("sg-uv").open("xb") as out:
        shutil.copyfileobj(src,out)
Path("sg-uv").chmod(0o700)
"""


def create_environment(run,work,envdir):
    private_dir(envdir)
    if has_venv():
        try:
            run([sys.executable,"-I","-m","venv",str(envdir)],"venv")
            run([str(envdir/"bin/python"),"-I","-c","import pip"],"venv")
            return
        except Stop as exc:
            # Some Ubuntu builds import ensurepip but omit the bundled wheels.
            if str(exc)!="venv":raise
    tool=shutil.which("uv")
    if not tool:
        run([sys.executable,"-I","-c",UV_DOWNLOAD],"uv_download")
        tool=str(work/"sg-uv")
    run([tool,"venv","--no-config","--no-python-downloads","--python",sys.executable,
         "--seed","--allow-existing",str(envdir)],"uv_venv")


def retire(root):
    path=root/"native-builds"/"warm.sock"
    if not path.exists():return
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        try:
            client.connect(str(path))
            client.sendall(b"stop\n")
        except (ConnectionRefusedError,FileNotFoundError):
            path.unlink(missing_ok=True)
            return
    for _ in range(100):
        if not path.exists():return
        time.sleep(.1)
    raise Stop("busy")


# A restored GPU can have a newly mounted, empty ephemeral disk. Never use
# a directory on the boot disk, follow a symlink, format a disk, or take over
# an existing data directory. All checks use the mounted block device.
EPHEMERAL = Path("/ephemeral")
STORAGE_FAILURES = ("ephemeral_mount","ephemeral_volume","ephemeral_dir","ephemeral_setup")

def mounted_ephemeral():
    fd=None
    try:
        if not os.path.ismount(EPHEMERAL) or EPHEMERAL.is_symlink():
            raise Stop("ephemeral_mount")
        row=sp.check_output(["/usr/bin/findmnt","-rn","-M",str(EPHEMERAL),
                             "-o","SOURCE,TARGET,FSROOT"],text=True,stderr=sp.DEVNULL,timeout=5).split()
        if len(row)!=3 or row[1:]!=[str(EPHEMERAL),"/"] or not row[0].startswith("/dev/"):
            raise Stop("ephemeral_volume")
        source=row[0]
        device=os.stat(source)
        fd=os.open(EPHEMERAL,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        parent=os.fstat(fd)
        if (not stat.S_ISBLK(device.st_mode) or parent.st_dev!=device.st_rdev or
                parent.st_dev==os.stat("/").st_dev or parent.st_uid not in (0,os.getuid()) or
                parent.st_mode&0o022):
            raise Stop("ephemeral_volume")
        return fd,source,parent.st_dev
    except Stop:
        if fd is not None:os.close(fd)
        raise
    except (OSError,sp.SubprocessError):
        if fd is not None:os.close(fd)
        raise Stop("ephemeral_volume") from None

# The only elevated operation is mkdir of the missing private data
# directory. Recheck the exact mount and open it by fd again inside sudo.
# SUDO_UID/GID are set by sudo; do not trust caller-supplied owner names.
EPHEMERAL_SETUP = r"""
import os,stat,sys,subprocess
source=sys.argv[1];device=int(sys.argv[2])
uid=int(os.environ["SUDO_UID"]);gid=int(os.environ["SUDO_GID"])
p="/ephemeral"
if os.geteuid()!=0 or uid<=0 or not os.path.ismount(p) or os.path.islink(p):
    raise SystemExit(1)
row=subprocess.check_output(["/usr/bin/findmnt","-rn","-M",p,"-o","SOURCE,TARGET,FSROOT"],
                            text=True,stderr=subprocess.DEVNULL,timeout=5).split()
if row!=[source,p,"/"] or not source.startswith("/dev/"):
    raise SystemExit(1)
block=os.stat(source)
fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
try:
    parent=os.fstat(fd)
    if (not stat.S_ISBLK(block.st_mode) or parent.st_dev!=device or parent.st_dev!=block.st_rdev
            or parent.st_dev==os.stat("/").st_dev or parent.st_uid!=0 or parent.st_mode&0o022):
        raise SystemExit(1)
    try:os.mkdir("data",0o700,dir_fd=fd)
    except FileExistsError:raise SystemExit(0) # caller verifies; never change an existing directory
    sub=os.open("data",os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
    try:
        st=os.fstat(sub)
        if st.st_uid!=0 or st.st_dev!=device:raise SystemExit(1)
        os.fchown(sub,uid,gid)
        os.fchmod(sub,0o700)
    finally:os.close(sub)
finally:os.close(fd)
"""

def ephemeral_status(prepare=False):
    fd,source,device=mounted_ephemeral()
    path=EPHEMERAL/"data"
    try:
        def inspect():
            try:st=os.stat("data",dir_fd=fd,follow_symlinks=False)
            except FileNotFoundError:return False
            if (not stat.S_ISDIR(st.st_mode) or st.st_dev!=device or st.st_uid!=os.getuid()
                    or st.st_mode&0o077 or not os.access(path,os.R_OK|os.W_OK|os.X_OK)):
                raise Stop("ephemeral_dir")
            return True
        if not inspect():
            writable=os.fstat(fd).st_uid==os.getuid() and os.access(EPHEMERAL,os.W_OK|os.X_OK)
            arguments=["/usr/bin/python3","-IB","-c",EPHEMERAL_SETUP,source,str(device)]
            if prepare:
                if writable:
                    try:os.mkdir("data",0o700,dir_fd=fd)
                    except FileExistsError:pass
                else:
                    result=sp.run(["/usr/bin/sudo","-n","--",*arguments],stdin=sp.DEVNULL,
                                  stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=12)
                    if result.returncode:raise Stop("ephemeral_setup")
                if not inspect():raise Stop("ephemeral_setup")
            elif not writable:
                # Read-only sudo policy check, not a command execution. Missing
                # interactive privilege is an actionable preflight failure.
                result=sp.run(["/usr/bin/sudo","-n","-l","--",*arguments],stdin=sp.DEVNULL,
                              stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=8)
                if result.returncode:raise Stop("ephemeral_setup")
        ready=inspect()
        # A disappearing/replaced mount must not fall through to the root disk.
        if not os.path.ismount(EPHEMERAL) or os.stat(EPHEMERAL).st_dev!=device:
            raise Stop("ephemeral_mount")
        free=os.fstatvfs(fd)
        return dict(ready=ready,free=free.f_bavail*free.f_frsize)
    except (OSError,sp.SubprocessError):
        raise Stop("ephemeral_setup") from None
    finally:os.close(fd)

def magi_storage():
    if not ephemeral_status()["ready"]:raise Stop("ephemeral_setup")
    return EPHEMERAL/"data"

def packet_storage(job):
    if job.get("magi2") or any(part.get("magi_input") for part in job.get("parts",[])):
        return "magi"
    if job.get("weights",{}).get("base",{}).get("file")=="diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors":
        return "bf16"
    return ""


def bf16_storage(weights,cached):
    """Use a private large volume, allowing warm starts with limited remaining space."""
    try:
        base=magi_storage()
        models=private_dir(private_dir(base/"models")/"H3-BF16") if cached else base
        needed=0
        for item in weights.values():
            p=models/item["revision"]/item["file"]
            if not cached or not p.is_file() or p.is_symlink() or p.stat().st_size!=item["size"]:
                needed+=item["size"]
        if shutil.disk_usage(models).free < needed+(6<<30):raise Stop("bf16_disk")
        return models
    except OSError:raise Stop("bf16_disk") from None


def bf16_environment(models,scratch):
    # The 51.5 GB encoder requires Xet. Keep its transient files on the large
    # volume, separate from both the private job inputs and verified weights.
    return dict(SG_MODEL_DIR=str(models),HF_HUB_DISABLE_XET="0",
                HF_XET_CACHE=str(Path(scratch)/"xet"),HF_XET_CHUNK_CACHE_SIZE_BYTES="0")


def magi_has_pip(exe):
    try:
        return sp.run([str(exe),"-IB","-c","import sys,pip;assert sys.prefix!=sys.base_prefix"],
                      stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=8).returncode==0
    except (OSError,sp.SubprocessError):return False


def magi_environment_ready(runtime,work,env):
    if not (runtime/"requirements-installed.txt").is_file():return False
    try:
        return sp.run(["/bin/bash","magi_install.sh","--verify"],cwd=work,env=env,
                      stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=30).returncode==0
    except (OSError,sp.SubprocessError):return False


def render(req,job,work,storage,card,*,bf16_cache=None,bf16_scratch=None):
    abort=threading.Event()
    threading.Thread(target=monitor,args=(abort,),daemon=True).start()
    weights=job["weights"]
    flavor="qwen" if "qwen" in weights else "swift" if "swift" in weights else "h3"
    cuda="cu130" if card["driver"]>=580 else "cu128"
    envdir=storage/f"{flavor}-py{sys.version_info.major}{sys.version_info.minor}-{cuda}-291"
    py=envdir/"bin/python"
    marker=envdir/".torch-ready"
    # Compiled tools, libraries and verified weights can persist. Put runtime caches,
    # model intermediates and all private inputs under this temporary folder.
    env={k:v for k,v in os.environ.items() if k in ("PATH","LD_LIBRARY_PATH","LANG","LC_ALL","CUDA_HOME")}
    env.update(HOME=str(work),TMPDIR=str(work),XDG_CACHE_HOME=str(work/".cache"),
               CUDA_VISIBLE_DEVICES=card["uuid"],SG_GPU_UUID=card["uuid"],
               SG_MODEL_DIR=str(private_dir(storage/"models")),PIP_NO_INPUT="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1",HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    def run(command,phase):launch(command,work,env,abort,phase)
    if bf16_cache:
        env.update(bf16_environment(bf16_cache,bf16_scratch or work))
    if job.get("magi2"):
        if card["driver"]<570:raise Stop("driver")
        base=magi_storage()
        runtime=private_dir(base/"stargate-magi2")
        models=private_dir(base/"models")
        # The installer validates this exact private directory even on a
        # fresh disk or with cache disabled. Create it before installation.
        private_dir(models/"MAGI-2")
        for folder in ("env","tmp","pipcache"):private_dir(runtime/folder)
        exe=runtime/"env/bin/python"
        if not magi_environment_ready(runtime,work,env):
            if shutil.disk_usage(base).free<20<<30:raise Stop("magi_space")
            if not exe.is_file() or not magi_has_pip(exe):
                create_environment(run,work,runtime/"env")
            run(["/bin/bash","magi_install.sh"],"magi_setup")
        with tempfile.TemporaryDirectory(prefix="magi-job-",dir=base) as scratch:
            root=private_dir((models if req["cache"] else Path(scratch))/"MAGI-2")
            model=job["parts"][0]["magi_model"]
            run([sys.executable,"-IBu","magi_fetch.py",model,str(root)],"magi_fetch")
            env.update(SG_MAGI_MODELS=str(root),HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",
                       OMP_NUM_THREADS="6",OPENBLAS_NUM_THREADS="2")
            run([str(exe),"-IBu","worker.py"],"inference")
        return
    if job.get("tela"):
        if req.get("cache") and job["tela"].get("sm90")=="build":
            env["SG_TELA_BUILD_ROOT"]=str(private_dir(storage/"native-builds"))
        run([sys.executable,"-Iu","worker.py"],"inference")
        return
    if not (py.is_file() and marker.is_file()):
        create_environment(run,work,envdir)
        run([str(py),"-I","-c","import sys,pip; sys.exit(sys.prefix==sys.base_prefix)"],"isolated_pip")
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


WEIGHT_FAILURES={
    b"SG_STAGE failed XetRequired":"xet",
    b"SG_STAGE failed WeightDownloadError":"weight_download",
    b"SG_STAGE failed WeightVerificationError":"weight_verify",
}

SETUP_FAILURES={
    b"SG_STAGE failed MAGI2_PATHS":"magi_setup_paths",
    b"SG_STAGE failed MAGI2_VENV":"magi_setup_venv",
    b"SG_STAGE failed MAGI2_CODE":"magi_setup_code",
    b"SG_STAGE failed MAGI2_TORCH":"magi_setup_torch",
    b"SG_STAGE failed MAGI2_REQUIREMENTS":"magi_setup_requirements",
    b"SG_STAGE failed MAGI2_VERIFY":"magi_setup_verify",
}


def serve():
    try:_serve()
    except Stop as exc:
        # The process group and temporary directories have unwound. Keep the
        # acknowledgement distinct from both errors and a successful download.
        if str(exc) in ("disconnect","inference","bf16_disk","magi_space","magi_fetch","magi_setup",
                        *STORAGE_FAILURES,*SETUP_FAILURES.values(),*WEIGHT_FAILURES.values()):
            send("SG_CLEANED")
        raise


def _serve():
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
    if card["driver"]<(570 if req.get("tela") else 525):raise Stop("driver")
    root=private_dir(Path.home()/".cache"/"stargate-ssh-v1")
    # Cache writes and environment setup are serialized for this Linux account.
    with (root/"render.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Stop("busy") from None
        # Recheck immediately before upload; a new empty volume may be
        # initialized only now, after the user confirmed this render.
        if req.get("storage"):ephemeral_status(prepare=True)
        with tempfile.TemporaryDirectory(prefix="job-",dir=root) as tmp:
            work=Path(tmp)
            storage=root if req["cache"] else work
            if shutil.disk_usage(root).free<req["size"]*2+(5<<30):raise Stop("disk")
            if req.get("tela") and card["gpu"] in ("A100","H100","H200"):
                arch="sm80" if card["gpu"]=="A100" else "sm90"
                try:
                    cap=sp.check_output(["nvidia-smi","--query-gpu=compute_cap","--format=csv,noheader",
                                         "-i",card["uuid"]],text=True,timeout=15).strip()
                    if cap!=("8.0" if arch=="sm80" else "9.0"):raise Stop("changed")
                    native_preflight()
                except Stop:raise
                except Exception:raise Stop(arch) from None
            if not req.get("warm"):retire(root)
            send("SG_READY")
            job=receive_job(req,work)
            if packet_storage(job)!=req.get("storage",""):raise Stop("packet")
            warm=(job.get("tela") or {}).get("warm")=="90"
            if warm!=bool(req.get("warm")) or (warm and not (req.get("tela") and req["cache"] and
                    card["gpu"] in ("H100","H200") and job["tela"].get("sm90")=="build")):
                raise Stop("packet")
            try:
                if (job.get("weights",{}).get("base",{}).get("file")==
                        "diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors"):
                    folder=bf16_storage(job["weights"],req["cache"])
                    with tempfile.TemporaryDirectory(prefix="h3-job-",dir=folder) as scratch:
                        if not req["cache"]:storage=Path(scratch)
                        dest=folder if req["cache"] else private_dir(storage/"models")
                        render(req,job,work,storage,card,bf16_cache=dest,bf16_scratch=scratch)
                elif any(part.get("magi_input") for part in job.get("parts",[])):
                    base=magi_storage()
                    with tempfile.TemporaryDirectory(prefix="h3-refine-",dir=base) as scratch:
                        render(req,job,work,private_dir(base/"h3-refine") if req["cache"] else Path(scratch),card)
                else:render(req,job,work,storage,card)
            except BaseException:
                if warm:
                    with contextlib.suppress(Exception):retire(root)
                raise
            send_result(work)
    signal.alarm(0)
    send("SG_DONE")


if __name__=="__main__":
    try:
        if sys.argv[1]=="probe":send("SG_INFO "+json.dumps(inventory(),separators=(",",":")))
        elif sys.argv[1]=="storage":send("SG_STORAGE "+json.dumps(ephemeral_status(),separators=(",",":")))
        elif sys.argv[1]=="render":serve()
        else:raise Stop("header")
    except Stop as exc:
        send("SG_ERROR "+str(exc))
        raise SystemExit(1)
    except Exception:
        send("SG_ERROR runner")
        raise SystemExit(1)
