"""Windowed H3 rendering, with optional persistent timeline caches on Metal."""
from pathlib import Path
import re
import os
import errno
import shutil
import tempfile

import pipeline as g
from pipeline import GIB, ff, probe, require, say

WINDOWS = (90, 141, 192, 243, 362)
OVERLAPS = (5, 22, 39, 56)


def windows(count, limit, overlap):
    """Timeline start, model frame count, usable local end, shared prefix."""
    start = 0
    while start < count:
        end = min(count-start, limit)
        yield start, end+(5-end)%17, end, overlap if start else 0
        if start+end == count:
            break
        start += end-overlap


def _video_slots(s,p,parts,prompts,follow):
    if s["mode"]!="ref2v":return None
    refs=p.get("refs",{}).get("videos",[])
    if not any("windows" in row for row in refs):
        return None
    require(len(refs)==len(s["videos"]), "参考视频与窗口列表不匹配")
    slots=[[] for _ in parts]
    for i,row in enumerate(refs):
        if "windows" in row:
            indices=row["windows"]
            require(isinstance(indices,list) and indices and
                    all(type(n) is int and 0<=n<len(parts) for n in indices)
                    and len(set(indices))==len(indices),
                    f"Video {i+1} 的窗口编号须为 0–{len(parts)-1}，且不能重复")
            require(i or not follow or len(indices)==len(parts),"跟随时间轴的主参考视频必须保留在全部窗口")
        else:
            indices=range(len(parts))
        for n in indices:slots[n].append(i)
    regular=len(s["images"])>len(s.get("prompt_only_images",[]))
    bound=[i for i,(_,a) in enumerate(s["videos"]) if a]
    mapped=[]
    for n,used in enumerate(slots):
        require(regular or used,f"窗口 {n} 需要至少一张普通参考图或一段视频")
        # Saved prompts always use original asset IDs. Qwen enumerates each
        # active media type densely, with bound tracks before standalone audio.
        tracks=[k+1 for k,i in enumerate(bound) if i in used]
        tracks.extend(len(bound)+k+1 for k in range(len(s["sounds"])))
        ids={"video":[i+1 for i in used],"audio":tracks,"picture":list(range(1,len(s["images"])+1))}
        def tag(m):
            kind=m[1].lower()
            old=m[2].strip()
            require(old.isascii() and old.isdigit() and len(old)<=2 and int(old) in ids[kind],
                    f"窗口 {n} 的 {m[0]} 未启用或编号无效，请检查对应提示词")
            return f"<{kind.title()} {ids[kind].index(int(old))+1}>"
        prompt=prompts[n] if len(prompts)>1 else prompts[0]
        pattern=r"<\s*(video|picture|audio)(?=\s|\d|>|$)"
        require(not re.search(pattern+r"[^<>]*(?=<|$)",prompt,flags=re.I),
                f"窗口 {n} 存在未闭合的素材标签")
        mapped.append(re.sub(pattern+r"([^<>]*)>",tag,prompt,flags=re.I))
    prompts[:]=mapped
    return slots


def _select_videos(s,part,n):
    slots=s["longform"].get("video_slots")
    if slots is None:return
    indices=slots[n]
    # _part may already have cut the first guide to the timeline.
    part["videos"]=[part["videos"][i] for i in indices]
    if s.get("video_caps"):part["video_caps"]=[s["video_caps"][i] for i in indices]
    samples=s.get("reference_samples",{})
    sizes={key:v for key,v in samples.items() if not key.startswith("BOUND")}
    for new,old in enumerate(indices):
        if f"BOUND{old}" in samples:sizes[f"BOUND{new}"]=samples[f"BOUND{old}"]
    part["reference_samples"]=sizes
    say("STAGE 参考视频 · "+(", ".join(f"Video {i+1}" for i in indices) or "本窗不使用视频"))


