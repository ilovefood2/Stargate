"""Two-resolution and overlapping-window schedules for the local Metal worker."""
import math
import tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as g
import take_latent as lt


def expand(src,dst,w,h,W,H,n,seed,sigma):
    import numpy as np
    from scipy.fft import dctn,idctn
    lt.check(src,w,h,n)
    g.require(0<sigma<1 and 0<w<W and 0<h<H,"无效的频谱边界")
    r=math.sqrt(W*H/(w*h))
    k=r/(1+(r-1)*sigma)
    rng=np.random.default_rng(seed)
    with src.open("rb") as a,dst.open("xb") as b:
        b.write(lt.head(W,H,n))
        a.seek(lt.HEADER.size)
        for _ in range(24*lt.vt(n)):
            x=np.fromfile(a,"<f4",(w//16)*(h//16)).reshape(h//16,w//16)
            high=rng.standard_normal((H//16,W//16),dtype=np.float32)*sigma
            high[:h//16,:w//16]=dctn(x,norm="ortho")
            y=idctn(high*k,norm="ortho")
            g.require(np.isfinite(y).all(),"频谱扩展溢出")
            y.tofile(b)
        b.write(a.read())
    lt.check(dst,W,H,n)


def spectral(s,dest,tmp,metal,session):
    import jobs
    W,H=s["width"],s["height"]
    w,h=[32*round(v*.75/32) for v in (W,H)]
    n=s["frames"]+(5-s["frames"])%17
    stop=max(1,s["steps"]//3)
    low,high=tmp/"coarse.h3lt",tmp/"expanded.h3lt"
    boundary=tmp/"boundary"
    g.say(f"STAGE Spectral · 前 {stop} 步 {w}×{h} · 之后 {W}×{H}")
    with_temp=dict(s,width=w,height=h,frames=n,save_latent=low,latent_only=1,
                   end_step=stop,sigma_file=boundary)
    coarse=tmp/'coarse'
    coarse.mkdir()
    metal(with_temp,coarse,coarse,session=session)
    g.check_stop()
    g.run([jobs.PY,"-Bu",__file__,low,high,*map(str,(w,h,W,H,n,s["seed"],float(boundary.read_text())))])
    full=dict(s,frames=n,from_state=high,start_step=stop,end_step=s["steps"],
              spectral_scale=math.sqrt(W*H/(w*h)))
    metal(full,dest,tmp,session=session)


def merge(left,right,w,h,n,m,overlap):
    """Mean of paired video and audio tokens. Non-overlapping rows are untouched."""
    from array import array
    lt.check(left,w,h,n)
    lt.check(right,w,h,m)
    plane=(w//16)*(h//16)
    with left.open("r+b") as a,right.open("r+b") as b:
        for channels,base_a,base_b,len_a,len_b,count in (
                (24,0,0,lt.vt(n)*plane,lt.vt(m)*plane,lt.vt(overlap)*plane),
                (64,24*lt.vt(n)*plane,24*lt.vt(m)*plane,lt.at(n),lt.at(m),lt.at(overlap))):
            for i in range(channels):
                pa=lt.HEADER.size+4*(base_a+(i+1)*len_a-count)
                pb=lt.HEADER.size+4*(base_b+i*len_b)
                a.seek(pa)
                b.seek(pb)
                x,y=array("f"),array("f")
                x.fromfile(a,count)
                y.fromfile(b,count)
                z=array("f",((v+u)*.5 for v,u in zip(x,y)))
                a.seek(pa)
                b.seek(pb)
                z.tofile(a)
                z.tofile(b)


def joint(s,tmp,metal):
    from longform import _part,_select_videos
    cfg=s["longform"]
    parts=cfg["parts"]
    w,h=s["width"],s["height"]
    steps=s["steps"]
    warm=s["join_mode"]=="warmup"
    rounds=min(2,steps-1) if warm else steps
    g.room(tmp,5*g.GIB+2*sum(lt.size(w,h,n) for _,n,_,_ in parts))
    windows=[]
    for i,(start,n,end,skip) in enumerate(parts):
        work=tmp/f"joint{i}"
        work.mkdir()
        prompt=cfg["prompts"][i if len(cfg["prompts"])>1 else 0]
        sub=dict(s,frames=n,seconds=n/24,seed=(s["seed"]+i)%2147483648,prompt=prompt)
        if i:sub.pop("first",None)
        if i+1<len(parts):sub.pop("last",None)
        _part(s,sub,start,n,work)
        _select_videos(s,sub,i)
        windows.append((work,sub))
    prev=[]
    for step in range(rounds):
        states=[]
        for i,(work,sub) in enumerate(windows):
            g.check_stop()
            g.say(f"STAGE {s['join_mode']} · {step+1}/{rounds} · {i+1}/{len(parts)}")
            path=work/f"state{step}.h3lt"
            opts=dict(sub,start_step=step,end_step=step+1,latent_only=1,save_latent=path)
            if step:opts["from_state"]=prev[i]
            with tempfile.TemporaryDirectory(dir=work) as scratch:
                metal(opts,work,Path(scratch))
            lt.check(path,w,h,sub["frames"])
            if i:merge(states[-1],path,w,h,parts[i-1][1],parts[i][1],parts[i][3])
            states.append(path)
        for path in prev:path.unlink()
        prev=states
    tail=None
    for i,(work,sub) in enumerate(windows):
        opts=dict(sub,start_step=rounds,end_step=steps,from_state=prev[i])
        if warm:
            if tail:opts.update(continue_latent=tail,overlap=parts[i][3])
            if i+1<len(parts):
                tail=work/"final.h3lt"
                opts["save_latent"]=tail
        metal(opts,work,work)
        yield i,work/"native.mp4"


if __name__=="__main__":
    expand(Path(sys.argv[1]),Path(sys.argv[2]),*map(int,sys.argv[3:9]),float(sys.argv[9]))
