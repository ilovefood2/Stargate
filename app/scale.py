"""Native temporal upscaling on the shared video queue, with bounded RGB buffers."""
from fractions import Fraction
from pathlib import Path
import os
import stat
import subprocess as sp
import tempfile
import time

import model_paths as mp
import pipeline as g
from pipeline import GIB, require, say


# Cache selection stays within the current project. Originals, checkpoints,
# download parts, retained masters and user media never enter this list.
CACHE_NAMES=("swiftvr.h3vc","swiftvr.h3vc.partial")
CACHE_HEADER=b"H3VC\x01\x00\x00\x00\x01\x00\x00\x00"


def cache_roots():
    return {"runtime":g.RUNTIME,"project":g.ROOT/"StargateCache"}


def cache_path():
    settings=g.RUNTIME/"cache-location.txt"
    require(not settings.is_symlink(),"缓存设置路径无效")
    key=settings.read_text().strip() if settings.is_file() else "runtime"
    require(key in cache_roots(),"缓存设置无效")
    folder=cache_roots()[key]
    require(folder.parent==g.ROOT and not folder.is_symlink(),"缓存目录无效")
    return folder/CACHE_NAMES[0]


def cache_file(path):
    data=path.lstat()
    require(stat.S_ISREG(data.st_mode) and data.st_nlink==1,"缓存文件无效")
    with path.open("rb") as stream:
        require(stream.read(len(CACHE_HEADER))==CACHE_HEADER,"无法识别 SwiftVR 缓存文件")
    return data


def manage_cache(body):
    roots=cache_roots()
    if set(body)=={"location"}:
        require(body["location"] in roots and not roots[body["location"]].is_symlink(),"缓存目录无效")
        require(not g.RUNTIME.is_symlink(),"缓存目录无效")
        g.RUNTIME.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=g.RUNTIME,mode="w",delete=False) as stream:
            stream.write(body["location"])
        os.replace(stream.name,g.RUNTIME/"cache-location.txt")
    elif body:
        key,name=body.get("root"),body.get("name")
        require(key in roots and name in CACHE_NAMES and not roots[key].is_symlink(),"缓存位置无效")
        item=roots[key]/name
        data=cache_file(item)
        require(body.get("version")==f"{data.st_ino}-{data.st_mtime_ns}-{data.st_size}","缓存已变化，请刷新")
        helper=g.BIN.with_name("StargateTrash")
        r=sp.run([helper,"--cache",name],cwd=item.parent,env=g.CLEAN,stdin=sp.DEVNULL,capture_output=True,text=True)
        require(not r.returncode,"无法将缓存移至废纸篓")
    location=cache_path().parent
    items=[]
    for key,folder in roots.items():
        if folder.is_symlink():continue
        for name in CACHE_NAMES:
            try:data=cache_file(folder/name)
            except (OSError,ValueError):continue
            items.append(dict(root=key,name=name,bytes=data.st_size,
                              version=f"{data.st_ino}-{data.st_mtime_ns}-{data.st_size}"))
    return dict(items=items,path=str(location),location=next(key for key,value in roots.items() if value==location))


def resolve(p, video_file, *, remote=False):
    slot = p.get("scale_model")
    require(slot in ("swiftvr", "seedvr2"), "请指定 SwiftVR 或 SeedVR2")
    factor = p.get("factor", 2)
    window = p.get("scale_window", 9)
    require(type(factor) in (int, float) and factor in (1.5, 2, 3, 4), "放大倍率无效")
    require(type(window) is int and window in (5, 9, 17), "请选择有效的时间窗口")
    model = mp.path(mp.read(), slot)
    if not remote or slot in mp.read():mp.inspect(slot, model)
    source = video_file(p.get("source_video"))
    info, duration, audio = g.probe(source)
    require(info and 0 < duration <= 600, "请选择 10 分钟以内的作品")
    require(not any(int(side.get("rotation", 0)) % 360 for side in info.get("side_data_list", [])),
            "请先通过成片工具截取并规范方向")
    w, h = int(info["width"]), int(info["height"])
    ow, oh = (2 * round(d * factor / 2) for d in (w, h))
    require(min(w, h) >= 16 and min(ow, oh) >= 64 and max(ow, oh) <= 4096 and ow * oh <= 4096 * 2160,
            "超出 4K 范围，请降低倍率或使用未放大的原片")
    try:
        rate = Fraction(info.get("avg_frame_rate", "0"))
        count = int(info.get("nb_frames", 0))
    except (TypeError, ValueError, ZeroDivisionError):
        raise ValueError("原片帧率或帧数无效") from None
    require(1 <= count <= 36000 and 1 <= rate <= 60 and abs(duration - count / rate) < .06,
            "无法确认原片帧数和帧率")
    p.update(width=ow, height=oh, seconds=duration, sources=[p["source_video"]])
    return dict(mode="metal_scale", backend="metal_scale", model=str(model), slot=slot,
                source=source, seconds=duration, frames=count, fps=str(rate), audio=audio,
                w=w, h=h, width=ow, height=oh, window=window)


