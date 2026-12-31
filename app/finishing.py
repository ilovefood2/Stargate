"""Non-destructive finishing. Accept only IDs in the local gallery and media catalog."""
import json
import math
from pathlib import Path
import re
import subprocess as sp
import tempfile
from fractions import Fraction

import jobs
from pipeline import CLEAN, GIB, probe, require, room, say
from storyboard import _edit_lock, _run, _publish


def media_info(name):
    path = Path(jobs.video_file(name))
    video, duration, sound = probe(path)
    require(video and math.isfinite(duration) and duration > 0, "无法读取视频")
    master = path.with_name("native.mp4")
    return path, dict(width=video["width"], height=video["height"],
                      seconds=duration, audio=sound, bytes=path.stat().st_size,
                      fps=round(float(Fraction(video["avg_frame_rate"])), 4),
                      master=not master.is_symlink() and master.is_file() and master.stat().st_size > 0)


def scenes(path, duration, threshold):
    require(.05 <= threshold <= .95, "场景阈值无效")
    r = sp.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-i", path,
                "-an", "-filter_threads", "2", "-vf",
                f"scale=320:-2,select='gt(scene,{threshold})',metadata=print:file=-",
                "-f", "null", "-"], env=CLEAN, capture_output=True, timeout=180)
    require(r.returncode == 0, "无法分析镜头")
    points = [0.]
    for t in re.findall(rb"pts_time:([0-9.]+)", r.stdout):
        sec = round(float(t), 4)
        if points[-1]+.2 <= sec <= duration-.2:
            points.append(sec)
    return dict(cuts=points+[duration])


def sound_edit(path, output, length, op, track=None, volume=1., mix=False):
    # Preserve the original video bitstream when changing only the soundtrack.
    args = ["-i", path]
    if op == "mute":
        args += ["-an", "-map", "0:v:0"]
    else:
        require(track and probe(track)[2] and 0 <= volume <= 3, "请选择有效的音轨和音量")
        args += ["-i", track]
        a = f"[1:a:0]asetpts=PTS-STARTPTS,volume={volume},apad"
        if mix:
            require(probe(path)[2], "原片没有音轨，请使用替换音轨")
            a += "[add];[0:a:0]asetpts=PTS-STARTPTS,apad[base];[base][add]amix=inputs=2:normalize=0,alimiter=limit=0.95:latency=1"
        args += ["-filter_complex", a+"[mixed]", "-map", "0:v:0", "-map", "[mixed]",
                 "-c:a", "aac", "-b:a", "256k", "-t", str(length)]
    _run(*args, "-c:v", "copy", "-movflags", "+faststart", output)


def pair_edit(body,seconds,rate,frames):
    """The edit interval is in the left video's timeline, before retiming."""
    def number(key,default):
        val=body.get(key,default)
        require(type(val) in (int,float) and math.isfinite(val),"请检查剪辑和音量参数")
        return float(val)
    start,end=number("start",0),number("end",seconds)
    speed,volume=number("speed",1),number("volume",1)
    mode=body.get("audio","source")
    require(0<=start<end<=seconds+.001,"请检查对比视频的入点和出点")
    require(.5<=speed<=2 and 0<=volume<=3,"倍速范围为 0.5–2，音量范围为 0–3")
    require(mode in ("source","work","replace","mix","mute"),"请选择对比视频的声音模式")
    first=math.floor(start*rate+.5)
    last=min(frames,math.floor(end*rate+.5))
    require(0<=first<last,"对比选段至少需要一帧")
    count=max(1,math.floor((last-first)/speed+.5))
    require(count/rate<=600,"对比视频最长 10 分钟")
    return dict(start_frame=first,end_frame=last,speed=speed,volume=volume,audio=mode,
                fps=str(rate),frames=count)


