"""Local worker for Stargate. One JSON request on stdin, line events on stdout."""
import bisect
import errno
import fcntl
import io
import json
import math
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess as sp
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import ExitStack, contextmanager

GIB = 1024**3
ROOT = Path(sys.argv[1]).resolve() if __name__=="__main__" and len(sys.argv)>1 else Path.cwd().resolve()
BIN = Path(__file__).resolve().parents[1] / "MacOS" / "StargateRender"
MODELS = ROOT / "models"
# The optional local layout keeps existing installations in place.
def project_folder(key, default):
    layout = ROOT / ".stargate-layout.json"
    if not layout.is_file():
        return default
    import re
    value = json.loads(layout.read_text(encoding="utf-8")).get(key, default)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("无效的项目目录名称")
    return value

RUNTIME = ROOT / project_folder("runtime", "StargateRuntime")
HISTORY = ROOT / "outputs" / project_folder("library", "Stargate")
FLASH = {
    "fl": ("minimax_h3_fl2va_hyperflow_flash_14b-Q4_K_M.gguf", 9053456480),
    "ref": ("minimax_h3_ref2va_hyperflow_flash_14b-Q4_K_M.gguf", 9220352512),
}
LORA = {
    "swap": "minimax_h3_character_swap_v1.1_ref2va_fro.safetensors",
    "motion": "minimax_h3_motion_transfer_v1.0_ref2va.safetensors",
}
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith(("STARGATE_POOL", "STARGATE_RENDER_", "STARGATE_TEST_", "H3", "PIH3_"))}
CLEAN["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
child = None
log = None
cancelled = False

def say(msg):
    print(msg, flush=True)
    if log:
        print(msg, file=log, flush=True)

def stop(*_):
    global cancelled
    cancelled = True
    if child and child.poll() is None:
        child.terminate()

def require(condition, msg):
    if not condition:
        raise ValueError(msg)

def check_stop():
    require(not cancelled, "已停止")

def local(s):
    p = Path(s)
    require(p.is_absolute() and p.is_file() and p.stat().st_size > 0, f"找不到文件：{p.name}")
    return str(p.resolve())

def room(folder, needed):
    free = shutil.disk_usage(folder).free
    require(free >= needed, f"可用空间 {free/GIB:.1f} GiB，本次至少需要 {needed/GIB:.1f} GiB（含预留）。可选择外置硬盘。")
    return free

def progress_lines(stream):
    """tqdm updates end or begin with CR. Don't wait for text mode's CRLF lookahead."""
    pending = b""
    while True:
        block = stream.read1(8192)
        if not block:
            if pending:
                yield pending.decode("utf8", "replace")
            break
        parts = (pending + block).replace(b"\r", b"\n").split(b"\n")
        pending = parts.pop()
        for part in parts:
            if part:
                yield part.decode("utf8", "replace")
        # tqdm writes "\\r...]" with no trailing delimiter until the next step.
        if len(pending) > 65536 or (pending.rstrip().endswith(b"]") and b"%|" in pending):
            yield pending.decode("utf8", "replace")
            pending = b""

def run(args, extra=None, budget=None, *, live_progress=False):
    global child
    check_stop()
    child = sp.Popen(args, env={**CLEAN, **(extra or {})}, stdin=sp.DEVNULL,
                     stdout=sp.PIPE, stderr=sp.STDOUT, encoding="utf8", errors="replace")
    finish = budget.watch(child) if budget else None
    say(f"进程 {Path(args[0]).name} · {child.pid}")
    tail = []
    if cancelled:
        stop()
    with child as proc:
        for line in (progress_lines(proc.stdout.buffer) if live_progress else proc.stdout):
            if line.strip():
                tail = tail[-3:] + [line.strip()]
                say(line.strip())
    child = None
    if finish:finish()
    check_stop()
    if proc.returncode:
        if any("no Metal device" in s for s in tail):
            raise ValueError("当前进程无法访问 Metal。请从 Finder 打开 Stargate.app，从「工作台」重新测试。")
        raise ValueError(tail[-1][:380] if tail else f"{Path(args[0]).name} 退出码 {proc.returncode}")

def probe(path):
    r = sp.run(["ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,width,height,duration,nb_frames,avg_frame_rate,sample_aspect_ratio:stream_side_data=rotation:format=duration",
                "-of", "json", str(path)], capture_output=True, env=CLEAN, timeout=20)
    require(r.returncode == 0, "无法读取素材：" + Path(path).name)
    data = json.loads(r.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    duration = float(video.get("duration",data.get("format",{}).get("duration",0)))
    audio = any(s["codec_type"] == "audio" for s in data["streams"])
    return video, duration, audio

RELAY_OUTPUTS={"1080p":(1920,1080),"2K":(2560,1440),"4K":(3840,2160),"8K":(7680,4320)}

def relay_size(preset,w,h):
    require(isinstance(preset,str) and preset in RELAY_OUTPUTS,"不支持的超分导出尺寸")
    x,y=RELAY_OUTPUTS[preset]
    if h>w:x,y=y,x
    ratio=min(x/w,y/h)
    return [max(2,2*round(v*ratio/2)) for v in (w,h)]

def relay_video_args(size):
    w,h=size
    return ["-vf",f"scale={w}:{h}:flags=lanczos,setsar=1","-c:v","libx264",
            "-threads","4","-preset","veryfast","-crf","15","-pix_fmt","yuv420p"]

def relay_probe(path):
    video,duration,audio=probe(path)
    require(video and 0<duration<=120 and round(duration*24)>0,"RelayVSR 需要可读取的视频，最长 120 秒")
    w,h=video["width"],video["height"]
    require(0<w*h<=4096*2160,"RelayVSR 支持最高 4K 输入")
    # FFmpeg autorotates phone footage before local sampling and cloud staging.
    if any(int(item.get("rotation",0))%180==90 for item in video.get("side_data_list",[])):
        video=dict(video,width=h,height=w)
    return video,duration,audio

def ff(*args):
    run(["ffmpeg", "-nostdin", "-n", "-v", "error", *args])

# Concatenated split ZIP. Parse its central directory without materialising a second archive.
class Parts(io.RawIOBase):
    def __init__(self, files):
        self.offsets, self.pos, self.files = [0], 0, files
        for f in files:
            self.offsets.append(self.offsets[-1] + os.fstat(f.fileno()).st_size)

    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self, n, whence=0):
        at = (0, self.pos, self.offsets[-1])[whence] + n
        if at < 0: raise OSError("分卷索引错误")
        self.pos = at
        return at

    def read(self, n=-1):
        if n < 0: n = max(0, self.offsets[-1] - self.pos)
        if n > 64*1024**2: raise ValueError("压缩包索引异常")
        buf = bytearray()
        while len(buf) < n and self.pos < self.offsets[-1]:
            i = bisect.bisect_right(self.offsets,self.pos)-1
            f = self.files[i]
            f.seek(self.pos-self.offsets[i])
            b = f.read(n-len(buf))
            if not b: raise EOFError("分卷损坏或不完整")
            buf.extend(b)
            self.pos += len(b)
        return bytes(buf)

def archive_entry(stack, first, kind):
    require(first.name.endswith(".zip.001"), "请选择基础大模型包的 models.zip.001。")
    chunks = sorted(first.parent.glob(first.name[:-3] + "[0-9][0-9][0-9]"))
    require(chunks and all(p.suffix == f".{i:03}" for i,p in enumerate(chunks,1)), "请检查基础模型分卷是否完整。")
    handle = Parts([stack.enter_context(p.open("rb")) for p in chunks])
    z = stack.enter_context(zipfile.ZipFile(handle))
    name, size = FLASH[kind]
    found = [f for f in z.infolist() if f.filename.replace("\\","/").split("/")[-1] == name]
    require(len(found)==1 and found[0].file_size==size, "未找到匹配的模型，请检查分卷。")
    return stack.enter_context(z.open(found[0]))

def model_view(folder, ref, spec):
    """Give Metal exactly one weight per component, using only per-job links."""
    base = MODELS/"FL2VA"
    def link_weight(dest, source):
        source = Path(local(Path(source)))
        ext = source.suffix.lower()
        require(ext in (".safetensors", ".gguf"),"模型文件类型不受支持")
        dest.mkdir(parents=True,exist_ok=True)
        (dest/("model"+ext)).symlink_to(source)
    for key in ("FL2VA","Ref2VA") if ref else ("FL2VA",):
        dest = folder/key
        dest.mkdir()
        (dest/"tokenizer").symlink_to(base/"tokenizer",target_is_directory=True)
        link_weight(dest/"text_encoder",spec["clip"])
        link_weight(dest/"video_vae/source",spec["vae"])
        link_weight(dest/"audio_vae",spec["audio_vae"])
        # h3_load_dir inventories the base even when sampling Ref2VA.
        transformer=spec["model"]
        if ref and key=="FL2VA":
            transformer=spec["fl_base"]
            if not Path(transformer).is_file():transformer=base/"transformer/model.gguf"
        link_weight(dest/"transformer",transformer)
        for part in ("transformer","audio_vae","video_vae","video_vae/source"):
            config=base/part/"config.json"
            if config.is_file():(dest/part/"config.json").symlink_to(config)
    return folder

def fit_timeline_anchor(w,h,ow,oh):
    return (f"scale={ow}:{oh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
            f"pad={ow}:{oh}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=rgba")

def export(source,dest,quality,duration=None,audio=None,mute=False,crf=14,keep_end=False,timeline=False):
    data, length, sound = probe(source)
    require(data, "没有可用的视频流。")
    w,h = int(data["width"]),int(data["height"])
    vf = ["setpts=PTS-STARTPTS"]
    tempo=1
    if keep_end and duration:
        # H3 samples complete temporal groups. Keep both anchors when
        # reducing to the requested 24 fps frame count, even for short clips.
        frames=int(data.get("nb_frames") or round(length*24))
        target=round(duration*24)
        if 1<target<frames:
            if timeline:
                # Preserve explicitly timed guides at their requested indices;
                # retain the native terminal anchor rather than resampling time.
                require(mute and not audio and quality=="native","精确时间轴必须无音轨、原始导出")
                vf += [f"select='lt(n,{target-1})+eq(n,{frames-1})'","setpts=N/(24*TB)"]
            else:
                tempo=frames/target
                ratio=f"{target-1}/{frames-1}"
                vf += [f"select='eq(n,round(round(n*{ratio})*{frames-1}/{target-1}))'","setpts=N/(24*TB)"]
            say(f"STAGE 保留首尾帧 · {frames} → {target} 帧")
    if quality=="2x":
        require(w*h<=4096*2160, "2× 放大支持最高 4K 输入。")
        w,h=w*2,h*2
        vf.append(f"scale={w}:{h}:flags=lanczos")
    else:
        require(quality in ("native","1080","60","4k","fit24","fit60"),"导出格式不支持。")
        require(duration and length+0.045>=duration, "模型返回的帧数不足。")
        if quality in ("60","4k","fit60"):
            vf.extend(["tpad=stop_mode=clone:stop=3","minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"])
        if quality in ("fit24","fit60"):
            # Keep the full generated frame, including portrait and square shots.
            factor=min(1080/min(w,h),1920/max(w,h))
            w,h=max(2,2*round(w*factor/2)),max(2,2*round(h*factor/2))
            vf.extend([f"scale={w}:{h}:flags=lanczos","setsar=1"])
        elif quality!="native":
            w,h=(3840,2160) if quality=="4k" else (1920,1080)
            if data["width"]<data["height"]: w,h=h,w
            vf.extend([f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos:force_divisible_by=2",f"crop={w}:{h}","setsar=1"])
    args = ["-i",source]
    if audio: args += ["-i",audio]
    # Preserve the original encoded frames whenever no trim, interpolation or
    # scaling is needed. A packet trim cannot reliably stop on a B-frame.
    copy_video = (quality=="native" and abs(length-duration)<0.001
                  and data.get("avg_frame_rate") in ("24/1","24/1.0"))
    if copy_video and not audio and (not mute or not sound):
        say(f"STAGE 原始画质 · {w} × {h} · 直接保留音画")
        os.link(source,dest)
        say("RESULT " + str(dest))
        return
    args += ["-map","0:v:0"]
    if copy_video: args += ["-c:v","copy"]
    else: args += ["-vf",",".join(vf),"-c:v","libx264","-preset","fast","-crf",str(crf),"-pix_fmt","yuv420p"]
    if not mute and (audio or sound):
        args += ["-map",("1" if audio else "0")+":a:0","-c:a","aac","-b:a","256k"]
        if duration:
            effect=f"atempo={tempo:.8f}," if tempo!=1 and not audio else ""
            args += ["-af",effect+"asetpts=PTS-STARTPTS,apad"]
    if duration: args += ["-t",f"{duration:.8f}"]
    say(f"STAGE 导出 {w} × {h}")
    part = dest.with_name("encoding.mp4")
    ff(*args,"-movflags","+faststart",part)
    out, seconds, present = probe(part)
    require((out["width"],out["height"])==(w,h) and abs(seconds-(duration or length))<0.10, "成片尺寸或时长未通过检查。")
    require(present==bool(not mute and (audio or sound)), "成片音轨未通过检查。")
    if duration:
        rate = 60 if quality in ("60","4k","fit60") else 24
        require(abs(int(out["nb_frames"])-duration*rate)<=1, "成片帧数不符。")
    part.rename(dest)
    say("RESULT " + str(dest))

def host_model_lock_path():
    # Every new-version local project consumes the same unified memory/GPU.
    # Keep the persistent inode in Application Support, not a purgeable cache.
    return Path.home()/"Library/Application Support/Stargate/.model-resource.lock"


def project_model_lock_path():
    # A misplaced developer build must not silently create a second lock
    # while an older app is using the real project's legacy Pi-H3 lock.
    root = MODELS.parent
    if not MODELS.is_dir() and (root/".git").exists() and (root/"app/pipeline.py").is_file():
        raise ValueError("当前是源码工作目录，请重新打开并选择原模型项目。")
    return MODELS/".pih3.lock"


def legacy_model_lock_path(project):
    # The installed app can be opened with another project. Its original
    # project may still be used by an older release without the host lock.
    value=os.environ.get("STARGATE_LEGACY_MODELS")
    if not value:return None
    path=Path(value)/".pih3.lock"
    require(path.is_absolute(),"模型锁文件无效，请检查项目路径。")
    try:
        if path.resolve()==project.resolve():return None
        if path.samefile(project):return None
    except FileNotFoundError:pass
    except (OSError,RuntimeError) as exc:
        raise ValueError("无法访问模型锁目录，请检查项目路径、磁盘连接与写入权限。") from exc
    return path


def _take_model_lock(path, stack, create=True):
    try:
        # An explicitly chosen new project may not have a models directory yet.
        # Existing directories, links to external models and lock inodes stay put.
        flags=os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK
        if create:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            flags|=os.O_CREAT
        fd=os.open(path,flags,0o600)
    except OSError as exc:
        raise ValueError("无法访问模型锁目录，请检查项目路径、磁盘连接与写入权限。") from exc
    try:
        lock=stack.enter_context(os.fdopen(fd,"r+"))
    except BaseException:
        os.close(fd)
        raise
    require(stat.S_ISREG(os.fstat(lock.fileno()).st_mode),"模型锁文件无效，请检查项目路径。")
    try:
        # Match zsystem flock (POSIX F_SETLK). BSD flock would not interoperate.
        fcntl.lockf(lock,fcntl.LOCK_EX|fcntl.LOCK_NB,0,0,os.SEEK_SET)
    except OSError as exc:
        if exc.errno in (errno.EACCES,errno.EAGAIN):
            raise ValueError("另一个 Pi-H3 任务正在运行，请稍后重试。") from exc
        raise ValueError("无法取得模型锁，请检查项目路径、磁盘连接与写入权限。") from exc


# POSIX record locks are process-owned. A second thread in the same process
# must not reacquire and close a descriptor that releases the first lock.
_model_thread_lock=threading.Lock()


@contextmanager
def model_lock():
    # Acquire the very same project inode older versions and Pi-H3 scripts
    # use, then the per-user resource lock shared across new-version projects.
    # If either is busy, ExitStack releases every acquired descriptor.
    require(_model_thread_lock.acquire(blocking=False),"另一个 Pi-H3 任务正在运行，请稍后重试。")
    try:
        with ExitStack() as stack:
            project=project_model_lock_path()
            legacy=legacy_model_lock_path(project)
            if legacy:_take_model_lock(legacy,stack,create=False)
            _take_model_lock(project,stack)
            _take_model_lock(host_model_lock_path(),stack)
            yield
    finally:_model_thread_lock.release()
