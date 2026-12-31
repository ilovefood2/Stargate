"""Local worker for Stargate. One JSON request on stdin, line events on stdout."""
import bisect
import fcntl
import io
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
import uuid
import zipfile
from contextlib import ExitStack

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

def export(source,dest,quality,duration=None,audio=None,mute=False,crf=14,keep_end=False):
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

def model_lock():
    # Match zsystem flock (POSIX F_SETLK). On macOS an additional BSD
    # flock on the same file would reject our own POSIX lock.
    lock = (MODELS/".pih3.lock").open("a+")
    try:
        fcntl.lockf(lock,fcntl.LOCK_EX|fcntl.LOCK_NB,0,0,os.SEEK_SET)
    except BlockingIOError:
        lock.close()
        raise ValueError("另一个 Pi-H3 任务正在运行，请稍后重试。")
    return lock
