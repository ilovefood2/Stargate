"""Native picker grants. Never accept an export directory from a job or web request."""
from pathlib import Path
import json
import os
import re
import secrets
import shutil
import stat
import sys
import threading
import time

from pipeline import require

_pending={}
_lock=threading.Lock()
MEDIA=re.compile(r"[a-f0-9]{32}\.(mp4|mov|m4v|webm|mkv|avi)")
RECEIPT="relay-file.json"


def register(path,library):
    source=Path(path)
    require(source.is_absolute() and not source.is_symlink() and source.is_file(),"请选择本机视频文件")
    ext=source.suffix[1:].lower()
    require(MEDIA.fullmatch("0"*32+"."+ext),"暂不支持该视频类型")
    folder=source.parent.resolve(strict=True)
    identity=folder.stat()
    with source.open("rb") as stream:
        info=os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode),"无效的视频文件")
        upload=library.receive(stream,info.st_size,ext,source.name)
    token=secrets.token_urlsafe(32)
    now=time.monotonic()
    with _lock:
        for key in list(_pending):
            if now-_pending[key][0]>1800:del _pending[key]
        _pending[token]=(now,upload["path"],folder,identity,source.name)
    return dict(path=upload["path"],ticket=token)


def claim(body):
    token=body.pop("relay_ticket",None)
    if token is None:return None
    with _lock:
        grant=_pending.pop(token,None) if isinstance(token,str) else None
    p=body["params"]
    require(grant and time.monotonic()-grant[0]<1800 and p.get("mode")=="viggle_2x" and
            p.get("source_video")==grant[1],"原文件授权无效，请重新选择视频")
    return grant[2:]


def record(dest,data):
    pending=dest/(RECEIPT+".tmp")
    with pending.open("x") as f:json.dump(data,f,ensure_ascii=False)
    pending.replace(dest/RECEIPT)


def receipt(folder):
    file=folder/RECEIPT
    try:
        if file.is_symlink() or file.stat().st_size>4096:return {}
        data=json.loads(file.read_text())
        if isinstance(data,dict):return {k:v for k,v in data.items() if k in ("original","saved","warning") and isinstance(v,str)}
    except (OSError,ValueError):pass
    return {}


def publish(fd,temp,name):
    # RENAME_EXCL works on removable volumes that do not support hard links.
    if sys.platform=="darwin":
        import ctypes
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.renameatx_np(fd,os.fsencode(temp),fd,os.fsencode(name),4):
            err=ctypes.get_errno()
            raise OSError(err,os.strerror(err))
    else:
        os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd)


def save(grant,video,output):
    folder,identity,original=grant
    require(output in ("2x","1080p","2K","4K","8K"),"无效的导出尺寸")
    require(not video.is_symlink() and video.is_file() and video.stat().st_size,"成片不存在")
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        require(os.path.samestat(identity,os.fstat(fd)),"原目录已移动或更换")
        temp=".stargate-"+secrets.token_hex(16)+".tmp"
        handle=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=fd)
        try:
            with os.fdopen(handle,"wb") as out,video.open("rb") as src:
                shutil.copyfileobj(src,out,1024**2)
                out.flush()
                require(out.tell()==os.fstat(src.fileno()).st_size,"成片复制不完整")
                os.fsync(out.fileno())
            stem=Path(original).stem.encode()[:192].decode("utf-8","ignore")
            for n in range(10000):
                name=f"{stem}-Stargate-{output}"+(f"-{n+1}" if n else "")+".mp4"
                try:publish(fd,temp,name)
                except FileExistsError:continue
                return name
            raise ValueError("同名文件过多")
        finally:
            try:os.unlink(temp,dir_fd=fd)
            except FileNotFoundError:pass
    finally:os.close(fd)
