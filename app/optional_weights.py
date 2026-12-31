"""Optional, pinned Ref2VA weights. Only publish complete, verified files."""
from pathlib import Path
import concurrent.futures
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline as g
import model_paths as mp
from model_paths import WEIGHTS, safe_header, PIKA, REMIX

SINGULAR_ROW=json.loads(Path(__file__).with_name("tela_models.json").read_text())["singularity"]
SINGULARITY=SINGULAR_ROW["file"]
FILES = {
    PIKA: ("Pika H3 Flex · Ref2VA", "Comfy-Org/MiniMax-H3", "912b6e38b2092ec4d2e86d24183e0d59ea059d48",
           "loras/", 1956172304, "de3745ceb7d8d5c20898dd8fa3a05f1c0b00089ccd55297b2a8bab95c766b0e0"),
    REMIX: ("Remix Animate v2", "FX-FeiHou/MiniMax-H3-Remix", "0b74d0d234f0da1a02e6ff33ed0d273d75ade987",
            "", 20970381776, "566efdd4507847112e66ffc6952623687f987d71e99fd9c359e51cc492965342"),
    SINGULARITY: ("Singularity V3 · Ref2VA INT8", SINGULAR_ROW["repo"], SINGULAR_ROW["revision"],
                  "", SINGULAR_ROW["size"], SINGULAR_ROW["sha256"])
}
CHUNK = 8 << 20
PARALLEL = 6
RESERVE = 12 * g.GIB

def partial(name):
    return WEIGHTS / ("." + name + ".partial")

def pieces(name):
    return WEIGHTS / ("." + name + ".parts")

def lock_file():
    return WEIGHTS / ".ref2va.lock"

def paused():
    return WEIGHTS / ".ref2va.pause"

def state_file():
    return WEIGHTS / ".ref2va.json"

def log(message, error=False):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=WEIGHTS, delete=False) as f:
        json.dump(dict(message=message, error=error), f)
    os.replace(f.name, state_file())

def size(file):
    try:return file.stat().st_size if file.is_file() and not file.is_symlink() else 0
    except FileNotFoundError:return 0

def count(name):
    start = size(partial(name))
    done = start
    if pieces(name).is_dir():
        folder = pieces(name)
        offsets = {int(p.stem) for p in folder.glob("*") if p.stem.isdecimal()}
        for off in offsets:
            have = min(CHUNK, size(folder/f"{off}.part") + size(folder/f"{off}.tmp"))
            done += max(0, off + have - max(off,start))
    return min(done, FILES[name][-2])

def busy():
    if not lock_file().exists():return False
    with lock_file().open("rb") as f:
        try:fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:return True
    return False

def configured(name, cfg):
    role={PIKA:"pika",REMIX:"remix"}.get(name)
    if role not in cfg:return None
    path=mp.path(cfg,role)
    try:mp.inspect(role,path)
    except (OSError,ValueError):return None
    return path

EXTRAS={"plato2":"2","plato4":"4","plato8":"8","ideogram":"ideo"}

def extra_items():
    import local_extras as ex
    for action,variant in EXTRAS.items():
        files=ex.paths(variant)
        total=sum(ex.FILES[k]["size"] for k in files)
        received=0
        for k,p in files.items():
            expected=ex.FILES[k]["size"]
            pending=p.parent/("."+p.name+".parts")/"pending"
            received+=expected if size(p)==expected else min(size(pending),expected)
        label="Ideogram 4.6 dev" if variant=="ideo" else "Plato Keys · Qwen3-VL "+variant+"B"
        root=ex.ROOT/("Ideogram-4.6" if variant=="ideo" else "Plato/"+variant+"B")
        yield dict(name=action,single=True,action=action,label=label,path=str(root),custom=False,
                   ready=ex.installed(variant),total=total,received=received)

def status():
    rows = []
    cfg=mp.read()
    for name, (label, _, _, _, total, _) in FILES.items():
        custom=configured(name,cfg)
        ready = bool(custom) or size(WEIGHTS/name) == total
        if custom:total=size(custom)
        rows.append(dict(name=name,single=name==SINGULARITY,label=label,path=str(custom or WEIGHTS/name),custom=bool(custom),ready=ready,
                         total=total,received=total if ready else count(name)))
    rows.extend(extra_items())
    try:info = json.loads(state_file().read_text())
    except (OSError,ValueError):info = {}
    return dict(items=rows,busy=busy(),paused=paused().exists(),message=info.get("message",""))

def control(action):
    WEIGHTS.mkdir(mode=0o700,parents=True,exist_ok=True)
    if action == "pause":
        paused().touch()
    elif action in ("resume","singularity",*EXTRAS):
        if busy():return status()
        paused().unlink(missing_ok=True)
        with (WEIGHTS/".ref2va.log").open("ab") as out:
            python=[g.RUNTIME/".venv/bin/python","-IBu"] if action=="ideogram" else [sys.executable,"-ISBu"]
            subprocess.Popen([*python,str(Path(__file__).resolve()),"download" if action=="resume" else action],
                             cwd=g.ROOT, env=g.CLEAN, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, start_new_session=True)
    else:raise ValueError("未知下载操作")
    return status()

def check():
    if paused().exists():raise InterruptedError("下载已暂停")
    g.room(WEIGHTS, RESERVE + (PARALLEL+2)*CHUNK)

