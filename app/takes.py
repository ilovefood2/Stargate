"""Local, immutable long-take versions. Only application-generated media IDs cross the UI boundary."""
import base64
import json
import math
import os
from pathlib import Path
import secrets
import tempfile

import pipeline as g
import take_latent as lt
from pipeline import require,say

STYLES=("off","auto","portrait")
ACTIONS=("branch","retake","refine","export")


def setup(s,p,remote):
    opts=p["longform"]
    require(type(opts.get("chain",False)) is bool,"连续解码选项无效")
    if not opts.get("chain"):return
    require(not remote and not s.get("swap") and not s.get("finish_op") and not s.get("refine"),
            "镜头树仅支持本机 Metal，二采请在镜头树中选择")
    require(not (p.get("lora_name") or "").startswith("pi_h3_"),"像素头适配器请使用普通分窗")
    style=opts.get("style","auto")
    loop=opts.get("loop",False)
    face=opts.get("face",False)
    require(style in STYLES and type(loop) is bool and type(face) is bool,"连续镜头设置无效")
    if loop:
        require(not s.get("last") and not s.get("soundtrack"),"循环镜头不能指定尾帧或外部音轨")
        require(s["frames"]%17==0,"循环时长须对齐 17 帧")
    if face:
        require(s["mode"]=="ref2v" and s["images"] and 1 not in s.get("prompt_only_images",[]) and
                len(s["images"])<9 and not s.get("refmods") and
                sum(len(s[k]) for k in ("images","videos","sounds"))<12,
                "人物增强需要普通参考图 1，预留一个图片位置并关闭 RefMod")
    s["chain"]=dict(style=style,loop=loop,face=face)


def cached(folder,i):
    return folder/"takes"/f"{i:04d}.h3lt"


def source(name):
    import jobs
    root=Path(jobs.video_file(name)).parent
    folder=root/"takes"
    require(not folder.is_symlink() and folder.is_dir(),"此作品没有分段缓存")
    path=folder/"index.json"
    require(not path.is_symlink() and path.is_file() and path.stat().st_size<4*1024**2,"镜头记录无效")
    doc=json.loads(path.read_text())
    require(doc.get("version")==1 and isinstance(doc.get("params"),dict) and
            doc["params"].get("longform",{}).get("chain") is True,"镜头记录版本不符")
    return root,doc


def movie(item):
    import jobs, materials
    if item.get("library"):
        return jobs.video_file(item["library"])
    require(materials.content_type(item.get("asset")).startswith("video/"),"请选择一个视频素材")
    return jobs.media(item["asset"])


def import_request(body):
    """Start from a gallery item or an upload ID. Match orientation and retain the frame."""
    import jobs
    item={key:body[key] for key in ("library","asset") if body.get(key)}
    require(len(item)==1,"请选择一条视频")
    video,duration,_=g.probe(movie(item))
    require(video and math.isfinite(duration) and duration>0,"视频时长无效")
    begin=body.get("in",0)
    end=body.get("out") if body.get("out") is not None else duration
    require(all(type(v) in (float,int) and math.isfinite(v) for v in (begin,end)) and
            0<=begin<end<=duration+.045 and 22<=round((end-begin)*24)<=14400,
            "导入区间应在原片内，至少 22 帧，最多 600 秒")
    w,h=int(video["width"]),int(video["height"])
    if any(int(row.get("rotation",0))%180 for row in video.get("side_data_list",[])):w,h=h,w
    scale=min(1.,1312/max(w,h),736/min(w,h))
    w,h=[max(128,int(v*scale/32+.5)*32) for v in (w,h)]
    count=round((end-begin)*24)
    params=dict(mode="t2v",width=w,height=h,quality="native",duration_mode="manual",seed=42,
                prompt="保持原镜头的环境、角色、运动方向与光线，动作自然连续。",
                sampler_name="euler",steps=20,seconds=count/24,
                longform=dict(window=90,overlap=22,chain=True,style="off"))
    return dict(model=jobs.FL,params=params,take_import=dict(item,begin=begin))


