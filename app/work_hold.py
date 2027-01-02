"""Workspace-local movie dependencies. The kernel releases directory locks on exit."""
from contextlib import contextmanager, ExitStack
import fcntl
import os
import re
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}\.(?:mp4|png)")


@contextmanager
def hold(folder, exclusive=False):
    # Lock the directory inode, not job.json: the worker can replace its metadata.
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("该作品正在排队、生成或被使用，请等待任务完成") from None
        if not os.path.samestat(os.fstat(fd), folder.lstat()):
            raise ValueError("作品已更换，请刷新作品库")
        yield fd
    finally:
        os.close(fd)


def writing(folder):
    try:
        with hold(folder):
            return False
    except (OSError, ValueError):
        return True


def read_sources(stack, history, names):
    descriptors = []
    for name in sorted({n for n in names if isinstance(n, str) and NAME.fullmatch(n)}):
        descriptors.append(stack.enter_context(hold(history / name[:-4])))
    return descriptors


def sources(body):
    p = body.get("params", {})
    candidates = [p.get("finish_source"), p.get("magi_refine_source")]
    if isinstance(p.get("sheet_resume"),str):
        candidates.append(p["sheet_resume"]+".png")
    if p.get("mode") in ("metal_scale", "viggle_2x"):
        candidates.append(p.get("source_video"))
        if isinstance(p.get("relay_resume"),str):candidates.append(p["relay_resume"]+".mp4")
    for field, key in (("take_edit","source"), ("take_import","library")):
        if isinstance(body.get(field),dict):
            candidates.append(body[field].get(key))
    return [name for name in candidates if isinstance(name,str) and NAME.fullmatch(name)]


@contextmanager
def editing(history, body):
    names = body.get("names") if body.get("op")=="merge" else None
    if not isinstance(names,list) or len(names)>128:
        names = []
    with ExitStack() as stack:
        read_sources(stack,history,[body.get("name"),body.get("source"),body.get("library"),*names])
        yield


def stamp(path):
    try:
        st = path.lstat()
        return st.st_ino, st.st_size, st.st_mtime_ns
    except FileNotFoundError:
        return None


def legacy_busy(history, key, *, source=False):
    # Pre-2.30 workers do not take directory locks. Check only matching local
    # worker commands. The source list lives in their private process memory.
    if sys.platform != "darwin":
        return False
    try:
        probe = subprocess.run(["/usr/bin/pgrep","-fl",r"/Contents/Resources/jobs\.py "],
                               capture_output=True,text=True,timeout=3)
    except (OSError,subprocess.TimeoutExpired):
        return False
    for line in probe.stdout.splitlines():
        path,sep,job = line.rpartition("/Contents/Resources/jobs.py ")
        if not sep or Path(job).parent != history:
            continue
        if job == str(history/key):
            return True
        if str(history.parent.parent)+"/" not in path:
            continue
        app = history.parent.parent/path.split(str(history.parent.parent)+"/",1)[1]
        if not (app/"Contents/Resources/work_hold.py").is_file():
            if source:return True
            log=history/key/"render.log"
            if log.is_file() and not log.is_symlink():
                with log.open("rb") as f:
                    f.seek(max(0,log.stat().st_size-2048))
                    lines=f.read().decode("utf8","ignore").splitlines()
                    if lines and lines[-1].startswith("STAGE 排队中"):return True
    return False