def pair_sound(args,filters,edit,body,src,original,offset,work_audio,source_audio,sources):
    """Emit at most one track. External audio starts at the selected in point."""
    mode=edit["audio"]
    if mode=="mute":return ["-an"]
    base=1 if source_audio and mode!="work" else 0 if work_audio else None
    if mode=="work":require(work_audio,"这条作品没有声音")
    if mode=="mix":require(base is not None,"没有可混合的原声，请使用替换")
    external=mode in ("replace","mix")
    if external:
        track=body.get("track")
        require(track,"请选择或导入音轨")
        path=jobs.media(track)
        require(probe(path)[2],"所选素材没有音轨")
        args.extend(["-i",path])
        sources.append(track)
    elif base is None:return ["-an"]
    rate=Fraction(edit["fps"])
    start=float(edit["start_frame"]/rate)
    duration=float((edit["end_frame"]-edit["start_frame"])/rate)
    length=float(edit["frames"]/rate)
    gain=edit["volume"]
    # Keep the original AAC packets for a complete, unmodified track.
    if not external and not start and not (base==1 and offset) and gain==1 and edit["speed"]==1:
        raw=sp.check_output(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
                             "stream=codec_name,duration,start_time","-of","json",original if base else src],
                            env=CLEAN,timeout=20)
        sound=json.loads(raw)["streams"][0]
        if (sound.get("codec_name")=="aac" and abs(float(sound.get("start_time") or 0))<.001
                and abs(float(sound.get("duration") or 0)-length)<.01):
            return ["-map",f"{base}:a:0","-c:a","copy"]

    def clip(index,begin,volume):
        filters.append(f"[{index}:a:0]aresample=48000,aformat=channel_layouts=stereo,"
                       f"asetpts=PTS-STARTPTS,atrim=start={begin}:duration={duration},asetpts=PTS-STARTPTS,"
                       f"volume={volume},apad,atrim=duration={duration}[a{index}]")
        return f"[a{index}]"
    if mode=="mix":
        inputs=clip(base,start,1)+clip(2,0,gain)
        chain=inputs+"amix=inputs=2:normalize=0,alimiter=limit=0.95:latency=1,"
    else:
        chain=clip(2,0,gain) if external else clip(base,start,gain)
    if edit["speed"]!=1:chain+=f"atempo={edit['speed']},"
    filters.append(chain+f"apad,atrim=duration={length},asetpts=PTS-STARTPTS[sound]")
    return ["-map","[sound]","-c:a","aac","-b:a","256k"]