def codec_plan(data,chosen):
    """Allow cache exports after the original pictures or DiT have been moved."""
    import jobs,longform
    p=data["params"]
    w,h=p["width"],p["height"]
    require(all(type(v) is int and 128<=v<=2048 and not v%32 for v in (w,h))
            and w*h<=1344*768 and p.get("quality","native") in ("native","1080","60","fit24","fit60","4k")
            and p.get("crf",14) in (0,8,12,14,16,20),"缓存导出参数无效")
    spec=dict(mode=p["mode"],backend="metal",seed=p["seed"],seconds=p["seconds"],
              width=w,height=h,vae=chosen("video"),audio_vae=chosen("audio"),
              quality=p.get("quality","native"),crf=p.get("crf",14),mute=p.get("mute",False),
              prompt=p["prompt"],images=[],videos=[],sounds=[])
    # References have already been encoded. Do not open or re-validate them on export.
    view=dict(p,refs={},longform=dict(p["longform"],follow=False,face=False))
    longform.configure(spec,view,allow_short=True)
    setup(spec,view,False)
    if p.get("soundtrack"):spec["soundtrack"]=jobs.media(p["soundtrack"])
    if "take_import" in data:
        item=data["take_import"]
        spec.update(import_movie=movie(item),import_begin=item["begin"])
        p.update(length=spec["frames"])
    plan(spec,data)
    if "take_import" in data:spec["take_record"]["edit"]=dict(action="import",**data["take_import"])
    return spec


def encode_import(s,model,window,start,n,out,work):
    """The helper encodes one aligned window. Feed exact 24 fps with a padded final group."""
    movie=work/"import.mov"
    w,h=s["width"],s["height"]
    vf=(f"fps=24,scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop=18")
    g.ff("-ss",str(s["import_begin"]+start/24),"-t",str(window/24),"-i",s["import_movie"],
         "-map","0:v:0","-map","0:a:0?","-vf",vf,"-t",str(n/24),
         "-c:v","libx264","-preset","fast","-crf","10","-pix_fmt","yuv420p",
         "-af","aresample=48000,apad","-c:a","pcm_s16le",movie)
    g.run([g.BIN.with_name("StargateMedia"),"tail",model,movie,str(w),str(h),str(n),out,
           g.BIN.parent.parent/"Resources"])


def request(body):
    """Create an ordinary local job. Never accept client paths or resolved worker options."""
    if isinstance(body,dict) and body.get("action")=="import":return import_request(body)
    require(isinstance(body,dict) and body.get("action") in ACTIONS,"请选择镜头操作")
    _,doc=source(body.get("source"))
    p=doc["params"]
    count=len(doc["seeds"])
    start,end=body.get("start"),body.get("end")
    op=body["action"]
    require(type(start) is int and type(end) is int and 0<=start<=end<count,"请选择有效镜头范围")
    edit=dict(source=body["source"],action=op,start=start,end=end)
    if op=="branch":
        edit["cut"]=body.get("cut",False)
        require(end==count-1,"分叉需要续写到末尾")
        edit["offset"]=body.get("offset",0)
    if op in ("branch","retake"):
        texts=body.get("prompts")
        require(isinstance(texts,list) and len(texts)==end-start+1 and
                all(isinstance(t,str) and t.strip() and "||" not in t for t in texts),"请填写所选各段提示词")
        original=[v.strip() for v in p["prompt"].split("||")]
        if len(original)==1:original*=count
        original[start:end+1]=[t.strip() for t in texts]
        p["prompt"]=" || ".join(original)
        edit["seed"]=secrets.randbelow(2**31)
    if op=="refine":
        edit.update(ratio=body.get("ratio",1.25),strength=body.get("strength",.3))
    if op=="export":
        p["quality"]=body.get("quality","native")
        p["longform"]["style"]=body.get("style",p["longform"].get("style","auto"))
    return dict(model=doc["model"],params=p,take_edit=edit)


