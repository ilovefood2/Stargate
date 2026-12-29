"""Local, bounded pose-based retiming. Source frames and audio stay on their clock."""
from fractions import Fraction
import math
import statistics
import subprocess as sp

import pipeline as g

# Left/right shoulders, elbows, wrists, hips, knees, ankles, neck, root, nose.
PARENTS=(12,12,0,1,0,1,13,13,6,7,6,7,13,12,12)
WEIGHTS=(1,1,2,2,2,2,.8,.8,1.5,1.5,2,2,.5,.5,.45)


def _parse(value):
    if not value:return None
    fields=list(map(int,value.split(",")))
    if len(fields)!=3*len(PARENTS):raise ValueError("姿态分析数据不完整")
    pts=[(x/10000,y/10000,math.sqrt(c/1000)) for x,y,c in zip(fields[::3],fields[1::3],fields[2::3])]
    if not pts[12][2] or not pts[13][2] or sum(c>0 for x,y,c in pts)<8:return None
    return pts


def _features(track):
    # Normalize each performer once per shot. Per-frame normalization would
    # erase real changes in stance and exaggerate single-frame detection noise.
    lengths=[math.dist(p[12][:2],p[13][:2]) for p in track if p]
    if not lengths:return [None]*len(track)
    scale=.27/max(.04,statistics.median(lengths))
    out=[]
    for p in track:
        if not p:
            out.append(None)
            continue
        cx=(p[12][0]+p[13][0])/2
        cy=(p[12][1]+p[13][1])/2
        out.append([((x-cx)*scale,(y-cy)*scale,(x-p[k][0])*scale,(y-p[k][1])*scale,c,bool(p[k][2]))
                    for (x,y,c),k in zip(p,PARENTS)])
    return out


def _distance(a,b):
    if not a or not b:return .095
    value=mass=0.
    for u,v,weight in zip(a,b,WEIGHTS):
        confidence=u[4]*v[4]*weight
        if not confidence:continue
        absolute=min(.195,math.hypot(u[0]-v[0],u[1]-v[1]))
        if u[5] and v[5]:
            relative=min(.195,math.hypot(u[2]-v[2],u[3]-v[3]))
            absolute=(absolute+relative)*.5
        value+=absolute*confidence
        mass+=confidence
    return value/mass if mass>=4.5 else .095