def export_pair(name,src,info,tmp,body):
    """Read the associated original and its offset from the work, never from a client path."""
    meta=src.with_name("job.json")
    require(not meta.is_symlink() and meta.is_file(),"找不到作品记录")
    settings=json.loads(meta.read_text(encoding="utf-8"))
    source=settings.get("source_video")
    if not source and isinstance(settings.get("refs"),dict):
        videos=settings["refs"].get("videos")
        if isinstance(videos,list) and videos and isinstance(videos[0],dict):source=videos[0].get("video")
    require(source,"这条作品没有关联的源视频")
    original=jobs.media(source)
    start=float(settings.get("swap_start") or 0)
    right,length,has_audio=probe(original)
    require(right and 0<=start<length,"原视频时间范围无效")
    left,seconds,_=probe(src)
    require(left.get("avg_frame_rate") not in (None,"0/0"),"无法确认作品帧率")
    rate=Fraction(left["avg_frame_rate"])
    frames=int(left.get("nb_frames") or round(seconds*rate))
    require(rate>0 and frames>0,"无法确认作品的帧率和时长")
    w,h=info["width"],info["height"]
    # Use the same centered crop as the swap guide. Other reference videos
    # may have an unrelated aspect ratio, so fit them without stretching.
    crop=settings.get("mode")=="viggle"
    fit="increase" if crop else "decrease"
    box=f"crop={w}:{h}" if crop else f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    edit=pair_edit(body,seconds,rate,frames)
    count=edit["frames"]
    output_seconds=float(count/rate)
    align=body.get("align",False)
    smooth=body.get("smooth",False)
    solo=body.get("solo",False)
    require(all(type(val) is bool for val in (align,smooth,solo)) and
            (align or not (solo or smooth)),"请检查动作校准选项")
    args=["-i",src]
    if start:args+=["-ss",str(start)]
    args+=["-i",original]
    # Normalize time and geometry once for both the pose pass and the export.
    filters=["[0:v:0]setpts=PTS-STARTPTS,setsar=1[left]",
             f"[1:v:0]setpts=PTS-STARTPTS,fps={rate},scale={w}:{h}:force_original_aspect_ratio={fit}:"
             f"flags=lanczos:force_divisible_by=2:reset_sar=1,{box},setsar=1,"
             f"tpad=stop_mode=clone:stop_duration={seconds},trim=end_frame={frames}[right]"]
    trim=f"trim=start_frame={edit['start_frame']}:end_frame={edit['end_frame']},setpts=PTS-STARTPTS"
    timing=""
    if align:
        import motion_sync
        positions=motion_sync.analyze(args,filters,edit,w,h,tmp)
        timing,edit["alignment"]=motion_sync.map_filter(positions,rate,smooth,tmp)
        edit["solo"]=solo
    if timing or solo:
        if solo:filters.pop()  # Original is still available to the audio mixer.
        filters.append("[left]"+trim+(","+timing if timing else "")+"[retimed]")
        if solo:picture="[retimed]null"
        else:
            filters.append("[right]"+trim+"[reference]")
            picture="[retimed][reference]hstack=inputs=2:shortest=1"
    else:
        picture="[left][right]hstack=inputs=2:shortest=1,"+trim
    # User-selected speed applies equally to the aligned pair and its sound.
    if edit["speed"]!=1:
        picture+=(f",settb=AVTB,setpts=PTS/{edit['speed']},fps={rate}:eof_action=pass,"
                  f"tpad=stop_mode=clone:stop=3,trim=end_frame={count}")
    filters.append(picture+",format=yuv420p[pair]")
    sources=[name,source]
    audio=pair_sound(args,filters,edit,body,src,original,start,info["audio"],has_audio,sources)
    out=tmp/"pair.mp4"
    _run(*args,"-filter_complex",";".join(filters),"-map","[pair]",*audio,
         "-map_metadata","-1","-map_chapters","-1","-c:v","libx264","-crf","14","-preset","fast",
         "-threads","4","-r",str(rate),"-movflags","+faststart",out,timeout=3600 if smooth else 1800,cwd=tmp)
    result,_,sound=probe(out)
    require(result and (result["width"],result["height"])==(w if solo else 2*w,h) and
            int(result["nb_frames"])==count and Fraction(result["avg_frame_rate"])==rate and
            sound==(audio!=["-an"]), "同屏导出尺寸、帧数、帧率或音轨不匹配")
    return _publish(out,"finish",sources,output_seconds,sound,comparison=edit)


