"""Local shot lists, video presets, and non-destructive editing of work IDs."""
import json
import math
import re
import subprocess as sp
import tempfile
import threading
import time
import uuid
from fractions import Fraction
from pathlib import Path

import jobs
from materials import content_type, label
from pipeline import CLEAN, GIB, probe, require, room

# The service can run on a different port at each launch. Keep presets and
# favorites with the project's media catalog, never in origin-specific storage.
_edit_lock = threading.Lock()
_NAME = re.compile(r"\d{8}-\d{6}-[a-f0-9]{8}\.mp4")


def _library(body, assets):
    op = body["op"]
    with assets.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS shot_presets (title TEXT PRIMARY KEY, data TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS video_stars (name TEXT PRIMARY KEY)")
        if op == "save":
            title = label(body.get("title"), 60)
            data = body.get("data")
            require(isinstance(data, dict) and data.get("mode") in
                    ("t2v", "ref2v", "i2v", "flf2v", "viggle", "magi2", "diffusers_video") and
                    isinstance(data.get("model"), str) and isinstance(data.get("prompt"), str),
                    "预设缺少视频参数")
            if "board" in data:
                board = data["board"]
                require(isinstance(board, dict) and isinstance(board.get("rows"), list) and
                        len(board["rows"]) > 0 and
                        isinstance(board.get("prompts"), list) and len(board["prompts"]) > 0 and
                        all(isinstance(prompt, str) and len(prompt) <= 8000 for prompt in board["prompts"]) and
                        all(isinstance(row, dict) and type(row.get("prompt")) is int and
                            0 <= row["prompt"] < len(board["prompts"]) and type(row.get("checked")) is bool and
                            (not row.get("source") or content_type(row["source"]).startswith("video/"))
                            for row in board["rows"]), "分镜项目无效")
                if "portable_preset" in board:
                    import storyboard_bundle
                    portable=board["portable_preset"]
                    anchored=[row for row in board["rows"] if row.get("exact")]
                    require(bool(anchored) and all(type(row["exact"]) is dict and set(row["exact"])=={"fps","frames"} and
                            type(row["exact"]["fps"]) is int and type(row["exact"]["frames"]) is int and
                            2<=row["exact"]["frames"]<=360 for row in anchored),"便携分镜帧数无效")
                    fps=anchored[0]["exact"]["fps"];family=storyboard_bundle.preset(portable,fps)
                    require(all(row.get("bundleModel")==portable["model"] and row.get("bundleFamily")==family and
                            row["exact"]["fps"]==fps and row.get("carry")=="off" and type(row.get("anchorFrames")) is list and
                            2<=len(row["anchorFrames"])<=(5 if family=="ltx25" else 2) and
                            all(type(k) is dict and type(k.get("frame")) is int and type(k.get("path")) is str and
                                content_type(k["path"])=="image/png" for k in row["anchorFrames"]) for row in anchored),
                            "便携分镜的原始模型、时序或关键帧无效")
                    for row in anchored:
                        keys=row["anchorFrames"];frames=[k["frame"] for k in keys]
                        require(frames==sorted(set(frames)) and frames[0]==0 and frames[-1]==row["exact"]["frames"]-1 and
                                len({k["path"] for k in keys})==len(keys),"分镜时序锚点无效")
                    require(not board.get("relay"),"便携关键帧不允许全局跨镜接尾")
            # Presets restore creative settings, never the previous use/region approval.
            data={key:value for key,value in data.items() if not key.startswith("license_") and key not in ("cloud","cloud_render")}
            payload = json.dumps(data, ensure_ascii=False, allow_nan=False)
            require(len(payload.encode()) <= 120 * 1024, "预设超过 120 KiB")
            count = db.execute("SELECT COUNT(*) FROM shot_presets").fetchone()[0]
            require(count < 100 or db.execute("SELECT 1 FROM shot_presets WHERE title=?", (title,)).fetchone(),
                    "最多保存 100 份预设")
            db.execute("INSERT OR REPLACE INTO shot_presets VALUES(?,?)", (title, payload))
        elif op == "remove":
            db.execute("DELETE FROM shot_presets WHERE title=?", (label(body.get("title"), 60),))
        elif op == "star":
            name = body.get("name")
            require(isinstance(name, str) and _NAME.fullmatch(name) and type(body.get("on")) is bool,
                    "无效的收藏操作")
            if body["on"]:
                jobs.video_file(name)
                db.execute("INSERT OR IGNORE INTO video_stars VALUES(?)", (name,))
            else:
                db.execute("DELETE FROM video_stars WHERE name=?", (name,))
            return {"ok": True}
        return {"stars": [r[0] for r in db.execute("SELECT name FROM video_stars")],
                "presets": [dict(title=title, data=json.loads(data)) for title, data in
                            db.execute("SELECT title,data FROM shot_presets ORDER BY rowid DESC")]}


def _folders(body, assets):
    # Collections are metadata only. Never construct a filesystem path from a label.
    with assets.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS video_folders (name TEXT PRIMARY KEY, folder TEXT NOT NULL)")
        if body["op"] == "assign":
            names = body.get("names")
            require(isinstance(names, list) and 1 <= len(names) <= 128 and
                    all(isinstance(n, str) and _NAME.fullmatch(n) for n in names), "作品编号无效")
            folder = body.get("folder")
            if folder == "":
                db.executemany("DELETE FROM video_folders WHERE name=?", [(n,) for n in names])
            else:
                folder = label(folder, 60)
                for name in names:
                    jobs.video_file(name)
                db.executemany("INSERT OR REPLACE INTO video_folders VALUES(?,?)",
                               [(n, folder) for n in names])
        return dict(folders=dict(db.execute("SELECT name,folder FROM video_folders")))


def _source(body):
    require(("name" in body) != ("path" in body), "请选择一段视频")
    if "name" in body:
        return jobs.video_file(body["name"])
    require(content_type(body["path"]).startswith(("video/", "audio/")), "请使用视频或音频")
    return jobs.media(body["path"])


def _run(*args, timeout=300, cwd=None):
    process = sp.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror",
                      "-filter_threads", "2", *args], env=CLEAN, cwd=cwd, stderr=sp.PIPE,
                     stdout=sp.DEVNULL, timeout=timeout)
    require(process.returncode == 0,
            "无法处理视频 · " + process.stderr.decode("utf-8", "replace").strip()[-160:])


