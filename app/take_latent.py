"""Native H3LT timelines. Video runs on 5+17k frames, audio on one 40 Hz clock."""
from pathlib import Path
import struct

import pipeline as g
from pipeline import require

HEADER = struct.Struct("<4s8i")


def vt(n):
    require(n >= 5 and (n-5)%17 == 0, "镜头帧数未对齐 H3")
    return 2+5*((n-5)//17)


def at(n):
    return (5*n+1)//3


def head(w,h,n):
    return HEADER.pack(b"H3LT",1,24,vt(n),h//16,w//16,32,at(n),n)


def size(w,h,n):
    return HEADER.size + (24*vt(n)*(w//16)*(h//16)+64*at(n))*4


def check(path,w,h,n):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size==size(w,h,n),
            "镜头缓存不完整，请检查原作品")
    with path.open("rb") as f:
        require(f.read(HEADER.size)==head(w,h,n),"镜头缓存与尺寸或时长不符")


def slice_clip(src,out,w,h,n,start,count):
    """Cut on a 17-frame boundary. Used for arbitrary in-shot forks and bridge ends."""
    require(0<=start<=n-count and start%17==0,"无效的分叉点")
    check(src,w,h,n)
    plane=w*h//64
    with src.open("rb") as a,out.open("xb") as b:
        b.write(head(w,h,count))
        for c in range(24):
            a.seek(HEADER.size+(c*vt(n)+start//17*5)*plane)
            b.write(a.read(vt(count)*plane))
        pos=HEADER.size+24*vt(n)*plane
        offset=min(at(start),at(n)-at(count))
        for c in range(64):
            a.seek(pos+(c*at(n)+offset)*4)
            b.write(a.read(at(count)*4))
    check(out,w,h,count)


def lock_end(path,anchor,w,h,n,k,*,head_only=False):
    """Restore the old head or tail exactly, including its audio ticks."""
    require(k<n,"交接长度无效")
    check(path,w,h,n)
    check(anchor,w,h,k)
    plane=w*h//64
    with anchor.open("rb") as a,path.open("r+b") as b:
        a.seek(HEADER.size)
        for c in range(24):
            b.seek(HEADER.size+(c*vt(n)+(0 if head_only else vt(n)-vt(k)))*plane)
            b.write(a.read(vt(k)*plane))
        pos=HEADER.size+24*vt(n)*plane
        for c in range(64):
            b.seek(pos+(c*at(n)+(0 if head_only else at(n)-at(k)))*4)
            b.write(a.read(at(k)*4))


def assemble(paths,parts,w,h,out):
    """Discard duplicate prefix tokens. Read one plane stack at a time.
    On the 40 Hz track round absolute ends, never sum rounded durations.
    """
    require(parts and len(parts)==len(paths),"镜头缓存数量不符")
    last=parts[-1][0]+parts[-1][1]
    plane=w*h//64
    total_t,total_a=vt(last),at(last)
    end=0
    with out.open("xb") as dst:
        dst.write(head(w,h,last))
        dst.truncate(size(w,h,last))
        for path,(start,n,usable,skip) in zip(paths,parts):
            g.check_stop()
            require(start>=0 and start%17==0 and start+skip==end and 0<=skip<usable<=n and start+n<=last,"镜头顺序或衔接无效")
            check(path,w,h,n)
            offset=vt(skip) if skip else 0
            with path.open("rb") as src:
                for channel in range(24):
                    src.seek(HEADER.size+(channel*vt(n)+offset)*plane)
                    dst.seek(HEADER.size+(channel*total_t+start//17*5+offset)*plane)
                    dst.write(src.read((vt(n)-offset)*plane))
                v_end=HEADER.size+24*vt(n)*plane
                a_end=HEADER.size+24*total_t*plane
                first=at(end)
                ticks=at(start+n)-first
                # Nearest absolute tick. A rounding carry can cost one tick.
                begin=max(0,at(n)-ticks)
                for channel in range(64):
                    src.seek(v_end+(channel*at(n)+begin)*4)
                    samples=src.read(ticks*4 if begin else min(at(n),ticks)*4)
                    if len(samples)<ticks*4:samples+=samples[-4:]
                    dst.seek(a_end+(channel*total_a+first)*4)
                    dst.write(samples)
            end=start+usable
    check(out,w,h,last)


def resize(src,out,w,h,weights,folder):
    if weights:
        model=folder/"resizer"
        if not model.exists():
            model.mkdir()
            (model/"model.safetensors").symlink_to(Path(weights).resolve(strict=True))
        g.run([g.BIN.with_name("StargateMedia"),"upscale",model,src,out,str(w),str(h),
               g.BIN.parent.parent/"Resources"])
    else:
        g.run([g.BIN.with_name("StargateChain"),"resize",src,out,str(w),str(h)])


def vae_view(s,tmp):
    """Encoding and decoding need neither the sampler nor its text encoder."""
    root=tmp/"FL2VA"
    for key,folder in (("vae","video_vae/source"),("audio_vae","audio_vae")):
        dest=root/folder
        dest.mkdir(parents=True,exist_ok=True)
        (dest/"model.safetensors").symlink_to(g.local(s[key]))
        config=g.MODELS/"FL2VA"/folder/"config.json"
        if config.is_file():(dest/"config.json").symlink_to(config)
    return root


def decode(s,src,out,tmp,frames,style):
    model=vae_view(s,tmp)
    guard={"off":0,"auto":1,"portrait":2}[style]
    g.run([g.BIN.with_name("StargateChain"),"decode",src,model/"video_vae/source",
           model/"audio_vae",out,str(frames),str(guard),g.BIN.parent.parent/"Resources"])
    info,duration,sound=g.probe(out)
    require(info and int(info.get("nb_frames",0))==frames and abs(duration-frames/24)<.045
            and (info["width"],info["height"])==(s["width"],s["height"]) and sound,
            "连续解码的尺寸、帧数或音轨不符")