def fetch(url, folder, offset, end, total):
    """Resume a single inclusive byte range, never trust a full-file HTTP 200."""
    part = folder / (str(offset)+".part")
    g.require(not part.is_symlink(),"分段路径异常")
    header = folder / (str(offset)+".head")
    pending = folder / (str(offset)+".tmp")
    for retry in range(18):
        check()
        pos = offset + size(part)
        if pos == end+1:return part
        g.require(pos<=end, "分段长度异常")
        header.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
        cmd = ["/usr/bin/curl","-q","--proto","=https","--proto-redir","=https","-fsSL",
               "--connect-timeout","25","--speed-limit","4096","--speed-time","90",
               "--max-time","1200","--range",f"{pos}-{end}","--max-filesize",str(end-pos+1),
               "--dump-header",str(header),"-o",str(pending),url]
        try:
            with subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
                while proc.poll() is None:
                    try:check()
                    except (InterruptedError,ValueError):
                        proc.terminate()
                        break
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:pass
            if proc.returncode not in (0, -15):
                print(time.strftime("%H:%M:%S"), "curl", proc.returncode, "offset", pos, "retry", retry+1, flush=True)
            # Headers can contain signed redirects. Only persist bytes from the final response.
            last = header.read_bytes().strip().split(b"\r\n\r\n")[-1] if header.is_file() else b""
            expected = fr"(?im)^content-range:\s*bytes {pos}-{end}/{total}\s*$".encode()
            if (re.match(rb"HTTP/\S+ 206\b",last) and re.search(expected,last)
                    and 0 < size(pending) <= end-pos+1):
                with part.open("ab") as out, pending.open("rb") as stream:
                    shutil.copyfileobj(stream,out,1024**2)
                if size(part)==end-offset+1:return part
        finally:
            header.unlink(missing_ok=True)
            pending.unlink(missing_ok=True)
        for _ in range(min(60,2+retry*4)):
            check()
            time.sleep(1)
    raise ValueError("多次下载失败，已保留断点，请检查网络后继续")

def verify(path, name):
    expected, digest = FILES[name][-2:]
    g.require(size(path)==expected,"模型长度不符")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(8<<20),b""):h.update(block)
    g.require(h.hexdigest()==digest,"SHA-256 不符，未启用文件")
    safe_header(path)

def download(name):
    label, repo, rev, subdir, total, _ = FILES[name]
    final, temp, folder = WEIGHTS/name, partial(name), pieces(name)
    g.require(not any(p.is_symlink() for p in (final,temp,folder)),"下载路径异常")
    if final.exists():
        verify(final,name)
        return
    folder.mkdir(mode=0o700,exist_ok=True)
    # Save completed ranges as one contiguous prefix. Disk overhead is bounded by a single batch.
    url = "https://huggingface.co/"+repo+"/resolve/"+rev+"/"+subdir+name
    start = size(temp)
    g.require(start<=total,"下载断点异常")
    g.room(WEIGHTS, total-start+RESERVE+(PARALLEL+2)*CHUNK)
    log("正在下载 "+label)
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        while start < total:
            check()
            batch = []
            for pos in range(start,min(total,start+PARALLEL*CHUNK),CHUNK):
                end = min(total,pos+CHUNK)-1
                batch.append((pos,end,pool.submit(fetch,url,folder,pos,end,total)))
            for pos,end,future in batch:
                part = future.result()
                check()
                g.require(size(temp)==pos and size(part)==end-pos+1,"分段文件已变化")
                with temp.open("ab") as out, part.open("rb") as inp:
                    shutil.copyfileobj(inp,out,1024**2)
                    out.flush()
                    os.fsync(out.fileno())
                part.unlink()
                start = end+1
            log("正在下载 "+label+" · 已合并 "+str(start//1024**2)+" MiB")
    log("正在校验 "+label)
    verify(temp,name)
    os.link(temp,final)
    temp.unlink()
    try:folder.rmdir()
    except OSError:pass
    log(label+" · 校验通过")

def main():
    os.umask(0o077)
    WEIGHTS.mkdir(parents=True,exist_ok=True)
    with lock_file().open("ab") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        try:
            cfg=mp.read()
            if sys.argv[1] in EXTRAS:
                import local_extras as ex
                variant=EXTRAS[sys.argv[1]]
                log("正在下载 "+sys.argv[1])
                try:ex.install(variant)
                except (InterruptedError,BlockingIOError):raise
                except Exception as exc:
                    if variant=="ideo":
                        raise ValueError("请确认本机 Hugging Face 登录和 Ideogram 访问权限、磁盘空间及网络") from None
                    raise ValueError("下载未完成，请检查空间和网络后继续 · "+type(exc).__name__) from None
                log("本机模型文件已通过校验")
                return
            linked=False
            for name in ((SINGULARITY,) if sys.argv[1:]==["singularity"] else (PIKA,REMIX)):
                if configured(name,cfg):linked=True
                else:download(name)
            log("下载完成，已跳过自定模型" if linked else "所选文件已通过 SHA-256 校验")
        except (ValueError,OSError) as e:log(str(e),True)

if __name__ == "__main__" and len(sys.argv)==2 and sys.argv[1] in ("download","singularity",*EXTRAS):
    main()
