"""Local guide-video preparation, Metal H3 windowing and selective composites."""
from fractions import Fraction
import math
import json
from pathlib import Path

import pipeline as g
from pipeline import ff, probe, require, say

WINDOWS = (73, 90, 141, 192, 243, 362)
OVERLAP = 5


def canvas(video, short):
    w, h = int(video["width"]), int(video["height"])
    try:
        sar = Fraction(video.get("sample_aspect_ratio", "1:1").replace(":", "/"))
        if sar > 0:
            w *= sar
    except (ValueError, ZeroDivisionError):
        pass
    if any(int(r.get("rotation", 0)) % 180 == 90 for r in video.get("side_data_list", [])):
        w, h = h, w
    require(w and h and max(w, h) <= 4 * min(w, h), "请先裁剪过宽或过高的源视频")
    long = round(short * max(w, h) / min(w, h) / 32) * 32
    cap = min(2048, (768 * 1344 // short // 32) * 32)
    # Reduce both sides for wide panoramas rather than cutting off the action.
    while long > cap:
        short -= 32
        long = round(short * max(w, h) / min(w, h) / 32) * 32
        cap = min(2048, (768 * 1344 // short // 32) * 32)
    return (long, short) if w > h else (short, long)


def windows(length, limit):
    """(start in guide, render frames, usable frames, repeated head)."""
    start = 0
    while True:
        n = min(limit, length-start)
        yield start, n+(5-n)%17, n, OVERLAP if start else 0
        if start+n >= length:
            break
        start += n-OVERLAP


def preset_curve(name,steps):
    # H3-tela's standard and Turbo presets use a different time shift than
    # the engine default. Pika supplies its own grid in the Metal renderer.
    if name not in ("25","turbo8"):return None
    expected,shift,digits=(25,3,3) if name=="25" else (8,6,6)
    require(steps==expected,"换人采样方案与步数不一致")
    return ",".join(str(round(shift*(steps-i)/(shift*(steps-i)+i),digits)) for i in range(steps+1))


def plan(p, media, *, preview_only=False):
    engine = p.get("swap_engine")
    require(engine in ("metal", "viggle"), "未知换人引擎")
    native = engine == "metal"
    require(isinstance(p.get("source_video"),str) and p["source_video"],"请先选择源视频与参考图")
    src = media(p["source_video"])
    refs = p.get("ref_images")
    if not preview_only:
        require(isinstance(refs,list) and 1 <= len(refs) <= (9 if native else 4),
                "换人需要 1–9 张参考图" if native else "换人需要 1–4 张参考图")
    se = int(p.get("short_edge", 480))
    require(se in (480, 576, 736), "请选择换人清晰度")
    vid, duration, has_audio = probe(src)
    require(vid and math.isfinite(duration) and duration>0, "无法读取源视频")
    w,h = canvas(vid,se)
    if not native:
        require(min(w,h)==se, "请降低清晰度或改用 Metal")
    start = float(p.get("swap_start", 0))
    end = float(p.get("swap_end", duration))
    require(0<=start<end<=duration+.045, "截取区间超出源视频范围")
    count = round(24*(min(duration,end)-start))
    pad=p.get("pad_short_source") is True
    if pad:
        require(start<duration,"截取区间超出源视频范围")
        count=max(count,5 if native else 90)
    require(5<=count<=2880, "换人片段应为 5 帧至 120 秒")
    require(native or 90<=count<=991, "Viggle 支持 3.75–41.29 秒，请调整区间或改用 Metal")
    limit = int(p.get("swap_window", 141))
    require(limit in WINDOWS, "换人窗口尺寸无效")
    audio = p.get("swap_audio", "source")
    require(audio in (("source","generate","mute","part") if native else ("source","mute")), "声音模式无效")
    if audio == "source" and not has_audio:
        audio = "mute"
    crf=p.get("crf",13)
    require(type(crf) is int and crf in (0,8,12,13,14,16,20), "成片 CRF 无效")
    result = dict(crf=crf,source=src, start=start, count=count, width=w, height=h,
                  audio=audio, window=limit)
    require(type(p.get("face_crop",False)) is bool, "局部换脸设置无效")
    require(type(p.get("face_depth",False)) is bool,"深度白模设置无效")
    if p.get("face_depth"):
        import model_paths as mp
        from jobs import PY
        require(native and type(p.get("face_blur")) is int and 1<=p["face_blur"]<=6,
                "深度白模需要 Metal 换人和 1–6 档强度")
        depth=mp.path(mp.read(),"depth")
        mp.inspect("depth",depth)
        require(PY.is_file(),"深度白模需要本机 PyTorch 和 Transformers 环境")
        result["depth"]=depth
    if p.get("face_crop"):
        size=p.get("crop_size",512)
        require(native and p.get("swap_mask") in ("faces","ellipse"), "局部换脸需要 Metal 和人脸或椭圆蒙版")
        require(count<=360, "局部换脸每段最长 15 秒，请缩短选区或分镜生成")
        require(type(size) is int and size in (384,512,640), "换脸重绘尺寸无效")
        result.update(face_crop=True,crop_size=size)
    if pad:result["source_span"]=min(duration,end)-start
    if audio == "part":
        a,b = float(p.get("audio_in",0)),float(p.get("audio_out",count/24))
        require(has_audio and 0<=a<b<=count/24+.02, "请检查原声音轨及保留区间")
        result.update(audio_in=a,audio_out=b)
    if native:
        curve=preset_curve(p.get("swap_preset"),p.get("steps"))
        if curve:result["curve"]=curve
        for key in ("swap_videos","swap_sounds"):
            entries=p.get(key,[])
            require(isinstance(entries,list) and len(entries)<=3,"最多 3 条附加视频和 3 条参考音频")
            for entry in entries:
                info,length,track=probe(media(entry))
                if key=="swap_sounds":
                    require(track and length>0,"参考音频没有有效音轨")
                else:
                    require(info and length>=.2,"附加视频至少需要 5 帧")
        mask_mode = p.get("swap_mask", "off")
        require(mask_mode in ("off","file","faces","ellipse"),"未知合成蒙版")
        if not result.get("face_crop") and mask_mode!="off":
            grow,feather,invert=p.get("mask_grow",0),p.get("mask_feather",0),p.get("mask_invert",False)
            require(type(grow) is int and 0<=grow<=16 and type(feather) is int and 0<=feather<=40
                    and type(invert) is bool,"请检查蒙版扩张、羽化及反选参数")
            result.update(mask_grow=grow,mask_feather=feather,mask_invert=invert)
        if mask_mode=="ellipse":
            values=p.get("mask_ellipse")
            require(isinstance(values,list) and len(values)==4, "请填写椭圆中心点和大小")
            x,y,wid,ht=map(float,values)
            require(0<=x<=100 and 0<=y<=100 and 2<=wid<=150 and 2<=ht<=150, "请检查椭圆中心点和大小")
            result.update(ellipse=(x,y,wid,ht))
        if mask_mode=="file":
            require(isinstance(p.get("mask_file"),str) and p["mask_file"],"请先选择蒙版")
            mask=media(p["mask_file"])
            info, length, _ = probe(mask)
            require(info and (not length or length+.06>=result.get("source_span",count/24)), "请上传黑白图片，或足够长的蒙版视频")
            result.update(mask=mask, mask_length=length)
        if p.get("face_blur") or mask_mode=="faces":
            scale, rise = float(p.get("face_scale",1.3)),float(p.get("face_rise",0))
            blur = int(p.get("face_blur",0))
            require(1<=scale<=2.5 and -.2<=rise<=.2 and 0<=blur<=6,"人脸处理设置无效")
            target = p.get("face_target","all")
            require(target in ("all","left","right","largest"), "请选择处理哪张脸")
            result.update(auto_mask=mask_mode=="faces",blur=blur,scale=scale,rise=rise,target=target)
        if not preview_only:
            chunks = list(windows(count,limit))
            parts = [s.strip() for s in p["prompt"].split("||")]
            require(all(parts) and len(parts) in (1,len(chunks)), "分窗提示词数量与窗口数不符")
            result.update(prompts=parts)
    else:
        require(not (p.get("swap_videos") or p.get("swap_sounds")), "附加视频和参考音频需要 Metal")
        pins = p.get("swap_pins",[])
        require(isinstance(pins,list) and len(pins) in (0,len(refs)) and
                all(type(i) is int and 0<=i<count for i in pins),"Viggle 关键帧应逐图填写，序号从 0 开始")
        result.update(pins=",".join(map(str,pins)))
    # These values go into the replay record. Never trust client-supplied dimensions.
    p.update(width=w,height=h,seconds=count/24,swap_start=start,swap_end=min(duration,end),short_edge=se,
             swap_audio=audio)
    return result


def prepare_source(plan, tmp):
    """Cut and normalize once at 24 fps, honoring metadata rotation and SAR."""
    w,h,n = plan["width"],plan["height"],plan["count"]
    say(f"STAGE 截取源视频 · {plan['start']:.3f}s · {w}×{h} · {n} 帧")
    out = tmp/"guide.mp4"
    span=plan.get("source_span")
    trim_audio=f"atrim=duration={span}," if span else ""
    trim_video=f"trim=duration={span},tpad=stop_mode=clone:stop_duration={n/24}," if span else ""
    audio = (["-map","0:a:0","-af",trim_audio+"aresample=48000:async=1:first_pts=0,apad","-c:a","aac","-b:a","256k"]
             if plan["audio"] in ("source","part") else ["-an"])
    ff("-ss",str(plan["start"]),"-i",plan["source"],"-t",str(n/24),"-map","0:v:0",
       "-vf",trim_video+f"fps=24,scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos:force_divisible_by=2:reset_sar=1,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop=2",
       "-c:v","libx264","-crf","12","-preset","fast","-pix_fmt","yuv420p",*audio,out)
    info, _, present = probe(out)
    require(int(info["nb_frames"])==n,"未能读取选中的全部视频帧")
    require(present==(plan["audio"] in ("source","part")),"未能读取选中的原声")
    return out


def ellipse_mask(plan,tmp):
    # One static feathered grayscale mask, in normalized display coordinates.
    x,y,width,height=plan["ellipse"]
    w,h=plan["width"]//2,plan["height"]//2
    dx=[(((col+.5)*100/w-x)*2/width)**2 for col in range(w)]
    pixels=bytearray(w*h)
    for row in range(h):
        distance=1-(((row+.5)*100/h-y)*2/height)**2
        if distance<=0:continue
        for col,xx in enumerate(dx):
            if xx>=distance:continue
            amount=min(1,(distance-xx)*2.4)
            pixels[row*w+col]=round(255*amount**2*(3-2*amount))
    mask=tmp/"ellipse.pgm"
    mask.write_bytes(f"P5\n{w} {h}\n255\n".encode()+pixels)
    return mask


def mask_input(plan,tmp,auto):
    if auto:
        size=f"{plan['width']//4}x{plan['height']//4}"
        return ["-f","rawvideo","-s",size,"-pix_fmt","gray","-framerate","24","-i",tmp/"faces.gray"]
    if plan.get("ellipse"):return ["-loop","1","-i",ellipse_mask(plan,tmp)]
    return ([] if plan["mask_length"] else ["-loop","1"]) + ["-i",plan["mask"]]


def depth_pass(plan,tmp,guide):
    """The child releases the CPU model before starting the Metal renderer."""
    import face_depth
    from jobs import PY
    from resource_guard import Budget
    g.check_stop()
    w,h,n=plan["width"],plan["height"],plan["count"]
    dw,dh=face_depth.dimensions(w,h)
    out=tmp/"depth.gray"
    g.room(tmp,8*g.GIB+dw*dh*n)
    say(f"STAGE Depth Anything V2 · CPU · {dw}×{dh} · {n} 帧 · 强度 {plan['blur']}/6")
    args=[PY,"-IBu",Path(face_depth.__file__),plan["depth"],guide,out,str(w),str(h),str(n)]
    if not plan.get("ellipse"):args.append(tmp/"faces.gray")
    g.run(args,{"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1",
                "OMP_NUM_THREADS":"4","OPENBLAS_NUM_THREADS":"1","VECLIB_MAXIMUM_THREADS":"4"},
          Budget(tmp))
    require(out.stat().st_size==dw*dh*n,"深度图与画面帧数不符")
    return out,dw,dh


def composite(plan,tmp,guide,foreground,output,track=None):
    """Use a feathered luminance mask to keep the guide untouched outside it."""
    w,h=plan["width"],plan["height"]
    args=["-i",guide]
    if foreground:
        args.extend(["-i",foreground])
        sources="[0:v]format=yuv420p[base];[1:v]format=yuv420p[fg];"
    elif plan.get("depth"):
        stream,dw,dh=depth_pass(plan,tmp,guide)
        args.extend(["-f","rawvideo","-s",f"{dw}x{dh}","-pix_fmt","gray","-framerate","24","-i",stream])
        depth=f"[1:v]scale={w}:{h}:flags=bicubic,format=yuv420p"
        if plan["blur"]==6:
            sources=f"[0:v]format=yuv420p[base];{depth}[fg];"
        else:
            radius=plan["blur"]*2.4
            amount=plan["blur"]/6
            sources=(f"[0:v]format=yuv420p,split[base][work];[work]gblur=sigma={radius}[soft];"
                     f"{depth}[depth];[depth][soft]blend=all_opacity={amount}[fg];")
    else:
        radius=plan["blur"]*2.4
        sources=f"[0:v]format=yuv420p,split[base][work];[work]gblur=sigma={radius}[fg];"
    use_ellipse = (plan.get("face_crop") or plan.get("depth")) and plan.get("ellipse")
    args.extend(mask_input(plan,tmp,not use_ellipse and (not foreground or plan.get("auto_mask"))))
    idx=2 if foreground or plan.get("depth") else 1
    matte_crop=position=""
    if track:
        side,xy=track
        sources=f"[0:v]format=yuv420p[base];[1:v]scale={side}:{side}:flags=lanczos,format=yuv420p[fg];"
        matte_crop=f",crop={side}:{side}:{xy}"
        position=":"+xy
    elif foreground and not plan.get("face_crop"):
        # Edit only the final matte, never the guide used to condition H3.
        matte_crop=",dilation"*plan.get("mask_grow",0)
        if plan.get("mask_feather"):matte_crop+=f",gblur=sigma={plan['mask_feather']/2}:steps=2"
        if plan.get("mask_invert"):matte_crop+=",negate"
    filters=(sources+f"[{idx}:v]fps=24,scale={w}:{h},format=gray{matte_crop}[alpha];"
             f"[fg][alpha]alphamerge[front];[base][front]overlay=shortest=1{position}[out]")
    ff(*args,"-filter_complex",filters,"-map","[out]","-an","-c:v","libx264",
       "-pix_fmt","yuv420p","-crf",str(plan.get("crf",13)),"-t",str(plan["count"]/24),output)
    require(int(probe(output)[0]["nb_frames"])==plan["count"], "蒙版长度与画面不匹配")


def join(plan, clips, guide, output):
    """Latent overlap is pinned in the model. Remove repeated frames exactly once."""
    args=[]
    filters=[]
    regenerate=plan["audio"] in ("generate","part")
    streams=[]
    n=plan["count"]
    for i,(clip,used,skip) in enumerate(clips):
        args.extend(["-i",clip])
        filters.append(f"[{i}:v]trim=start_frame={skip}:end_frame={used},setpts=PTS-STARTPTS[v{i}]")
        streams.append(f"[v{i}]")
        if regenerate:
            filters.append(f"[{i}:a]aresample=48000,apad,atrim=start_sample={skip*2000}:end_sample={used*2000},asetpts=N/SR/TB[a{i}]")
            streams.append(f"[a{i}]")
    filters.append("".join(streams)+f"concat=n={len(clips)}:v=1:a={int(regenerate)}[v]"+("[a]" if regenerate else ""))
    audio=["-an"]
    if plan["audio"] in ("source","part"):
        args.extend(["-i",guide])
        track=f"{len(clips)}:a:0"
        audio=["-map",track,"-c:a","copy"]
        if plan["audio"]=="part":
            interval=f"between(t,{plan['audio_in']},{plan['audio_out']})"
            filters.append(f"[{track}]volume='{interval}':eval=frame[a1src];[a]volume='1-{interval}':eval=frame[other];[a1src][other]amix=inputs=2:normalize=0[final]")
            audio=["-map","[final]","-c:a","aac","-b:a","256k"]
    elif regenerate:
        audio=["-map","[a]","-c:a","aac","-b:a","256k"]
    ff(*args,"-filter_complex",";".join(filters),"-map","[v]",*audio,"-t",str(n/24),
       "-c:v","libx264","-preset","fast","-crf",str(plan.get("crf",13)),"-pix_fmt","yuv420p","-movflags","+faststart",output)
    info, _, sound=probe(output)
    require(int(info["nb_frames"])==n and sound==(plan["audio"]!="mute"),"窗口拼接校验失败")


def prepare_guide(plan,tmp):
    original=guide=prepare_source(plan,tmp)
    if "blur" in plan:
        if not ((plan.get("face_crop") or plan.get("depth")) and plan.get("ellipse")):
            say("STAGE Apple Vision · 跟踪源片人脸")
            g.run([g.BIN.with_name("StargateFaces"),guide,tmp/"faces.gray",str(plan["scale"]),
                   str(plan["rise"]),plan["target"],str(plan["width"]),str(plan["height"])],{"OS_ACTIVITY_MODE":"disable"})
        if plan["blur"]:
            guide=tmp/"blurred.mp4"
            composite(plan,tmp,original,None,guide)
    track=None
    if plan.get("face_crop"):
        import facefix
        guide,track=facefix.prepare(plan,tmp,guide)
    return original,guide,track


def preview_plan(p,media):
    # Only upload IDs and the existing validated preprocessing controls enter
    # the preview worker. No generation parameters, models or output paths.
    controls=("source_video","short_edge","swap_start","swap_end","swap_mask",
              "mask_file","mask_ellipse","mask_grow","mask_invert","mask_feather",
              "face_blur","face_depth","face_target","face_scale","face_rise","face_crop","crop_size")
    clean={k:p[k] for k in controls if k in p}
    clean.update(mode="face_preview",swap_engine="metal",swap_audio="source",duration_mode="manual")
    if not clean.get("face_blur") and clean.get("swap_mask","off")=="off":
        clean["swap_mask"]="faces"
    detail=plan(clean,media,preview_only=True)
    if detail.get("face_crop"):
        clean["width"]=clean["height"]=detail["crop_size"]
    p.clear()
    p.update(clean)
    return dict(mode="face_preview",backend="face_preview",swap=detail)


def uncovered(plan,raw):
    # Report frames with *no usable mask*. The Swift detector separately
    # reports all misses, including short gaps bridged with its previous box.
    n=plan["count"]
    size=plan["width"]*plan["height"]//16
    require(raw.stat().st_size==n*size,"人脸蒙版与选段长度不符")
    gaps=[]
    start=None
    with raw.open("rb") as stream:
        for i in range(n):
            g.check_stop()
            if not stream.read(size).strip(b"\0"):
                if start is None:start=i
            elif start is not None:
                gaps.append([start,i])
                start=None
    if start is not None:gaps.append([start,n])
    return gaps


def preview(plan,dest,tmp):
    say("STAGE 人脸预处理预览 · 不加载 H3")
    original,guide,track=prepare_guide(plan,tmp)
    raw=tmp/"faces.gray"
    gaps=uncovered(plan,raw) if raw.is_file() else []
    # When no blur, depth or crop alters the guide, tint the actual compositing
    # mask so its coverage, feather and inversion can still be checked.
    overlay=not track and not plan.get("blur")
    if overlay:
        say("STAGE 预览 · 青色标记蒙版覆盖范围")
        tint=tmp/"tint.mp4"
        ff("-i",original,"-an","-vf","drawbox=color=0x00dcbc@0.65:t=fill",
           "-c:v","libx264","-crf","12","-pix_fmt","yuv420p",tint)
        guide=tmp/"masked.mp4"
        composite(plan,tmp,original,tint,guide)
    say(f"STAGE 预处理完成 · 无有效人脸蒙版 {len(gaps)} 段")
    for a,b in gaps:say(f"STAGE 蒙版缺失 · 选段 {a/24:.3f}–{b/24:.3f} s")
    final=tmp/"preview.mp4"
    ff("-i",guide,"-i",original,"-map","0:v:0","-map","1:a:0?","-c","copy","-movflags","+faststart",final)
    info,_,audio=probe(final)
    require(int(info["nb_frames"])==plan["count"] and audio==(plan["audio"]=="source"),"预览音画校验失败")
    g.check_stop()
    record=dest/"job.json"
    if record.is_file() and not record.is_symlink():
        row=json.loads(record.read_text())
        row.update(face_gaps=gaps,face_tracked=raw.is_file(),face_overlay=overlay)
        update=tmp/"job.json"
        update.write_text(json.dumps(row,ensure_ascii=False))
        update.replace(record)
    final.replace(dest/"video.mp4")


def render(s,dest,tmp,metal,*,collect=False):
    plan=s["swap"]
    original,guide,track=prepare_guide(plan,tmp)
    if track:
        s=dict(s,width=plan["crop_size"],height=plan["crop_size"])
    chunks=list(windows(plan["count"],plan["window"]))
    clips=[]
    prompts=plan["prompts"]
    previous=None
    for i,(start,frames,used,skip) in enumerate(chunks):
        g.check_stop()
        g.room(dest,3*g.GIB)
        say(f"STAGE {'准备' if collect else 'Metal'} 换人 · 窗口 {i+1}/{len(chunks)} · {start/24:.3f}s · {frames} 帧")
        work=tmp/f"part-{i}"
        work.mkdir()
        video=work/"source.mp4"
        ff("-ss",str(start/24),"-i",guide,"-an","-vf","fps=24,tpad=stop_mode=clone:stop=17",
           "-frames:v",str(frames),"-c:v","libx264","-crf","12","-preset","fast","-pix_fmt","yuv420p",video)
        part=dict(s,frames=frames,seconds=frames/24,overlap=skip,continue_latent=previous,
                  videos=[(video,None),*s.get("videos",[])[1:]],prompt=prompts[i] if len(prompts)>1 else prompts[0])
        if plan.get("curve"):
            part["sigmas"]=plan["curve"]
            say("STAGE 换人采样时间表 · "+plan["curve"])
        if i+1<len(chunks):
            part["save_latent"]=work/"tail.h3lt"
        if plan["audio"]=="source":
            wav=work/"forced.wav"
            ff("-ss",str(start/24),"-i",original,"-vn","-ac","2","-ar","48000",
               "-af","apad","-t",str(frames/24+.15),wav)
            part["soundtrack"]=wav
        metal(part,work,work)
        previous=part.get("save_latent")
        clips.append((work/"native.mp4",used,skip))
    if collect:metal.finish()
    out=dest/"native.mp4"
    if plan.get("mask") or plan.get("auto_mask") or plan.get("ellipse"):
        say("STAGE 蒙版合成 · 仅替换白色区域")
        assembled=tmp/"assembled.mp4"
        join(plan,clips,original,assembled)
        composite(plan,tmp,original,assembled,tmp/"composite.mp4",track)
        ff("-i",tmp/"composite.mp4","-i",assembled,"-map","0:v:0","-map","1:a:0?","-c","copy","-movflags","+faststart",out)
    else:
        join(plan,clips,original,out)