def handle(body, assets):
    name, op = body["name"], body["op"]
    src, info = media_info(name)
    if op == "info":
        return info
    seconds = info["seconds"]
    require(seconds <= 600, "请选择 10 分钟以内的作品")
    with _edit_lock, tempfile.TemporaryDirectory(dir=jobs.HISTORY, prefix=".finish-") as folder:
        room(jobs.HISTORY, 3 * GIB)
        tmp = Path(folder)
        if op == "pair":
            return export_pair(name,src,info,tmp,body)
        if op == "scenes":
            return scenes(src, seconds, float(body.get("threshold", .29)))
        if op == "frame":
            t = float(body["time"])
            require(0 <= t <= seconds+.05, "帧时间无效")
            # Seek to the start of the displayed frame, including a paused final frame.
            n = min(round(seconds*info["fps"])-1, math.floor(t*info["fps"]+1e-5))
            t = max(0, (n-.01)/info["fps"])
            out = tmp/"frame.png"
            _run("-ss", str(t), "-i", src, "-map", "0:v:0", "-frames:v", "1", "-update", "1", out)
        elif op == "audio":
            require(info["audio"], "原片没有音轨")
            out = tmp/"audio.wav"
            _run("-i", src, "-vn", "-ar", "48000", "-ac", "2", out)
        elif op == "material":
            out = src
        elif op in ("mute", "replace", "mix", "speed"):
            out = tmp/"video.mp4"
            sources = [name]
            if op == "speed":
                speed = float(body["speed"])
                require(.5 <= speed <= 2 and seconds/speed <= 600, "变速范围为 0.5–2 倍，输出最长 10 分钟")
                track = ["-af", f"atempo={speed}", "-c:a", "aac", "-b:a", "256k"] if info["audio"] else ["-an"]
                _run("-i", src, "-vf", f"setpts=(PTS-STARTPTS)/{speed},fps={info['fps']}",
                     *track, "-c:v", "libx264", "-crf", "14", "-threads", "3", "-pix_fmt", "yuv420p",
                     "-movflags", "+faststart", out)
                seconds /= speed
            else:
                track = None
                if op != "mute":
                    track = jobs.media(body["track"])
                    sources.append(body["track"])
                sound_edit(src, out, seconds, op, track, float(body.get("volume", 1.)), op=="mix")
            return _publish(out, "finish", sources, seconds,
                            info["audio"] if op=="speed" else op!="mute")
        else:
            raise ValueError("未知后期操作")
        require(out.is_file() and out.stat().st_size, "未提取到可用素材")
        with out.open("rb") as stream:
            return assets.receive(stream, out.stat().st_size, out.suffix[1:], name[:-4]+"-"+out.name)


def configure(spec, params):
    kind = params.get("finish_op")
    if not kind:
        return
    require(kind in ("extend", "dub") and spec["backend"]=="metal" and not spec.get("swap")
            and not spec.get("soundtrack") and not spec.get("mute"), "续写或配音需要 Metal 和生成音轨")
    source, info = media_info(params["finish_source"])
    require(info["seconds"] <= 600, "原片过长")
    spec.update(finish_op=kind, source_movie=str(source), source_duration=info["seconds"])
    if kind=="dub":
        require(spec["mode"]=="ref2v" and .2 <= info["seconds"] <= 15.05 and
                abs(spec["seconds"]-info["seconds"]) < .05 and len(spec["videos"])==1, "配音需要不超过 15 秒的原片")
        spec["quality"]="native"
    else:
        overlap = int(params.get("overlap", 39))
        if params.get("extend_only"):
            require(params["extend_only"] is True and not params.get("extend_source_size") and
                    abs(info["width"]/info["height"]/(spec["width"]/spec["height"])-1)<.04,
                    "逐镜衔接请保持与上一镜相同的画幅")
            spec["extend_only"]=True
        require(spec["mode"] in ("t2v","ref2v") and overlap in (22,39,56,90)
                and info["seconds"]*24 >= overlap+1, "请缩短衔接帧数，或选择更长的原片")
        total = round(spec["seconds"]*24)+overlap
        require(.5<=spec["seconds"]<=20, "续写时长需在 0.5–20 秒之间")
        if params.get("extend_source_size"):
            w,h=info["width"],info["height"]
            require(w%2==h%2==0 and max(w,h)<=4096 and w*h<=4096*2160,
                    "原片尺寸须为偶数且不超过 4K，请取消保留原片尺寸")
            spec["join_size"]=(w,h)
        if total>362:
            require(not spec.get("refine") and not params.get("longform"),"分窗续写不能叠加二采或长视频")
            spec["extend_windows"]=total
        spec.update(overlap=overlap, frames=min(362,total+(5-total)%17))


def extend_windows(spec, dest, tmp, metal):
    """Include the source overlap in the first window only. Stitch once at the end."""
    import longform
    count=spec["extend_windows"]
    overlap=spec["overlap"]
    parts=list(longform.windows(count,362,overlap))
    batch=dict(spec,frames=count,seconds=count/24,
               longform=dict(parts=parts,prompts=[spec["prompt"]],follow=False))
    batch.pop("finish_op")
    longform.render(batch,dest,tmp,metal)
    complete(spec,dest,tmp)