def _publish(out, mode, sources, duration, expect_audio, *, comparison=None, reframe=None):
    video, seconds, audio = probe(out)
    require(video and (audio or not expect_audio) and abs(seconds - duration) < .105,
            "导出时长或音轨检查失败")
    name = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    folder = jobs.HISTORY / name
    meta = dict(mode=mode, seconds=seconds, width=video["width"], height=video["height"], sources=sources)
    if comparison is not None:meta["comparison"]=comparison
    if reframe is not None:meta["reframe"]=camera_path(reframe)
    # Publish the movie last. No partially encoded work can appear in the gallery.
    folder.mkdir(mode=0o700)
    try:
        (folder / "job.json").write_text(json.dumps(meta), encoding="utf-8")
        out.rename(folder / "video.mp4")
    except Exception:
        (folder / "job.json").unlink(missing_ok=True)
        folder.rmdir()
        raise
    return {"name": name + ".mp4", **meta}


def _slice(body, assets, tmp):
    path = _source(body)
    video, duration, audio = probe(path)
    start, end = float(body["start"]), float(body["end"])
    require(0 <= start < end <= duration + .045 and start < duration, "截取范围超出素材")
    length = min(duration, end) - start
    timeout=max(300,math.ceil(length*2))
    source = ("-threads", "2", "-ss", str(start), "-i", path, "-t", str(length))
    if not video or (body.get("path") and content_type(body["path"]).startswith("audio/")):
        require(audio and body["op"] == "slice", "需要一段视频")
        out = tmp / "segment.wav"
        _run(*source, "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-vn", out,timeout=timeout)
    else:
        out = tmp / "segment.mp4"
        _run(*source, "-map", "0:v:0", "-map", "0:a:0?", "-vf", "fps=24,pad=ceil(iw/2)*2:ceil(ih/2)*2",
             "-threads", "3", "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out,timeout=timeout)
        if body["op"] == "excerpt":
            return _publish(out, "excerpt", [body.get("path") or body["name"]], length, audio)
    require(abs(probe(out)[1] - length) < .105, "截取时长检查失败")
    with out.open("rb") as f:
        return assets.receive(f, out.stat().st_size, out.suffix[1:], f"{start:g}–{end:g}s{out.suffix}")


def retarget_clip(name,raw,final,head):
    """Exact local crop/overlap removal of a verified generated clip."""
    fps=raw["fps"]
    require(head in (0,1) and final["frames"]==raw["frames"]-head
            and 0<final["width"]<=raw["width"] and 0<final["height"]<=raw["height"],"精确分镜裁剪无效")
    with _edit_lock,tempfile.TemporaryDirectory(dir=jobs.HISTORY,prefix=".retarget-") as scratch:
        out=Path(scratch)/"clip.mp4"
        filters=f"trim=start_frame={head}:end_frame={raw['frames']},setpts=N/({fps}*TB),crop={final['width']}:{final['height']},setsar=1"
        _run("-i",jobs.video_file(name),"-map","0:v:0","-vf",filters,"-frames:v",str(final["frames"]),"-an",
             "-threads","3","-c:v","libx264","-crf","14","-preset","fast","-pix_fmt","yuv420p","-movflags","+faststart",out)
        info,_,audio=probe(out)
        from fractions import Fraction
        require(int(info.get("nb_frames",0))==final["frames"] and Fraction(info["avg_frame_rate"])==fps
                and (info["width"],info["height"])==(final["width"],final["height"]) and not audio,"精确分镜裁剪核验失败")
        return _publish(out,"excerpt",[name],final["frames"]/fps,False)["name"]


def acting_note(observations):
    n=observations["requested"]
    if n<3 or observations["samples"]<max(3,n//2):return "有效画面不足，无法判断表演"
    motion="可见肢体动作" if observations["gesture"] else "肢体变化不明确"
    if observations["faces"]<max(3,n//2):return "面部样本不足，微表情无法判断 · "+motion
    regions=[word for key,word in (("eyes","眼部"),("mouth","口部"),("head","头部")) if observations[key]]
    return ("观察到"+"、".join(regions)+"变化" if regions else "表情变化较小，建议复看情绪转折")+ " · "+motion


def acting_review(name):
    # A diagnostic, never a semantic approval. Keep a successful render if
    # Vision cannot read the clip or the actor is too small or occluded.
    import pipeline as g
    try:
        proc=sp.run([g.BIN.with_name("StargateActing"),jobs.video_file(name)],stdin=sp.DEVNULL,
                    stdout=sp.PIPE,stderr=sp.DEVNULL,env=CLEAN,timeout=60,check=True)
        return acting_note(json.loads(proc.stdout))
    except (OSError,sp.SubprocessError,ValueError,KeyError,TypeError):
        return "表演抽检未完成，无法判断"


def camera_path(values):
    """Two source windows in percent. X/Y locate the window within the spare margin."""
    limits=((100,200),(0,100),(0,100))*2+((0,99),(1,100),(0,1))
    require(type(values) is list and len(values)==len(limits) and
            all(type(x) is int and lo<=x<=hi for x,(lo,hi) in zip(values,limits))
            and values[6]<values[7],"请检查构图轨迹的起止位置、缩放和时间范围")
    return list(values)


def camera_filter(values,frames):
    """Subpixel interpolation over the existing frames, with no frame-rate conversion."""
    z0,x0,y0,z1,x1,y1,start,end,smooth=camera_path(values)
    require(frames>=1,"无法确定镜头帧数")
    # perspective counts its input frames from one. The path uses zero-based indices.
    t=f"clip((100*(in-1)/{max(1,frames-1)}-{start})/{end-start},0,1)"
    if smooth:t=f"({t}*{t}*(3-2*{t}))"
    def edge(axis,a,b,side):
        left=(1-100/z0)*a/100+side*100/z0
        right=(1-100/z1)*b/100+side*100/z1
        return f"'{axis}*({left:.12f}+({right-left:.12f})*{t})'"
    fields=[]
    for k in range(4):
        fields.extend((f"x{k}="+edge("W",x0,x1,k%2),f"y{k}="+edge("H",y0,y1,k//2)))
    return "perspective="+":".join(fields)+":sense=source:eval=frame:interpolation=cubic"


def reframe_clip(name,values):
    """Finish one whole shot after segment joins and before the next shot takes its last frame."""
    source=jobs.video_file(name)
    info,seconds,audio=probe(source)
    frames=int(info.get("nb_frames",0))
    vf=camera_filter(values,frames)
    with _edit_lock,tempfile.TemporaryDirectory(dir=jobs.HISTORY,prefix=".camera-") as scratch:
        room(scratch,2*GIB+2*Path(source).stat().st_size)
        out=Path(scratch)/"camera.mp4"
        _run("-threads","2","-i",source,"-map","0:v:0","-map","0:a:0?","-vf",vf,
             "-fps_mode","passthrough","-threads","3","-c:v","libx264","-crf","13",
             "-preset","fast","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",out,
             timeout=max(300,math.ceil(seconds*5)))
        result,_,sound=probe(out)
        require(all(info[k]==result.get(k) for k in ("width","height","nb_frames")) and
                Fraction(info["avg_frame_rate"])==Fraction(result["avg_frame_rate"]) and audio==sound,
                "构图后帧数、帧率、画幅或音轨不符，已保留原镜头")
        return _publish(out,"reframe",[name],seconds,audio,reframe=values)["name"]


def merge_batch(names,continuous=()):
    # The storyboard queue owns read locks on every finished segment.
    # Keep manual library actions and their existing limits independent.
    with _edit_lock,tempfile.TemporaryDirectory(dir=jobs.HISTORY,prefix=".join-") as scratch:
        return _merge(names,Path(scratch),batch=True,continuous=continuous)


def _merge(names, tmp, *, batch=False, continuous=()):
    require(isinstance(names,list) and len(names)>=2,"按播放顺序选择至少两条作品")
    files = [jobs.video_file(n) for n in names]
    infos = [probe(path) for path in files]
    require(all(v and math.isfinite(d) and d > 0 for v, d, _ in infos), "请选择有效视频")
    first = infos[0][0]
    width, height = int(first["width"]), int(first["height"])
    require(0 < width*height <= 4096 * 2160, "合并支持最高 4K 输入")
    native_rate = Fraction(first.get("avg_frame_rate","24"))
    fps = 25 if batch and native_rate==Fraction(25,2) else round(native_rate)
    if fps not in ((16,24,25,30,60) if batch else (24,30,60)):
        fps = 24
    sound = any(a for _, _, a in infos)
    room(tmp, 4 * GIB + 2 * sum(Path(p).stat().st_size for p in files))
    # Normalize one clip at a time to bound RAM for long lists. PCM
    # intermediates keep AAC priming delays out of the individual cuts.
    manifest, duration = [], 0
    # Accumulate frame boundaries rather than AAC container durations. This
    # prevents independently rounded fractional cuts from drifting over time.
    edge=Fraction(0)
    for i, (path, (info, seconds, audio)) in enumerate(zip(files, infos)):
        if batch and str(info.get("nb_frames","")).isdigit():
            rate=Fraction(info["avg_frame_rate"])
            if rate>0:seconds=int(info["nb_frames"])/rate
        edge+=Fraction(str(seconds))*fps
        count=max(1,round(edge)-round(duration*fps)) if batch else max(1,round(seconds*fps))
        length=count/fps
        duration += length
        part = tmp / f"part{i}.mov"
        video_filter = (f"setpts=PTS-STARTPTS,fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease:"
                        f"force_divisible_by=2:flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                        f"tpad=stop_mode=clone:stop_duration=0.1,trim=duration={length:.8f}")
        if i and i in continuous:
            # Match only an actual motion continuation, never a deliberate cut.
            from longform import grade_filter,reference_frame
            prev=tmp/f"part{i-1}.mov"
            prior=int(probe(prev)[0]["nb_frames"])-1
            correction=grade_filter(reference_frame(prev,prior),reference_frame(path,0))
            if correction:video_filter+=","+correction
        extra = [] if audio or not sound else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio_opts = ["-an"]
        if sound:
            audio_opts = ["-map", "0:a:0" if audio else "1:a:0", "-ac", "2", "-ar", "48000", "-af",
                          f"asetpts=PTS-STARTPTS,apad,atrim=duration={length:.8f}", "-c:a", "pcm_s16le"]
        _run("-threads", "2", "-i", path, *extra, "-map", "0:v:0", "-vf", video_filter, *audio_opts,
             "-c:v", "libx264", "-threads", "3", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p",
             "-video_track_timescale", "48000", "-map_metadata", "-1", part,timeout=max(300,math.ceil(length*2)))
        manifest.append("file " + part.name + "\n")
        room(tmp, 4 * GIB + sum(p.stat().st_size for p in tmp.glob("*.mov")))
    playlist = tmp / "clips.txt"
    playlist.write_text("".join(manifest), encoding="ascii")
    out = tmp / "montage.mp4"
    _run("-f", "concat", "-safe", "1", "-i", playlist, "-c:v", "copy", "-c:a", "aac",
         "-b:a", "256k", "-movflags", "+faststart", out,timeout=max(300,math.ceil(duration)))
    return _publish(out, "montage", names, duration, sound)


def handle(body, assets):
    require(isinstance(body, dict), "分镜请求无效")
    op = body.get("op")
    if op in ("list", "save", "remove", "star"):
        return _library(body, assets)
    if op in ("folders", "assign"):
        return _folders(body, assets)
    if op == "detect":
        # Shared with the finishing panel, but accepts a validated upload ID too.
        from finishing import scenes
        path = _source(body)
        video, duration, _ = probe(path)
        require(video and math.isfinite(duration) and duration>0, "请选择有效的源视频")
        with _edit_lock:
            return scenes(path, duration, float(body.get("threshold", .29)))
    if op == "timings":
        # render.log is created once the video leaves the queue, unlike
        # job.json. Read file timestamps only. Skip imported or incomplete work.
        timings = {}
        for movie in sorted(jobs.HISTORY.glob("*/video.mp4"), reverse=True)[:128]:
            log = movie.with_name("render.log")
            name = movie.parent.name + ".mp4"
            if not _NAME.fullmatch(name) or movie.parent.is_symlink() or movie.is_symlink() or log.is_symlink():
                continue
            try:
                elapsed = movie.stat().st_mtime - log.stat().st_birthtime
                if 1 <= elapsed < 7 * 86400:
                    timings[name] = round(elapsed)
            except (OSError, AttributeError):
                continue
        return {"timings": timings}
    if op == "probe":
        video, seconds, audio = probe(_source(body))
        return dict(width=(video or {}).get("width"), height=(video or {}).get("height"), seconds=seconds, audio=audio)
    require(op in ("slice", "merge", "excerpt"), "未知分镜操作")
    with _edit_lock:
        room(jobs.HISTORY, 5 * GIB)
        with tempfile.TemporaryDirectory(dir=jobs.HISTORY, prefix=".edit-") as tmp:
            if op == "merge":
                return _merge(body.get("names"), Path(tmp))
            return _slice(body, assets, Path(tmp))