def plan(s,data):
    """Runs at admission and again in the isolated worker."""
    p=data["params"]
    cfg=s["longform"]
    parts=cfg["parts"]
    s["take_record"]=dict(version=1,model=data["model"],params=p,
                          seeds=[(s["seed"]+i)%2147483648 for i in range(len(parts))])
    edit=data.get("take_edit")
    if edit is None:return
    require(isinstance(edit,dict) and edit.get("action") in ACTIONS,"无效镜头操作")
    root,doc=source(edit["source"])
    op=edit["action"]
    a,b=edit["start"],edit["end"]
    require(type(a) is int and type(b) is int and 0<=a<=b<len(parts)==len(doc["seeds"])
            and (op!="branch" or b==len(parts)-1),"镜头范围发生变化")
    base=doc["params"]
    def stable(val):
        return {k:v for k,v in val.items() if k not in ("prompt","quality","longform")}
    require(data["model"]==doc["model"] and stable(base)==stable(p) and
            [list(part) for part in parts]==doc["parts"] and
            dict(base["longform"],style=None)==dict(p["longform"],style=None),
            "分支须保持原作品参数")
    for i,(_,n,_,_) in enumerate(parts):
        lt.check(cached(root,i),s["width"],s["height"],n)
    record=s["take_record"]
    record.update(seeds=doc["seeds"][:],parent=edit["source"],edit=edit)
    s["take_source"]=root
    if op in ("branch","retake"):
        require(type(edit["seed"]) is int and 0<=edit["seed"]<2**31,"无效的分支种子")
        for i in range(a,b+1):record["seeds"][i]=(edit["seed"]+i-a)%2147483648
        offset=edit.get("offset",0)
        cut=edit.get("cut",False)
        require(type(cut) is bool and (not cut or (op=="branch" and not offset and a>0)),
                "切换场景需要从第二段或之后的段首开始")
        _,frames,usable,skip=parts[a]
        require(type(offset) is int and (offset==0 or (op=="branch" and offset%17==0 and
                offset>=17 and frames-skip-offset>=17 and usable-skip>offset)),
                "分叉点需对齐 17 帧并保留可生成的尾段")
        if offset and s.get("videos"):
            slots=cfg.get("video_slots")
            if any(sound and (slots is None or i in slots[a]) for i,(_,sound) in enumerate(s["videos"])):
                require(frames-offset>=56,"绑定音轨的分叉尾段至少需要 56 帧")
        if op=="retake" and b+1<len(parts):
            require(parts[b][1]-parts[b][3]>=22,"双端锁定需要更长的窗口")
    if op=="refine":
        import model_paths as mp
        ratio,amount=edit["ratio"],edit["strength"]
        require(type(ratio) in (int,float) and ratio in (1,1.25,1.5,2) and type(amount) in (int,float) and .05<=amount<=.7,
                "请选择二采倍率和强度")
        w,h=[int(s[key]*ratio/32+.5)*32 for key in ("width","height")]
        require(w*h<=1344*768 and max(w,h)<=2048,"精修后超过 Metal 画布限制，请降低倍率")
        weights=None
        if ratio!=1:
            path=mp.path(mp.read(),"latent2x")
            if path.is_file():
                mp.inspect("latent2x",path)
                weights=str(path)
        s["take_hd"]=dict(width=w,height=h,weights=weights,strength=amount)
        record["params"]=dict(p,width=w,height=h)
        record["resizer"]="none" if ratio==1 else "model" if weights else "linear"
    if op=="export":
        first,last=parts[a][0]+parts[a][3],parts[b][0]+parts[b][2]
        s["export_range"]=(first,last)


def rename(body):
    import materials
    root,_=source(body.get("source"))
    name=materials.label(body.get("name"),60)
    folder=root/"takes"
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=folder,delete=False) as f:
        f.write(name)
    os.replace(f.name,folder/"title.txt")
    return dict(title=name)


def summary(root):
    path=root/"takes"/"index.json"
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():return None
    try:
        if path.stat().st_size>=4*1024**2:return None
        label=path.with_name("title.txt")
        title=label.read_text() if not label.is_symlink() and label.is_file() and label.stat().st_size<=256 else ""
        doc=json.loads(path.read_text())
        p=doc["params"]
        edit=doc.get("edit",{})
        if edit.get("action")=="export" and (edit["start"] or edit["end"]!=len(doc["seeds"])-1):
            return None
        return dict(parent=doc.get("parent"),title=title,action=edit.get("action","draft"),
                    start=edit.get("start"),end=edit.get("end"),offset=edit.get("offset",0),
                    resizer=doc.get("resizer"),seeds=doc["seeds"],width=p["width"],height=p["height"],
                    bytes=doc["bytes"],parts=doc["parts"],prompt=p["prompt"],style=p["longform"].get("style","auto"))
    except (OSError,ValueError,KeyError,TypeError):return None