def _warp(left,right,hz):
    """A banded monotone path with a penalty for speed and acceleration changes."""
    n=len(left)
    zero=[0.]*n
    if n<max(10,round(hz*.8)):return zero
    a,b=_features(left),_features(right)
    radius=min(round(.90*hz),n//3)
    step=max(2,round(hz/6))
    if radius<2:return zero
    errors=[{d:_distance(b[i],a[i+d]) for d in range(max(-i,-radius),min(n-i,radius+1))}
            for i in range(n)]
    before=sum(r[0] for r in errors)
    # A short, mistimed gesture can matter even in a mostly stationary shot.
    if before/n<.002:return zero
    # At each knot the state is (generated-frame offset, offset change).
    # Paths stay inside this shot and meet the original clock at both ends.
    knots=list(range(0,n-1,step))
    if n-1-knots[-1]<step/2:knots.pop()
    knots.append(n-1)
    scores={(0,0):0.}
    parents=[]
    for start,end in zip(knots,knots[1:]):
        span=end-start
        choices={}
        back={}
        for (offset,last),score in scores.items():
            for delta in range(-(span//2),span+1):
                off=offset+delta
                if abs(off)>radius or end+off>=n or (end==n-1 and off):continue
                key=off,delta
                cost=score+.007*(delta-last)**2/span
                if key not in choices or cost<choices[key]:
                    choices[key]=cost
                    back[key]=(offset,last)
        for (off,delta),score in choices.items():
            loss=.016*delta*delta/span
            for i in range(1,span+1):
                d=off-delta+round(delta*i/span)
                loss+=errors[start+i][d]+.015*(d/radius)**2
            choices[off,delta]=score+loss
        parents.append(back)
        scores=choices
    key=min(scores,key=scores.get)
    offsets=[0.]*n
    for i in reversed(range(len(parents))):
        start,end=knots[i:i+2]
        off,delta=key
        for k in range(start+1,end+1):
            offsets[k]=off-delta*(end-k)/(end-start)
        key=parents[i][key]
    # Smooth the time map only, never the detected poses or image geometry.
    for _ in range(max(1,round(hz/6))):
        offsets=[0.]+[(x+2*y+z)/4 for x,y,z in zip(offsets,offsets[1:],offsets[2:])]+[0.]
    after=sum(r[round(d)] for r,d in zip(errors,offsets))
    if after>before*.95 or (before-after)/n<.002 or after/n>.105:return zero
    return offsets


def timeline(rows,count,stride,fps):
    """Return the left input frame for each output frame in the selected interval."""
    samples=[]
    for line in rows:
        cut,left,right=line.rstrip("\n").split("|")
        samples.append((cut=="1",_parse(left),_parse(right)))
    g.require(len(samples)==(count+stride-1)//stride,"姿态采样帧数不符，请重试")
    hz=float(fps)/stride
    offsets=[0.]*len(samples)
    # Split at hard cuts and sustained gaps. Missing people, cards and
    # ambiguous groups must never be matched to another shot.
    first=last=None
    for i,(cut,left,right) in enumerate(samples+[(True,None,None)]):
        if first is not None and (cut or i-last>max(2,round(.2*hz))):
            a,b=first,last+1
            offsets[a:b]=_warp([x[1] for x in samples[a:b]],[x[2] for x in samples[a:b]],hz)
            first=last=None
        if left and right:
            if first is None:first=i
            last=i
    offsets.append(0.)
    positions=[]
    for i in range(count):
        k,r=divmod(i,stride)
        positions.append(i+offsets[k]*(stride-r)+offsets[k+1]*r)
    g.require(positions[0]==0 and positions[-1]==count-1 and all(
        x<=y for x,y in zip(positions,positions[1:])),"动作校准时间顺序无效")
    return positions


def analyze(args,filters,edit,width,height,tmp):
    """Pipe synchronized downscaled samples to Vision. Nothing leaves this Mac."""
    helper=g.BIN.with_name("StargatePose")
    g.require(helper.is_file(),"找不到本机动作分析组件，请检查应用版本")
    start,end=edit["start_frame"],edit["end_frame"]
    count=end-start
    fps=Fraction(edit["fps"])
    stride=max(1,math.ceil(float(fps)/24),math.ceil(count/7200))
    ratio=min(570/max(width,height),320/min(width,height))
    w,h=(max(32,round(s*ratio/2)*2) for s in (width,height))
    graph=filters+[f"[left][right]hstack=inputs=2:shortest=1,trim=start_frame={start}:end_frame={end},"
                   f"select='not(mod(n,{stride}))',scale={2*w}:{h},format=rgb24[poses]"]
    cmd=["ffmpeg","-nostdin","-v","error","-xerror",*args,"-filter_complex",";".join(graph),
         "-map","[poses]","-fps_mode","passthrough","-f","rawvideo","-"]
    with (tmp/"poses.txt").open("xb") as samples,sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.DEVNULL,env=g.CLEAN) as decoder:
        try:
            result=sp.run([helper,str(w),str(h)],stdin=decoder.stdout,stdout=samples,
                          env=g.CLEAN,stderr=sp.DEVNULL,timeout=1800)
            decoder.stdout.close()
            g.require(result.returncode==0 and decoder.wait(timeout=10)==0,"无法分析人体动作，可关闭自动校准后导出")
        finally:
            if decoder.poll() is None:decoder.terminate()
    with (tmp/"poses.txt").open() as stream:
        return timeline(stream,count,stride,fps)


def map_filter(positions,rate,smooth,tmp):
    """Use FFmpeg input PTS from the generated side only. The map is private to this export."""
    multiple=2 if smooth else 1
    indices=[math.floor(x*multiple+.5) for x in positions]
    changes=[abs(i-k*multiple) for k,i in enumerate(indices)]
    summary=dict(applied=any(changes),smooth=bool(smooth and any(changes)),
                 adjusted_frames=sum(x>0 for x in changes),
                 max_shift_ms=round(1000*max(changes)/multiple/float(rate)))
    if not summary["applied"]:return "",summary
    tb=f"{rate.denominator}/{rate.numerator}"
    with (tmp/"motion.map").open("x",encoding="ascii") as f:
        for dst,src in enumerate(indices):f.write(f"{src} {dst} {tb}\n")
    dense=rate*multiple
    prefix=(f"tpad=stop_mode=clone:stop=3,minterpolate=fps={dense}:mi_mode=mci:mc_mode=aobmc:"
            "me_mode=bidir:me=epzs:mb_size=16:search_param=16:vsbmc=1," if smooth else "")
    return (prefix+f"settb={dense.denominator}/{dense.numerator},setpts=N,"
            f"fsync=file=motion.map,settb={tb},setpts=N"),summary