def aligned_frames(count,opts,mode):
    if opts.get("chain") and opts.get("loop"):
        count=max(374,min(14399,17*((count+8)//17)))
    # Every window and overlap is 5 mod 17. Align the whole FLF timeline
    # so the final anchor actually lands on the last retained output frame.
    if mode=="flf2v":
        count = min(5 + 17*((14400-5)//17), 5 + 17*((count-5+8)//17))
    return count


def configure(s, p, *, allow_short=False):
    opts = p["longform"]
    require(isinstance(opts,dict) and s["mode"] in ("t2v","ref2v","i2v","flf2v")
            and s["backend"]=="metal" and not any(s.get(k) for k in ("swap","refine","finish_op")),
            "长视频请使用原生 Metal，关闭换人、潜空间二次精修和其他后期操作")
    limit, overlap = opts.get("window"), opts.get("overlap")
    require(type(limit) is int and limit in WINDOWS and type(overlap) is int and overlap in OVERLAPS,
            "长视频窗口或重叠帧数无效")
    require(p.get("duration_mode") != "auto", "长视频需指定时长")
    count = round(s["seconds"]*24)
    require((21 if allow_short else 360) < count <= 14400, "长视频需超过 15 秒，最长 600 秒")
    count = aligned_frames(count,opts,s["mode"])
    parts = list(windows(count,limit,overlap))
    prompts = [v.strip() for v in s["prompt"].split("||")]
    require(all(prompts) and len(prompts) in (1,len(parts)),
            f"需要一条通用提示词或 {len(parts)} 条窗口提示词，用 || 分隔")
    follow=opts.get("follow",False)
    require(type(follow) is bool, "参考视频时间模式无效")
    # A short character reference may be intentionally reused in each window.
    # In timeline mode require a full-length guide before consuming GPU time.
    sources=[]
    if follow:
        require(s.get("videos"), "沿时间轴参考需要一段视频")
        sources.extend(path for path in s["videos"][0] if path)
    if s.get("soundtrack"):
        sources.append(s["soundtrack"])
    for path in sources:
        require(probe(path)[1]+.045>=count/24, "主参考视频或指定音轨短于长视频时长")
    s.update(seconds=count/24,frames=count,longform=dict(parts=parts,prompts=prompts,follow=follow))
    if opts.get("match_grade") is True:s["longform"]["match_grade"]=True
    slots=_video_slots(s,p,parts,prompts,follow)
    if slots is not None:s["longform"]["video_slots"]=slots
    p.update(seconds=count/24,length=count,duration_mode="manual")


def _part(s, part, start, frames, work):
    def sound(source, number):
        wav=work/f"audio{number}.wav"
        ff("-ss",str(start/24),"-i",source,"-map","0:a:0","-ac","2","-ar","48000",
           "-af","apad","-t",str(frames/24+.125),wav)
        return str(wav)

    if s["longform"]["follow"]:
        movie,audio=s["videos"][0]
        guide=work/"timeline.mp4"
        ff("-ss",str(start/24),"-i",movie,"-map","0:v:0","-an",
           "-vf","fps=24,setsar=1,tpad=stop_mode=clone:stop=18",
           "-frames:v",str(frames),"-c:v","libx264","-pix_fmt","yuv420p","-crf","13",guide)
        part["videos"]=[(guide,sound(audio,1) if audio else None),*s["videos"][1:]]
    if s.get("soundtrack"):
        part["soundtrack"]=sound(s["soundtrack"],0)


def reference_frame(movie,index):
    """A reduced YUV sample for the first/last retained frame of a continuous take."""
    import subprocess as sp
    side=64
    r=sp.run(["ffmpeg","-nostdin","-v","error","-threads","2","-i",str(movie),
              "-vf",f"select='eq(n,{index})',scale={side}:{side}:flags=area,format=yuv444p",
              "-frames:v","1","-an","-f","rawvideo","pipe:1"],capture_output=True,env=g.CLEAN,timeout=90)
    n=side*side
    require(r.returncode==0 and len(r.stdout)==3*n,"无法读取分窗接点")
    return [r.stdout[i*n:(i+1)*n] for i in range(3)]


def grade_filter(before,after):
    """Match exposure/colour only when both edge frames depict the same shot."""
    import statistics
    coeff=[]
    for index,(target,source) in enumerate(zip(before,after)):
        # Reject displaced subjects and moving highlights using robust percentiles.
        x,y=sorted(source),sorted(target)
        lo,hi=len(x)//10,len(x)*9//10
        spread=x[hi]-x[lo]
        slope=max(.60,min(1.5,(y[hi]-y[lo])/spread)) if spread>=16 else 1.
        def offset(raw):
            center=0 if index==0 else (1-slope)*128
            return max(center-36,min(center+36,raw))
        bias=offset(statistics.median(b-a*slope for a,b in zip(source,target)))
        # Refine the fit using only pixels agreeing with the initial global transform.
        kept=[(a,b) for a,b in zip(source,target) if abs(a*slope+bias-b)<14]
        if index==0 and len(kept)<len(x)*.8:return ""
        if len(kept)>=len(x)*.7:
            mx=sum(a for a,b in kept)/len(kept)
            my=sum(b for a,b in kept)/len(kept)
            var=sum((a-mx)**2 for a,b in kept)
            if var>len(kept)*60:
                slope=max(.6,min(1.5,sum((a-mx)*(b-my) for a,b in kept)/var))
                bias=offset(my-slope*mx)
        coeff.append((slope,bias))
    def gap(correct):
        return sum(sum(abs(b-(a*m+c if correct else a)) for a,b in zip(x,y))/len(x)
                   for y,x,(m,c) in zip(before,after,coeff))
    if gap(False)<4 or gap(True)>.80*gap(False):return ""
    return "lutyuv="+":".join(f"{k}='clip(val*{m:.7f}+({c:.7f}),0,255)'" for k,(m,c) in zip("yuv",coeff))


def _trim(source, path, skip, end, crf, match=False):
    # Each encoded segment carries exactly 2000 PCM samples per retained
    # frame. Encode AAC only once after joining, avoiding repeated priming.
    info, _, has_audio=probe(source)
    require(info and int(info.get("nb_frames",0))>=end, "窗口画面不完整")
    correction=""
    if match and skip:
        prev=path.with_name("shot"+str(int(path.stem[4:])-1)+".mov")
        last=int(probe(prev)[0]["nb_frames"])-1
        correction=grade_filter(reference_frame(prev,last),reference_frame(source,skip))
        if correction:say("STAGE 同一长镜 · 匹配分窗曝光与色彩")
    extra=[] if has_audio else ["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
    ff("-threads","2","-i",source,*extra,"-map","0:v:0","-map","0:a:0" if has_audio else "1:a:0",
       "-vf",f"trim=start_frame={skip}:end_frame={end},setpts=PTS-STARTPTS"+(","+correction if correction else ""),
       "-af",f"aresample=48000,apad,atrim=start_sample={skip*2000}:end_sample={end*2000},asetpts=N/SR/TB",
       "-ac","2","-c:a","pcm_s16le","-c:v","libx264","-pix_fmt","yuv420p","-preset","fast",
       "-crf",str(crf),"-threads","3","-video_track_timescale","48000",path)


def _cache_link(src,dst):
    # The work folder and checkpoints may be on different volumes.
    try:
        os.link(src,dst)
    except OSError as exc:
        if exc.errno not in (errno.EXDEV,errno.ENOTSUP,errno.EPERM):raise
        with tempfile.TemporaryDirectory(dir=dst.parent) as d:
            partial=Path(d)/"copy"
            shutil.copyfile(src,partial)
            os.replace(partial,dst)


def render(s,dest,tmp,metal,*,collect=False):
    if s.get("chain"):
        import takes
        require(not collect,"镜头树仅在本机 Metal 可用")
        return takes.render(s,dest,tmp,metal)
    cfg=s["longform"]
    parts=cfg["parts"]
    previous=None
    playlist=[]
    crf=min(s.get("crf",14),13)
    disk_rate=32 if crf==0 else 12 if crf<10 else 6
    g.room(dest,5*GIB + int(s["seconds"]*1024**2*disk_rate))
    folder=None
    joint=s.get("join_mode") in ("warmup","average")
    if joint:
        import metal_passes
        for i,video in metal_passes.joint(s,tmp,metal):
            clip=tmp/f"shot{i}.mov"
            _trim(video,clip,parts[i][3],parts[i][2],crf)
            playlist.append("file "+clip.name+"\n")
    elif s.get("save_steps") and not collect:
        import jobs,take_latent
        folder=jobs.step_path(s).with_suffix(".windows")
        require(not folder.is_symlink(),"无效的分窗缓存")
        folder.mkdir(mode=0o700,exist_ok=True)
        require(all(not x.is_symlink() for x in folder.iterdir()),"断点目录包含链接")
    for i,(start,frames,end,skip) in enumerate([] if joint else parts):
        g.check_stop()
        g.room(dest,4*GIB)
        say(f"STAGE 长视频 · {i+1}/{len(parts)} · {(start+skip)/24:.2f}–{(start+end)/24:.2f} s · {skip} 帧衔接")
        if folder:
            cached=folder/f"shot{i}.mov"
            tail=folder/f"tail{i}.h3lt"
            if cached.is_file():
                info,seconds,sound=probe(cached)
                require(info and int(info["nb_frames"])==end-skip and sound,"分窗断点损坏")
                if i+1<len(parts):
                    take_latent.check(tail,s["width"],s["height"],frames)
                    previous=tail
                _cache_link(cached,tmp/cached.name)
                playlist.append("file "+cached.name+"\n")
                say(f"PROGRESS 断点复用窗口 {i+1}/{len(parts)}")
                continue
        with tempfile.TemporaryDirectory(dir=tmp,prefix="long-") as directory:
            work=Path(directory)
            prompt=cfg["prompts"][i] if len(cfg["prompts"])>1 else cfg["prompts"][0]
            part=dict(s,frames=frames,seconds=frames/24,continue_latent=previous,overlap=skip,
                      seed=(s["seed"]+i)%2147483648,prompt=prompt)
            if i==0 and s.get("extend_windows"):
                part.update(pin_source=True,overlap=s["overlap"])
            final=i==len(parts)-1
            if i:
                part.pop("first",None)
            if not final:
                part.pop("last",None)
                part["save_latent"]=tmp/f"tail{i}.h3lt"
            _part(s,part,start,frames,work)
            _select_videos(s,part,i)
            if collect:
                metal(part,tmp/f"cloud-{i}",work)
                (tmp/f"cloud-{i}").mkdir()
                continue
            if folder:part["step_file"]=folder/f"{i}.step"
            metal(part,work,work)
            g.check_stop()
            if previous and not folder:
                previous.unlink()
            previous=part.get("save_latent")
            if previous:
                require(previous.is_file() and previous.stat().st_size, "没有可续写的音画潜变量")
            clip=tmp/f"shot{i}.mov"
            _trim(work/"native.mp4",clip,skip,end,crf,cfg.get("match_grade",False))
            if folder:
                if previous:
                    take_latent.check(previous,s["width"],s["height"],frames)
                    tail.unlink(missing_ok=True)
                    _cache_link(previous,tail)
                    previous.unlink()
                    previous=tail
                _cache_link(clip,cached)
                part["step_file"].unlink(missing_ok=True)
            playlist.append("file "+clip.name+"\n")
        say(f"PROGRESS 长视频窗口 {i+1}/{len(parts)}")
    if collect:
        metal.finish()
        for i,(_,_,end,skip) in enumerate(parts):
            clip=tmp/f"shot{i}.mov"
            _trim(tmp/f"cloud-{i}"/"native.mp4",clip,skip,end,crf)
            playlist.append("file "+clip.name+"\n")
    say("STAGE 长视频 · 拼接并校验画面与声音")
    manifest=tmp/"list.txt"
    manifest.write_text("".join(playlist),encoding="ascii")
    joined=tmp/"joined.mp4"
    ff("-f","concat","-safe","1","-i",manifest,"-c:v","copy","-c:a","aac","-b:a","256k",
       "-movflags","+faststart",joined)
    info,seconds,sound=probe(joined)
    require(info and int(info.get("nb_frames",0))==s["frames"] and abs(seconds-s["seconds"])<.045
            and sound,"长视频帧数、时长或音频不符")
    joined.rename(dest/"native.mp4")
    if folder:shutil.rmtree(folder,ignore_errors=True)
