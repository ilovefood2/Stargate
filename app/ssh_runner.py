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
LTX25_LICENSED = [{'path': '69ecadd4932572caf956135d41cbcdbd697aa442/diffusion_models/ltx-2.5-22b-distilled-transformer-bf16.safetensors', 'size': 42018190584}, {'path': '69ecadd4932572caf956135d41cbcdbd697aa442/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors', 'size': 995778752}, {'path': '69ecadd4932572caf956135d41cbcdbd697aa442/text_encoders/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors', 'size': 26263858182}, {'path': '69ecadd4932572caf956135d41cbcdbd697aa442/vae/ltx-2.5-audio-vae-bf16.safetensors', 'size': 364866540}, {'path': '69ecadd4932572caf956135d41cbcdbd697aa442/vae/ltx-2.5-video-vae-bf16.safetensors', 'size': 1472223346}]
SCRIPTS = {"worker.py","cuda_workbench.py","cuda_media.py","cuda_weights.py",
           "cuda_optim.py","cuda_reuse.py","encoder_merge.py","cuda_diagnostics.py"}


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
    request=json.loads(sys.stdin.buffer.readline(128*1024))
    if not (0<request["size"]<=LIMIT and 300<=request["seconds"]<=7200 and
            re.fullmatch("[a-f0-9]{64}",request["digest"]) and type(request["cache"]) is bool
            and request.get("storage","") in ("","magi","magi_cache","bf16","workspace")):
        raise Stop("header")
    if request.get("storage")=="workspace":validate_capacity(request.get("capacity"))
    if "licensed" in request:
        kind=validate_licensed(request["licensed"])
        if request["cache"] is not True:raise Stop("packet")
        if kind=="ltx25":
            if request.get("tela") or request.get("storage")!="workspace" or request.get("licensed_offload") not in ("cpu","disk"):raise Stop("packet")
        elif not request.get("tela") or "licensed_offload" in request:raise Stop("packet")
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
                not (name in SCRIPTS or name in ("job.json","tela_worker.py","tela_sm80.py","tela_session.py","state.safetensors","magi_fetch.py","magi_files.json","magi_install.sh","video_worker.py","ltx25_worker.py","moss_cuda.py") or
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
    moss="moss" in job.get("weights",{})
    if ("moss_cuda.py" in names)!=moss:raise Stop("packet")
    if moss and (job.get("tela") or job.get("magi2") or job.get("video_diffusers") or
                 set(job["weights"])!={"moss"} or len(job.get("parts",[]))!=1 or
                 job["parts"][0].get("image_engine")!="moss" or job["parts"][0].get("mode")!="image"):
        raise Stop("packet")
    if job.get("video_diffusers") and (job.get("tela") or job.get("magi2") or "video_worker.py" not in names
            or set(job.get("weights",{}))!={"video_diffusers"}
            or len(job.get("parts",[]))!=1 or job["parts"][0].get("mode")!="diffusers_video"):
        raise Stop("packet")
    if "video_worker.py" in names and not job.get("video_diffusers"):raise Stop("packet")
    ltx25=bool(job.get("video_diffusers") and job["parts"][0].get("family")=="ltx25_distilled_22b")
    if ("ltx25_worker.py" in names)!=ltx25:raise Stop("packet")
    rows=licensed_manifest(job.get("weights",{}))
    if rows!=req.get("licensed",[]):raise Stop("packet")
    if ltx25 and (rows!=LTX25_LICENSED or req.get("licensed_offload")!=job["parts"][0].get("ltx25_offload")):raise Stop("packet")
    if rows==LTX25_LICENSED and not ltx25:raise Stop("packet")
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
    diagnostic_sent=False
    if phase=="inference":
        import cuda_diagnostics as diagnostic
        last_phase="startup"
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
                    last_phase=diagnostic.safe_phase(line,last_phase)
                if phase=="magi_setup":
                    failure=SETUP_FAILURES.get(line,failure)
                if phase=="inference" and line.startswith(b"SG_DIAG "):
                    if diagnostic_sent:continue
                    row=diagnostic.parse(line)
                    safe=diagnostic.wire(row)
                    if safe:
                        send(safe.decode("ascii"))
                        diagnostic_sent=True
                elif re.fullmatch(rb"SG_STAGE [A-Za-z0-9 /_.-]{1,80}|SG_PREVIEW [A-Za-z0-9+/=]{40,65536}",line):
                    send(line.decode("ascii"))
        status=proc.wait(timeout=10)
        if phase=="magi_fetch" and status==73:raise Stop("magi_space")
        if status:
            if phase=="inference" and failure==phase and not diagnostic_sent and not abort.is_set():
                safe=diagnostic.wire(diagnostic.exit_record(status,last_phase))
                if safe:send(safe.decode("ascii"))
            raise Stop(failure)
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
STORAGE_FAILURES = ("ephemeral_mount","ephemeral_no_device","ephemeral_volume","ephemeral_dir","ephemeral_setup")

def missing_ephemeral_reason():
    # Diagnose, never choose or touch a disk. A single physical disk with
    # the root filesystem in its tree is distinct from a present but
    # unmounted independent disk. Anything ambiguous keeps the general
    # mount error; no assumption about which unmounted disk is safe.
    try:
        data=json.loads(sp.check_output(["/usr/bin/lsblk","-J","-o","NAME,TYPE,MOUNTPOINTS"],
                                       text=True,stderr=sp.DEVNULL,timeout=5))
        devices=data["blockdevices"]
        disks=[row for row in devices if row["type"]=="disk"]
        def root_in_tree(row):
            return "/" in (row.get("mountpoints") or []) or any(root_in_tree(child) for child in row.get("children",[]))
        if len(disks)==1 and root_in_tree(disks[0]):
            return "ephemeral_no_device"
    except (OSError,sp.SubprocessError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
        pass
    return "ephemeral_mount"

def mounted_ephemeral():
    fd=None
    try:
        if EPHEMERAL.is_symlink():raise Stop("ephemeral_mount")
        if not os.path.ismount(EPHEMERAL):
            raise Stop(missing_ephemeral_reason())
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

WORKSPACE_NAME="stargate-ssh-v1"
GIB=1<<30

def safe_relative(name):
    return (isinstance(name,str) and len(name)<=600 and re.fullmatch(r"[A-Za-z0-9_./-]+",name)
            and all(x not in ("",".","..") for x in name.split("/")))

def capacity_manifest(weights):
    """Data-only sizes/relative cache names, not prompts or local project paths."""
    rows=[]
    for item in weights.values():
        if item.get("merge"):
            rows.append(dict(path=item["sha256"]+".gguf",size=item["size"]))
        elif item.get("gated") and "file_sizes" in item:
            rows.extend(dict(path=item["revision"]+"/"+name,size=size) for name,size in item["file_sizes"].items())
        elif "files" in item:
            rows.append(dict(path=item["revision"],size=item["size"],members=sorted(item["files"])))
        else:rows.append(dict(path=item["revision"]+"/"+item["file"],size=item["size"]))
    # Multiple slots can refer to the same immutable artifact.
    unique={}
    for row in rows:
        if row["path"] in unique and unique[row["path"]]!=row:raise Stop("packet")
        unique[row["path"]]=row
    result=sorted(unique.values(),key=lambda row:row["path"])
    validate_capacity(result)
    return result

def validate_capacity(rows):
    if type(rows) is not list or not 0<len(rows)<=128:raise Stop("packet")
    seen=set()
    for row in rows:
        if (type(row) is not dict or set(row) not in ({"path","size"},{"path","size","members"})
                or not safe_relative(row.get("path")) or row["path"] in seen
                or type(row.get("size")) is not int or not 0<row["size"]<=1<<40):
            raise Stop("packet")
        seen.add(row["path"])
        if "members" in row:
            members=row["members"]
            if (type(members) is not list or not 0<len(members)<=1024 or
                    not all(safe_relative(name) for name in members) or len(set(members))!=len(members)):
                raise Stop("packet")
    if sum(row["size"] for row in rows)>2<<40:raise Stop("packet")

def private_existing(path,device=None):
    """No symlink or shared writable directory, no change to existing files."""
    try:st=path.lstat()
    except FileNotFoundError:return False
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077
            or device is not None and st.st_dev!=device):
        raise Stop("ephemeral_dir")
    return True

def workspace_dir(base,prepare=False):
    # The mounted data directory was already verified as user-owned 0700.
    device=os.stat(base).st_dev
    fd=os.open(base,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    out=base/WORKSPACE_NAME
    try:
        st=os.fstat(fd)
        if (st.st_dev!=device or st.st_uid!=os.getuid() or st.st_mode&0o077
                or not os.path.ismount(EPHEMERAL) or os.stat(EPHEMERAL).st_dev!=device):
            raise Stop("ephemeral_mount")
        if not private_existing(out,device) and prepare:
            try:os.mkdir(WORKSPACE_NAME,0o700,dir_fd=fd)
            except FileExistsError:pass
            if not private_existing(out,device):raise Stop("ephemeral_dir")
        if private_existing(out,device):private_existing(out/"models",device)
        if not os.path.ismount(EPHEMERAL) or os.stat(EPHEMERAL).st_dev!=device:
            raise Stop("ephemeral_mount")
        return out
    except OSError:raise Stop("ephemeral_dir") from None
    finally:os.close(fd)

def cache_stat(root,name):
    """Stat only, never follow untrusted cache symlinks or escape its root."""
    if not safe_relative(name):return None
    try:
        if not private_existing(root):return None
        current=root
        parts=name.split("/")
        for index,part in enumerate(parts):
            current=current/part
            st=current.lstat()
            if st.st_uid!=os.getuid() or st.st_mode&0o022:return None
            if index!=len(parts)-1 and not stat.S_ISDIR(st.st_mode):return None
        return st if stat.S_ISREG(st.st_mode) else None
    except (OSError,Stop):return None

def licensed_manifest(weights):
    # Exact relative cache paths for gated weights, never a URL, credential,
    # local path or license acceptance claim.
    rows=[]
    for item in weights.values():
        if not item.get("gated"):continue
        if "files" in item:
            if (item.get("repo")!="Lightricks/LTX-2.5" or item.get("revision")!="69ecadd4932572caf956135d41cbcdbd697aa442" or
                    set(item.get("file_sizes",{}))!=set(item["files"])):raise Stop("packet")
            rows.extend(dict(path=item["revision"]+"/"+name,size=size) for name,size in item["file_sizes"].items())
        else:rows.append(dict(path="tela/"+item["revision"]+"/"+item["file"],size=item["size"]))
    rows.sort(key=lambda row:row["path"])
    if rows:validate_licensed(rows)
    return rows

def validate_licensed(rows):
    validate_capacity(rows)
    if rows==LTX25_LICENSED:return "ltx25"
    if len(rows)!=3 or not all(set(row)=={"path","size"} and
            re.fullmatch(r"tela/[a-f0-9]{40}/[A-Za-z0-9_./-]+[.]safetensors",row["path"]) for row in rows):
        raise Stop("packet")
    return "tela"

def host_available_ram():
    try:
        with open("/proc/meminfo") as f:return next(int(line.split()[1])<<10 for line in f if line.startswith("MemAvailable:"))
    except (OSError,StopIteration,ValueError):raise Stop("ltx25_ram") from None

def licensed_status(rows,offload=None):
    kind=validate_licensed(rows)
    if kind=="ltx25":
        if offload not in ("cpu","disk"):raise Stop("packet")
        info=ephemeral_status()
        if not info["ready"]:raise Stop("ltx25_missing")
        root=workspace_dir(EPHEMERAL/"data")/"models"
        if host_available_ram()<(64 if offload=="cpu" else 24)*GIB:raise Stop("ltx25_ram")
    else:root=Path.home()/".cache"/WORKSPACE_NAME/"models"
    # Read only: no directories, downloads or permissions changes in a
    # preflight. All exact hashes are subsequently checked in tela_worker.
    for row in rows:
        st=cache_stat(root,row["path"])
        if st is None or st.st_size!=row["size"]:raise Stop("ltx25_missing" if kind=="ltx25" else "licensed_missing")
    return dict(ready=True,free=shutil.disk_usage(root).free)

def ltx25_access():
    """An explicit metadata-only check. Existing official HF session only.
    No login, token output, file download, installation, or cache changes.
    """
    info=ephemeral_status()
    if not info["ready"]:return dict(access="storage_unavailable",preloaded=False)
    workspace=workspace_dir(EPHEMERAL/"data")
    ready=all((st:=cache_stat(workspace/"models",row["path"])) is not None and st.st_size==row["size"]
              for row in LTX25_LICENSED)
    # Only our verified, isolated, previously installed venvs. Do not create
    # a runtime or change auth settings just to check a gated model.
    ver=f"py{sys.version_info.major}{sys.version_info.minor}"
    candidates=[workspace/f"{flavor}-{ver}-{cuda}-291"/"bin/python"
                for flavor in ("ltx25-native","video-diffusers") for cuda in ("cu128","cu130")]
    py=next((p for p in candidates if private_existing(p.parent.parent) and p.is_file()),None)
    if py is None:return dict(access="cli_missing",preloaded=ready)
    code="""try:
 from huggingface_hub import hf_hub_url,get_hf_file_metadata
 from huggingface_hub.errors import LocalTokenNotFoundError
 try:
  meta=get_hf_file_metadata(hf_hub_url('Lightricks/LTX-2.5',filename='vae/ltx-2.5-audio-vae-bf16.safetensors',revision='69ecadd4932572caf956135d41cbcdbd697aa442'),token=True,timeout=10)
  print('verified' if meta.size==364866540 else 'unverified')
 except LocalTokenNotFoundError:print('no_session')
 except Exception as e:
  print('gated' if getattr(getattr(e,'response',None),'status_code',None) in (401,403) else 'unavailable')
except ImportError:print('cli_missing')
"""
    try:
        result=sp.run([str(py),"-IB","-c",code],capture_output=True,text=True,timeout=20)
        status=result.stdout.strip()
    except (OSError,sp.TimeoutExpired):status="unavailable"
    if status not in ("verified","unverified","no_session","gated","unavailable","cli_missing"):status="unavailable"
    return dict(access=status,preloaded=ready)

def candidate_cached(root,row):
    if "members" not in row:
        st=cache_stat(root,row["path"])
        return bool(st and st.st_size==row["size"])
    marker=cache_stat(root,row["path"]+"/.stargate-complete")
    if not marker:return False
    members=[cache_stat(root,row["path"]+"/"+name) for name in row["members"]]
    return all(st is not None and st.st_size>0 for st in members)

def workspace_capacity(rows,free,workspace,legacy,cached,packet_bytes=0):
    validate_capacity(rows)
    total=sum(row["size"] for row in rows)
    reusable=sum(row["size"] for row in rows if cached and
                 (candidate_cached(workspace/"models",row) or candidate_cached(legacy,row)))
    # Budget all uncached weights, derived encoders, the isolated CUDA
    # environment, Xet/temp files and two packet copies. Cached candidates
    # are size estimates only; SHA-256 is rechecked before use in the worker.
    reserve=(29*GIB)+2*packet_bytes
    needed=total-reusable+reserve
    return dict(required=needed,reusable=reusable,total=total,reserve=reserve,free=free)

def magi_capacity(plan):
    rows=plan["weights"]
    validate_capacity(rows)
    if (type(plan.get("cache")) is not bool or type(plan.get("private_cache")) is not bool or
            not all(r["path"].startswith("MAGI-2/") and "members" not in r for r in rows)):raise Stop("packet")
    if plan["private_cache"]:
        root=Path.home()/".cache"/WORKSPACE_NAME
        info=dict(ready=True,free=shutil.disk_usage(Path.home()).free)
    else:
        info=ephemeral_status()
        root=EPHEMERAL/"data"
    total=sum(r["size"] for r in rows)
    reusable=sum(r["size"] for r in rows if plan["cache"] and info["ready"] and candidate_cached(root/"models",r))
    reserve=24*GIB
    return dict(info,total=total,reusable=reusable,reserve=reserve,required=total-reusable+reserve)


def workspace_status(rows,cached,packet_bytes=0,prepare=False):
    info=ephemeral_status(prepare=prepare)
    if info["ready"]:
        workspace=workspace_dir(EPHEMERAL/"data",prepare=prepare)
    else:workspace=EPHEMERAL/"data"/WORKSPACE_NAME
    legacy=Path.home()/".cache"/WORKSPACE_NAME/"models"
    cap=workspace_capacity(rows,info["free"],workspace,legacy,cached,packet_bytes)
    return dict(info,**cap),workspace

def check_workspace(rows,cached,packet_bytes):
    info,workspace=workspace_status(rows,cached,packet_bytes,prepare=True)
    send("SG_STAGE disk need %.1f free %.1f GiB"%(info["required"]/GIB,info["free"]/GIB))
    if info["free"]<info["required"]:raise Stop("workspace_space")
    return workspace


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


def render(req,job,work,storage,card,*,bf16_cache=None,bf16_scratch=None,legacy_cache=None,legacy_env=None):
    # Check the actual backing device before creating any runtime/model dirs.
    if req.get("storage")=="workspace":
        try:
            device=EPHEMERAL.stat().st_dev
            if (not os.path.ismount(EPHEMERAL) or work.stat().st_dev!=device or storage.stat().st_dev!=device):
                raise Stop("ephemeral_mount")
        except OSError:raise Stop("ephemeral_mount") from None
    abort=threading.Event()
    threading.Thread(target=monitor,args=(abort,),daemon=True).start()
    weights=job["weights"]
    flavor="ltx25-native" if job.get("video_diffusers") and job["parts"][0].get("family")=="ltx25_distilled_22b" else "moss" if "moss" in weights else "video-diffusers" if job.get("video_diffusers") else "qwen" if "qwen" in weights else "swift" if "swift" in weights else "h3"
    cuda="cu130" if card["driver"]>=580 else "cu128"
    envname=f"{flavor}-py{sys.version_info.major}{sys.version_info.minor}-{cuda}-291"
    envdir=storage/envname
    # A populated compatible home environment can be reused only if its
    # filesystem has ample free space for dependency changes. Never move
    # installed venvs (many entry points contain absolute paths).
    if legacy_env is not None and req["cache"] and not job.get("video_diffusers"):
        previous=legacy_env/envname
        try:
            if (private_existing(previous) and (previous/".torch-ready").is_file() and
                    not (previous/".torch-ready").is_symlink() and (previous/"bin/python").is_file() and
                    shutil.disk_usage(previous).free>=20*GIB and magi_has_pip(previous/"bin/python")):
                envdir=previous
        except (Stop,OSError):pass
    if req.get("storage")=="workspace":private_dir(envdir)
    py=envdir/"bin/python"
    marker=envdir/".torch-ready"
    # Compiled tools, libraries and verified weights can persist. Put runtime caches,
    # model intermediates and all private inputs under this temporary folder.
    env={k:v for k,v in os.environ.items() if k in ("PATH","LD_LIBRARY_PATH","LANG","LC_ALL","CUDA_HOME")}
    env.update(HOME=str(work),TMPDIR=str(work),XDG_CACHE_HOME=str(work/".cache"),
               CUDA_VISIBLE_DEVICES=card["uuid"],SG_GPU_UUID=card["uuid"],
               SG_MODEL_DIR=str(private_dir(storage/"models")),PIP_NO_INPUT="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1",HF_HUB_DISABLE_IMPLICIT_TOKEN="1",SG_CHECK_WEIGHT_SPACE="1")
    if req.get("storage")=="workspace":
        # All writable model/Hub/Xet/temp caches remain on the verified large
        # volume. Reuse only SHA-verified legacy files, not their download cache.
        if not os.path.ismount(EPHEMERAL) or work.stat().st_dev!=EPHEMERAL.stat().st_dev:
            raise Stop("ephemeral_mount")
        env.update(SG_WORKSPACE_CACHE="1",HF_HOME=str(work/"hf"),HF_HUB_DISABLE_XET="0",
                   HF_XET_CACHE=str(work/"xet"),HF_XET_CHUNK_CACHE_SIZE_BYTES="0")
        if legacy_cache is not None and req["cache"]:env["SG_LEGACY_MODEL_DIR"]=str(legacy_cache)
    def run(command,phase):launch(command,work,env,abort,phase)
    if bf16_cache:
        env.update(bf16_environment(bf16_cache,bf16_scratch or work))
    if job.get("magi2"):
        if card["driver"]<570:raise Stop("driver")
        base=storage if req.get("storage")=="magi_cache" else magi_storage()
        runtime=private_dir(base/"stargate-magi2")
        env.update(SG_MAGI_HOME=str(runtime),SG_MAGI_MODELS=str(base/"models"/"MAGI-2"))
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
    b"SG_STAGE failed WeightStorageError":"weight_storage",
    b"SG_STAGE failed WeightAccessError":"weight_access",
    b"SG_STAGE failed WeightSourceError":"weight_source",
    b"SG_STAGE failed WeightNetworkError":"weight_network",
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
                        "workspace_space",*STORAGE_FAILURES,*SETUP_FAILURES.values(),*WEIGHT_FAILURES.values()):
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
    if req.get("licensed")==LTX25_LICENSED and (card["driver"]<570 or card["total"]<44*1024 or card["free"]<40*1024):raise Stop("ltx25_gpu")
    root=private_dir(Path.home()/".cache"/"stargate-ssh-v1")
    # Cache writes and environment setup are serialized for this Linux account.
    with (root/"render.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Stop("busy") from None
        # A removed/replaced licensed cache must be caught before the
        # expensive media upload. Never fetch or change a gated weight.
        if req.get("licensed"):licensed_status(req["licensed"],req.get("licensed_offload"))
        # Recheck immediately before upload; a new empty volume may be
        # initialized only now, after the user confirmed this render.
        workspace=None
        if req.get("storage")=="workspace":workspace=check_workspace(req["capacity"],req["cache"],req["size"])
        elif req.get("storage")=="magi_cache":
            if card["driver"]<570:raise Stop("driver")
            if shutil.disk_usage(root).free<20*GIB:raise Stop("magi_space")
        elif req.get("storage"):ephemeral_status(prepare=True)
        work_root=workspace if workspace is not None else root
        with tempfile.TemporaryDirectory(prefix="job-",dir=work_root) as tmp:
            work=Path(tmp)
            storage=work_root if req["cache"] else work
            if shutil.disk_usage(work_root).free<req["size"]*2+(5<<30):raise Stop("disk")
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
            kind=packet_storage(job)
            if workspace is not None:
                if kind or job.get("tela") or capacity_manifest(job["weights"])!=req["capacity"]:raise Stop("packet")
                # Recheck post-upload; no mount or permissions fallback.
                if not os.path.ismount(EPHEMERAL) or work.stat().st_dev!=EPHEMERAL.stat().st_dev:
                    raise Stop("ephemeral_mount")
                budget=workspace_capacity(req["capacity"],shutil.disk_usage(work).free,workspace,
                                          root/"models",req["cache"])
                if budget["free"]<budget["required"]:
                    send("SG_STAGE disk need %.1f free %.1f GiB"%(budget["required"]/GIB,budget["free"]/GIB))
                    raise Stop("workspace_space")
            elif kind!=("magi" if req.get("storage")=="magi_cache" else req.get("storage","")):raise Stop("packet")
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
                    base=storage if req.get("storage")=="magi_cache" else magi_storage()
                    with tempfile.TemporaryDirectory(prefix="h3-refine-",dir=base) as scratch:
                        render(req,job,work,private_dir(base/"h3-refine") if req["cache"] else Path(scratch),card)
                elif workspace is not None:
                    render(req,job,work,storage,card,legacy_cache=root/"models",legacy_env=root)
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
        elif sys.argv[1]=="storage":
            plan=json.loads(sys.stdin.buffer.readline(128*1024) or b"{}")
            if plan.get("kind")=="workspace":
                packet=plan.get("packet_bytes",0)
                if type(plan.get("cache")) is not bool or type(packet) is not int or not 0<=packet<=LIMIT:raise Stop("packet")
                info,_=workspace_status(plan.get("weights"),plan["cache"],packet)
            elif plan.get("kind") in ("licensed_tela","licensed_ltx25"):info=licensed_status(plan.get("weights"),plan.get("offload"))
            elif plan=={"kind":"ltx25_access"}:info=ltx25_access()
            elif plan.get("kind")=="magi_capacity":info=magi_capacity(plan)
            elif plan=={"kind":"private_cache"}:
                info=dict(ready=True,free=shutil.disk_usage(Path.home()).free)
            else:info=ephemeral_status()
            send("SG_STORAGE "+json.dumps(info,separators=(",",":")))
        elif sys.argv[1]=="render":serve()
        else:raise Stop("header")
    except Stop as exc:
        send("SG_ERROR "+str(exc))
        raise SystemExit(1)
    except Exception:
        send("SG_ERROR runner")
        raise SystemExit(1)