def _guard(folder):
    from resource_guard import pressure_level, CRITICAL
    require(pressure_level() != CRITICAL, "资源保护已停止任务 · macOS 内存压力已达危急级别")
    g.room(folder, 4*GIB)


def _stream(s, out, binary, cache):
    """ffmpeg → native session → ffmpeg, without storing raw frames on disk."""
    ff = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
          "-filter_threads", "2"]
    decode = [*ff, "-i", s["source"], "-map", "0:v:0", "-fps_mode", "passthrough",
              "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    worker = [binary, s["slot"], s["model"], binary.parent.parent/"Resources"/"h3_shaders.metal",
              cache, *(str(s[k]) for k in ("w", "h", "width", "height", "frames", "window"))]
    encode = [*ff, "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size",
              f"{s['width']}x{s['height']}", "-framerate", s["fps"], "-i", "pipe:0",
              "-i", s["source"], "-map", "0:v:0", "-map", "1:a:0?", "-c:a", "copy",
              "-c:v", "libx264", "-threads", "4", "-preset", "fast", "-crf", "14",
              "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-n", out]
    procs = []
    with tempfile.TemporaryFile() as errors:
        def start(cmd, **kwargs):
            proc = sp.Popen(cmd, env=g.CLEAN, **kwargs)
            procs.append(proc)
            return proc
        try:
            g.check_stop()
            writer = start(encode, stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=errors)
            reader = start(decode, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=errors)
            proc = start(worker, stdin=reader.stdout, stdout=writer.stdin, stderr=sp.PIPE)
            g.child = proc
            writer.stdin.close()
            reader.stdout.close()
            g.check_stop()
            last = ""
            next_check = 0
            for raw in proc.stderr:
                last = raw.decode("utf8","replace").strip()
                if last:
                    say(last)
                g.check_stop()
                if time.monotonic() >= next_check:
                    _guard(out.parent)
                    next_check = time.monotonic() + 1
            rc = proc.wait(timeout=10)
            g.check_stop()
            require(not rc, last or "Metal 视频放大失败")
            if reader.wait(timeout=30) or writer.wait(timeout=120):
                errors.seek(0)
                raise ValueError("FFmpeg · " + errors.read()[-300:].decode("utf8","replace"))
        finally:
            g.child = None
            for child in reversed(procs):
                if child.poll() is None:
                    child.kill()
                child.wait()
                for pipe in (child.stdin, child.stdout, child.stderr):
                    if pipe:
                        pipe.close()


def render(s, dest):
    binary = g.BIN.with_name("StargateScale")
    cache = cache_path()
    require(binary.is_file(), "缺少 StargateScale，请更新应用")
    with g.model_lock(), tempfile.TemporaryDirectory(prefix=".scale-", dir=dest) as tmp:
        g.room(dest, 5*GIB + 2*Path(s["source"]).stat().st_size)
        _guard(dest)
        if s["slot"] == "swiftvr":
            cache.parent.mkdir(exist_ok=True)
            for path in (cache,Path(str(cache)+".partial")):
                if path.exists() or path.is_symlink():cache_file(path)
            g.room(cache.parent,16*GIB)
        say(f"STAGE Metal · {s['slot']} · {s['width']} × {s['height']} · {s['frames']} frames")
        out = Path(tmp)/"out.mp4"
        _stream(s, out, binary, cache)
        g.check_stop()
        info, duration, audio = g.probe(out)
        require(info and (info["width"], info["height"]) == (s["width"], s["height"]) and
                int(info.get("nb_frames", 0)) == s["frames"] and
                abs(duration - s["seconds"]) < .06 and audio == s["audio"], "放大结果帧数、时长或音轨不符")
        out.rename(dest/"video.mp4")