def prepare(spec, model, tmp, env):
    if spec.get("finish_op")!="extend" and not spec.get("pin_source"):
        return
    say("STAGE 编码上个镜头的画面与声音")
    target=tmp/"tail.safetensors"
    jobs.g.run([jobs.g.BIN.with_name("StargateMedia"),"tail",model,spec["source_movie"],
                str(spec["width"]),str(spec["height"]),str(spec["overlap"]),target,
                jobs.g.BIN.parent.parent/"Resources"])
    env.update(STARGATE_RENDER_CONTINUE_LATENT=str(target), STARGATE_RENDER_OVERLAP=str(spec["overlap"]))


def complete(spec, dest, tmp):
    if not spec.get("finish_op"):
        return
    src=spec["source_movie"]
    new=dest/"native.mp4"
    duration=spec["source_duration"]
    if spec["finish_op"]=="dub":
        say("STAGE 保留原片视频流，替换为生成的声音")
        sound_edit(src, tmp/"dub.mp4", duration, "replace", new)
        (tmp/"dub.mp4").replace(new)
        spec.update(seconds=duration, dub_copy=True)
        return
    if spec.get("extend_only"):
        n=round(spec["seconds"]*24)
        skip=spec["overlap"]
        say(f"STAGE 承接 {skip} 帧 · 仅保存新增 {n} 帧")
        jobs.g.ff("-i",new,"-map","0:v:0","-map","0:a:0",
                  "-vf",f"fps=24,trim=start_frame={skip}:end_frame={skip+n},setpts=PTS-STARTPTS",
                  "-af",f"aresample=48000,apad,atrim=start_sample={skip*2000}:end_sample={(skip+n)*2000},asetpts=PTS-STARTPTS",
                  "-threads","3","-c:v","libx264","-crf","13","-c:a","aac","-b:a","256k",tmp/"shot.mp4")
        v,d,a=probe(tmp/"shot.mp4")
        require(v and a and int(v["nb_frames"])==n and abs(d-n/24)<.045,"分镜衔接帧数或音轨校验失败")
        (tmp/"shot.mp4").replace(new)
        return
    say("STAGE 去除重叠帧，衔接原片与续写")
    w,h=spec.get("join_size",(spec["width"],spec["height"]))
    say(f"STAGE 续写画布 {spec['width']} × {spec['height']} · 拼接 {w} × {h}")
    start=spec["overlap"]/24
    seconds=spec["seconds"]
    base=round(duration*24)/24
    scale=f"fps=24,scale={w}:{h}:flags=lanczos:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=yuv420p"
    original="fps=24,setsar=1,format=yuv420p" if spec.get("join_size") else scale
    def audio(path, idx, t, length):
        channel=f"[{idx}:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad" if probe(path)[2] else "anullsrc=r=48000:cl=stereo"
        return f"{channel},atrim=start={t}:duration={length},asetpts=PTS-STARTPTS[a{idx}]"
    graph=";".join([f"[0:v]{original},trim=duration={base},setpts=PTS-STARTPTS[v0]",
                    f"[1:v]{scale},trim=start_frame={spec['overlap']}:end_frame={spec['overlap']+round(seconds*24)},setpts=PTS-STARTPTS[v1]",
                    audio(src,0,0,base), audio(new,1,start,seconds),
                    "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]"])
    jobs.g.ff("-i",src,"-i",new,"-filter_complex",graph,"-map","[v]","-map","[a]",
              "-threads","3","-c:v","libx264","-crf","14","-c:a","aac","-b:a","256k",tmp/"join.mp4")
    video,duration,has_audio=probe(tmp/"join.mp4")
    require(video and (video["width"],video["height"])==(w,h) and has_audio
            and abs(duration-base-seconds)<.045,"续写尺寸、音轨或时长校验失败")
    (tmp/"join.mp4").replace(new)
    spec.update(seconds=base+seconds)
