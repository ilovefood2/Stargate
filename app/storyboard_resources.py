"""Physical-node scopes for project-owned storyboard batches.

New versions keep independent journals. Legacy versions retain the original
exclusive project lock; share it when possible so an old client cannot
admit a new batch. A verified, already-running legacy batch on a different
physical node can coexist. The remote runner's existing account/node lock
remains authoritative for individual GPU/cache operations.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat

import ssh_node
from pipeline import require

HEX=re.compile(r"[a-f0-9]{64}")
KEY=re.compile(r"(?:local|[a-f0-9]{64})")
UUID=re.compile(r"GPU-[a-fA-F0-9-]{36}")
JOB=re.compile(r"\d{8}-\d{6}-[a-f0-9]{8}")
LIVE={"queued","running","stopping"}
MAX_RECORDS=1024

def digest(x):
    return hashlib.sha256(x.encode()).hexdigest()

def valid(x):
    return (type(x) is dict and (x=={"kind":"local","key":"local"} or
            set(x)=={"kind","key","host","gpu"} and x["kind"]=="ssh" and
            all(type(x[k]) is str and HEX.fullmatch(x[k]) for k in ("key","host","gpu"))))

def identity(link):
    require(type(link) is dict and set(link)>={"target","uuid"} and type(link["uuid"]) is str and
            UUID.fullmatch(link["uuid"]),"SSH 节点 GPU 身份未验证")
    target=ssh_node.endpoint(link["target"])
    require(bool(target["fingerprint"]),"SSH 节点主机指纹未验证")
    # Deliberately independent of the provider label, login user, GPU index,
    # per-window profile and port. A common host key/address or GPU UUID
    # must serialize (node-wide remote environment/cache lock).
    return dict(kind="ssh",key=digest("host-key:"+target["fingerprint"]),
                host=digest("host:"+target["address"].rsplit("@",1)[1]),
                gpu=digest("gpu:"+link["uuid"].lower()))

def resource(cfg):
    return identity(ssh_node.lookup(cfg)) if cfg else {"kind":"local","key":"local"}

def conflict(a,b):
    if not valid(a) or not valid(b):return True
    if a["kind"]!=b["kind"]:return False
    if a["kind"]=="local":return True
    return any(a[k]==b[k] for k in ("key","host","gpu"))

def directory(server,create=False):
    p=Path(server.RT)/"storyboard-batches"
    if create:p.mkdir(mode=0o700,exist_ok=True)
    if not p.exists() and not p.is_symlink():return p
    s=p.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077,
            "分镜批次目录必须为本机用户的私有目录")
    return p

def record_paths(server):
    directory_path=directory(server)
    if not directory_path.exists():return []
    paths=[p for p in directory_path.iterdir() if p.suffix==".json"]
    require(len(paths)<=MAX_RECORDS and all(KEY.fullmatch(p.stem) for p in paths),"分镜批次记录异常")
    return sorted(paths)

def scoped_path(server,x,lock=False):
    require(valid(x),"分镜资源身份无效")
    return directory(server,create=lock)/(x["key"]+(".lock" if lock else ".json"))

def lock(path,shared=False):
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        info=os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode&0o077,"分镜锁路径异常")
        fcntl.flock(fd,(fcntl.LOCK_SH if shared else fcntl.LOCK_EX)|fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        os.close(fd);return None
    except BaseException:
        os.close(fd);raise

@contextmanager
def admission(server):
    fd=lock(Path(server.RT)/".storyboard-admission.lock")
    require(fd is not None,"正在核对其他分镜批次，请稍后重试")
    try:yield
    finally:os.close(fd)

def legacy_shared(server):
    return lock(Path(server.RT)/".storyboard-batch.lock",shared=True)

def private_json(p,limit):
    try:
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o022 or s.st_size>limit:return None
        return json.loads(p.read_text())
    except (OSError,UnicodeError,ValueError):return None

def legacy_resource(server,rec):
    if type(rec) is not dict or rec.get("status") not in LIVE:return None
    cfg=rec.get("cloud")
    if cfg is None:return resource(None)
    if type(cfg) is not dict or cfg.get("provider") not in ssh_node.PROVIDERS:return None
    keys=("provider","node_id","gpu","index")
    if not all(k in cfg for k in keys):return None
    if type(cfg["node_id"]) is not str or not HEX.fullmatch(cfg["node_id"]):return None
    cache=getattr(server,"_storyboard_legacy_identity",None)
    stamp=(rec.get("id"),tuple(cfg[k] for k in keys))
    if cache and cache[0]==stamp:return cache[1]
    # The currently verified profile may still be the legacy target.
    try:
        x=resource(cfg)
        server._storyboard_legacy_identity=(stamp,x)
        return x
    except (TypeError,KeyError,ValueError,OSError):pass
    # A still-running older renderer has its original, pinned target in the
    # private packet generated from ssh_node.lookup(), even if profiles were
    # changed in another window. Only inspect its current scoped worker
    # directory, never prompts or unrelated files, never print the endpoint.
    history=Path(server.HISTORY)
    if history.is_symlink() or not history.is_dir():return None
    for row in rec.get("shots",[]):
        if row.get("status")!="running":continue
        job=row.get("job")
        if type(job) is not str or not JOB.fullmatch(job):continue
        folder=history/job
        if folder.is_symlink() or not folder.is_dir():continue
        meta=private_json(folder/"job.json",4*1024*1024)
        render=meta.get("cloud_render") if isinstance(meta,dict) else None
        if not isinstance(render,dict) or not all(render.get(k)==cfg[k] for k in keys):continue
        candidates=[]
        try:
            for p in folder.iterdir():
                if not p.name.startswith((".video-",".cloud-",".magi-")) or p.is_symlink() or not p.is_dir():continue
                opt=private_json(p/"options.json",512*1024)
                if not isinstance(opt,dict) or not all(opt.get(k)==cfg[k] for k in keys):continue
                try:candidates.append(identity(opt.get("link")))
                except (TypeError,KeyError,ValueError):pass
        except OSError:continue
        if candidates and all(x==candidates[0] for x in candidates):
            server._storyboard_legacy_identity=(stamp,candidates[0])
            return candidates[0]
    return None

def coexist(server,selected,legacy):
    x=legacy_resource(server,legacy)
    require(x is not None,"旧版正在运行分镜，尚无法验证其物理节点；可导入编辑，核实节点后才能提交")
    require(not conflict(selected,x),"同一物理节点正在运行另一批次；可导入编辑，等待它完成后提交")