def face_reference(s,tmp):
    """Use the first portrait as an additional, tightly cropped image condition."""
    import reference_face
    media=lambda _:s["images"][0]
    body={"image":Path(s["images"][0]).name}
    meta=reference_face.preview(body,media)
    require(len(meta["faces"])==1,"人物增强需要参考图 1 中有一张清晰人脸，请换图或关闭增强")
    box=meta["faces"][0]
    side=min(meta["width"],meta["height"],max(32,box["side"]))
    xy=[max(0,min(meta[d]-side,box[c]-side//2)) for c,d in (("x","width"),("y","height"))]
    result=reference_face.preview(dict(body,crop=xy+[side],level=0),media)
    anchor=tmp/"identity.png"
    anchor.write_bytes(base64.b64decode(result["before"].split(",")[1],validate=True))
    say("STAGE 人物增强 · 每窗追加参考图 1 的人脸特写")
    return str(anchor)


def render(s,dest,tmp,metal):
    from longform import _part,_select_videos
    cfg=s["longform"]
    parts=cfg["parts"]
    record=s["take_record"]
    edit=record.get("edit",{})
    action=edit.get("action","draft")
    parent=s.get("take_source")
    hd=s.get("take_hd")
    w,h=s["width"],s["height"]
    ow,oh=(hd["width"],hd["height"]) if hd else (w,h)
    a,b=edit.get("start",0),edit.get("end",len(parts)-1)
    k=s["chain"]
    budget=sum(lt.size(ow,oh,n) for _,n,_,_ in parts)
    g.room(dest,6*g.GIB+budget*3+int(s["seconds"]*1024**2*6))
    staging=tmp/"takes"
    staging.mkdir()
    paths=[]
    anchor=face_reference(s,tmp) if k["face"] and action!="export" else None
    if action=="import":lt.vae_view(s,tmp)
    if hd:
        say(f"STAGE 选段精修 · {ow}×{oh} · "+{"model":"H3 放大模型","linear":"潜空间插值","none":"原尺寸"}[record["resizer"]])
    for i,(start,n,end,skip) in enumerate(parts):
        g.check_stop()
        g.room(dest,4*g.GIB)
        out=cached(tmp,i)
        old=cached(parent,i) if parent else None
        sample=action!="export" and a<=i<=b
        say(f"STAGE 镜头 {i+1}/{len(parts)} · "+("导入" if action=="import" else "采样" if sample else "复用缓存"))
        with tempfile.TemporaryDirectory(dir=tmp,prefix="shot-") as folder:
            work=Path(folder)
            initial=old
            if hd and (ow,oh)!=(w,h):
                initial=work/"resized.h3lt"
                lt.resize(old,initial,ow,oh,hd["weights"],tmp)
                lt.check(initial,ow,oh,n)
            if action=="import":
                encode_import(s,tmp,end,start,n,out,work)
            elif not sample:
                # Same volume, immutable files. Removing a parent does not invalidate a child.
                os.link(initial,out)
            else:
                prompt=cfg["prompts"][i] if len(cfg["prompts"])>1 else cfg["prompts"][0]
                part=dict(s,prompt=prompt,seed=record["seeds"][i],frames=n,seconds=n/24,
                          width=ow,height=oh,save_latent=out,latent_only=1)
                if anchor:part["images"]=[*s["images"],anchor]
                if i:part.pop("first",None)
                if i+1<len(parts):part.pop("last",None)
                offset=edit.get("offset",0) if i==a else 0
                if offset:
                    # Reuse a partial first window. 5 is the shortest legal AV context.
                    carry=skip or 5
                    cut=offset+carry
                    prefix=work/"prefix.h3lt"
                    lt.slice_clip(old,prefix,w,h,n,0,cut)
                    part.update(continue_latent=prefix,overlap=carry,frames=n-offset,
                                seconds=(n-offset)/24,save_latent=work/"fork.h3lt")
                    part.pop("first",None)
                elif hd:
                    for key in ("lora","pika","extra_loras","sigmas","audio_shift","reuse","first","last"):
                        part.pop(key,None)
                    part.update(initial=initial,steps=4,refine_amount=hd["strength"],sampler="euler")
                elif i and not (edit.get("cut") and i==a):
                    part.update(continue_latent=paths[-1],overlap=skip)
                elif i:
                    say("STAGE 新场景 · 不附加前窗音画条件")
                _part(s,part,start+offset,part["frames"],work)
                _select_videos(s,part,i)
                tail=None
                if action=="retake" and i==b and b+1<len(parts):
                    # Keep the original hand-off into the following (unchanged) window.
                    length=max(m for m in (5,22,39,56) if m<=parts[b+1][3] and m<=(n-skip)-17)
                    tail=work/"end.h3lt"
                    lt.slice_clip(old,tail,w,h,n,n-length,length)
                elif k["loop"] and i+1==len(parts) and not hd:
                    length=5
                    tail=work/"loop.h3lt"
                    lt.slice_clip(paths[0],tail,w,h,parts[0][1],0,length)
                if tail:part.update(suffix_latent=tail,suffix_frames=length)
                metal(part,work,work)
                g.check_stop()
                if offset:
                    lt.assemble([prefix,part["save_latent"]],[(0,cut,cut,0),(offset,n-offset,n-offset,carry)],w,h,out)
                if tail:lt.lock_end(out,tail,w,h,n,length)
                # Preserve the loop handoff even when only the opening is edited.
                if i==0 and k["loop"] and b<len(parts)-1:
                    head=work/"head.h3lt"
                    lt.slice_clip(initial,head,ow,oh,n,0,5)
                    lt.lock_end(out,head,ow,oh,n,5,head_only=True)
                if hd and i==b and (b+1<len(parts) or k["loop"]):
                    tail=work/"hd-end.h3lt"
                    if b+1<len(parts):
                        length=min(parts[b+1][3],n-skip-17)
                        length=5+17*((length-5)//17)
                        lt.slice_clip(initial,tail,ow,oh,n,n-length,length)
                    else:
                        length=5
                        lt.slice_clip(paths[0],tail,ow,oh,parts[0][1],0,length)
                    lt.lock_end(out,tail,ow,oh,n,length)
            lt.check(out,ow,oh,n)
            paths.append(out)
        say(f"PROGRESS 镜头树 {i+1}/{len(parts)}")
    g.check_stop()
    say("STAGE 合并音画潜变量 · 统一时间轴")
    merged=tmp/"timeline.h3lt"
    first,last=s.get("export_range",(0,s["frames"]))
    # Decode only the requested span with one neighboring window as context.
    lo=max(0,a-1) if action=="export" else 0
    hi=min(len(parts),b+2) if action=="export" else len(parts)
    base=parts[lo][0]
    timeline=[(start-base,n,end,skip if i else 0)
              for i,(start,n,end,skip) in enumerate(parts[lo:hi])]
    lt.assemble(paths[lo:hi],timeline,ow,oh,merged)
    decode_tmp=tmp/"decode"
    decode_tmp.mkdir()
    decoded=dest/"native.mp4" if not first else tmp/"whole.mp4"
    lt.decode(dict(s,width=ow,height=oh),merged,decoded,decode_tmp,last-base,k["style"])
    if first:
        g.ff("-i",decoded,"-ss",str((first-base)/24),"-t",str((last-first)/24),"-c:v","libx264",
             "-crf","13","-pix_fmt","yuv420p","-c:a","aac",dest/"native.mp4")
        if s.get("soundtrack"):
            g.ff("-ss",str(first/24),"-i",s["soundtrack"],"-t",str((last-first)/24),"-vn",tmp/"excerpt.wav")
            s["soundtrack"]=str(tmp/"excerpt.wav")
    s["seconds"]=(last-first)/24
    if first==0 and last==s["frames"]:
        record.update(parts=parts,bytes=budget)
        (staging/"index.json").write_text(json.dumps(record,ensure_ascii=False))
        staging.rename(dest/"takes")
