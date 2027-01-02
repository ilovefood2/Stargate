"""Bounded local RelayVSR windows and recoverable, silent 24 fps segments."""
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import tempfile

import pipeline as g

# Relay's native keyframe cadence. Decode a shared boundary, emit it only once.
SPAN = 15
PARTS = "relay-parts"


def axis(length, limit):
    if length <= limit:
        return [(0,length)]
    # Spread the tiles evenly; avoid a tiny final strip or a triple overlap.
    overlap=48
    count=math.ceil((length-overlap)/(limit-overlap))
    stride=math.ceil((length-overlap)/(count*16))*16
    return [(start,min(start+stride+overlap,length)) for start in range(0,length-overlap,stride)]


def windows(frames):
    batch=[]
    for frame in frames:
        if len(batch)==SPAN+1:
            yield batch,SPAN
            batch=batch[-1:]
        batch.append(frame)
    if batch:yield batch,len(batch)


def merge(canvas,tile,x,y,left):
    # Blend rows horizontally before the vertical pass.
    import numpy as np
    if left:
        ramp=np.arange(1,left+1,dtype=np.float32)[None,:,None]/(left+1)
        tile[:,:left]=np.rint(canvas[y:y+len(tile),x:x+left]*(1-ramp)+tile[:,:left]*ramp)
    canvas[y:y+len(tile),x:x+tile.shape[1]]=tile


def render_tiles(batch,count,infer,report,limit,tiles=None):
    import numpy as np
    h,w=batch[0].shape[:2]
    xs,ys=axis(w,limit),axis(h,limit)
    result=np.empty((count,2*h,2*w,3),dtype=np.uint8)
    for j,(y,end_y) in enumerate(ys):
        top=2*(ys[j-1][1]-y) if j else 0
        above=result[:,2*y:2*y+top].copy() if top else None
        for i,(x,end_x) in enumerate(xs):
            report(j*len(xs)+i,len(xs)*len(ys))
            shape=(count,2*(end_y-y),2*(end_x-x),3)
            if tiles and len(xs)*len(ys)>1:
                name=f"tile-{tiles.index['frames']}-{x}-{y}-{end_x}-{end_y}.rgb"
                tile=tiles.load(name,shape)
            else:tile=None
            if tile is None:tile=infer(batch,x,y,end_x,end_y,count)
            else:print(f"RelayVSR · 复用已校验画面块 {j*len(xs)+i+1}/{len(xs)*len(ys)}",flush=True)
            g.require(tile.shape==shape and tile.dtype==np.uint8,"RelayVSR 分块尺寸不符")
            if tiles and len(xs)*len(ys)>1:tiles.store(name,np.ascontiguousarray(tile))
            left=2*(xs[i-1][1]-x) if i else 0
            for dst,src in zip(result,tile):merge(dst,src,2*x,2*y,left)
            del tile
        if top:
            ramp=np.arange(1,top+1,dtype=np.float32)[:,None,None]/(top+1)
            for dst,src in zip(result[:,2*y:2*y+top],above):
                dst[:]=np.rint(src*(1-ramp)+dst*ramp)
            del above
    return result


def identity(spec):
    def stamp(name):
        p=Path(spec[name])
        st=p.stat()
        return [p.name,st.st_size,st.st_mtime_ns,st.st_dev,st.st_ino]
    data=[1,SPAN,spec["seed"],spec.get("relay_size"),*[stamp(k) for k in ("source","relay","decoder")]]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def checked(path,count,size):
    info,_,audio=g.probe(path)
    return (not audio and [info.get("width"),info.get("height")]==size and
            info.get("avg_frame_rate")=="24/1" and int(info.get("nb_frames",0))==count)


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()


def read_index(folder):
    path=folder/PARTS/"index.json"
    if folder.is_symlink() or path.parent.is_symlink() or path.is_symlink():return {}
    try:
        if path.stat().st_size>131072:return {}
        data=json.loads(path.read_text())
        if isinstance(data,dict) and isinstance(data.get("segments"),list):return data
    except (ValueError,OSError):pass
    return {}


def recover(spec,dest,key):
    old=spec.get("relay_resume")
    if not old:return None,[]
    g.require(isinstance(old,str) and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",old),"无效的超分恢复编号")
    folder=dest.parent/old
    index=read_index(folder)
    g.require(index.get("key")==key,"超分源文件、模型或参数已更改，请重新选择视频")
    return folder/PARTS,index["segments"]


def save_index(parts,index):
    temp=parts/"index.tmp"
    temp.write_text(json.dumps(index))
    temp.replace(parts/"index.json")


class Tiles:
    """Keep raw tiles for the current window only, until its MP4 is committed."""
    def __init__(self,parts,index,old):
        self.parts=parts
        self.index=index
        self.old=old
        self.previous=read_index(old.parent).get("tiles",{}) if old else {}

    def load(self,name,shape):
        import numpy as np
        if not self.old or not isinstance(self.previous,dict) or name not in self.previous:return None
        path=self.old/name
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size!=math.prod(shape):return None
            data=np.fromfile(path,dtype=np.uint8)
            if hashlib.sha256(data).hexdigest()==self.previous[name]:return data.reshape(shape)
        except (OSError,ValueError):pass
        return None

    def store(self,name,tile):
        temp=self.parts/"tile.tmp"
        tile.tofile(temp)
        temp.replace(self.parts/name)
        self.index["tiles"][name]=hashlib.sha256(memoryview(tile)).hexdigest()
        save_index(self.parts,self.index)

    def clear(self):
        for name in self.index["tiles"]:(self.parts/name).unlink(missing_ok=True)
        self.index["tiles"].clear()
        save_index(self.parts,self.index)


def run(spec,dest,frames,total,size,audio,render_part):
    """Only publish a segment after encoding, probing and hashing it."""
    key=identity(spec)
    old,records=recover(spec,dest,key)
    parts=dest/PARTS
    parts.mkdir(mode=0o700)
    index=dict(key=key,segments=[],total=total,frames=0,tiles={})
    tiles=Tiles(parts,index,old)
    for i,(batch,count) in enumerate(windows(frames)):
        name=f"{i:05d}.mp4"
        path=parts/name
        valid=False
        if i<len(records):
            prior=old/name
            entry=records[i]
            try:
                valid=(isinstance(entry,dict) and entry.get("frames")==count and not prior.is_symlink()
                       and prior.is_file() and digest(prior)==entry.get("sha256") and checked(prior,count,size))
            except (OSError,ValueError,TypeError):pass
            if valid:
                try:os.link(prior,path)
                except OSError:shutil.copyfile(prior,path)
        if not valid:
            with tempfile.TemporaryDirectory(dir=parts) as tmp:
                render_part(batch,count,index["frames"],Path(tmp),tiles)
                temp=Path(tmp)/"native.mp4"
                g.require(checked(temp,count,size),"超分分段校验失败")
                temp.rename(path)
        index["segments"].append(dict(frames=count,sha256=digest(path)))
        index["frames"]+=count
        saved=index["tiles"]
        index["tiles"]={}
        save_index(parts,index)
        for tile in saved:(parts/tile).unlink(missing_ok=True)
        verb="已恢复" if valid else "已保存"
        print(f'PROGRESS RelayVSR · {verb}第 {i+1} 段 {index["frames"]}/{max(total,index["frames"])}',flush=True)
    n=index["frames"]
    g.require(n and abs(n-total)<=1 and identity(spec)==key,"超分输入已变化或帧数不符")
    print(f"PROGRESS RelayVSR · 合并与校验 {n}/{n}",flush=True)
    manifest=parts/"list.txt"
    manifest.write_text("".join(f"file '{i:05d}.mp4'\n" for i in range(len(index["segments"]))))
    args=["-f","concat","-safe","1","-i",manifest]
    if audio:
        args+=["-i",spec["source"],"-map","0:v:0","-map","1:a:0","-af","asetpts=PTS-STARTPTS,apad",
               "-c:a","aac","-b:a","256k","-t",str(n/24)]
    out=parts/"joined.mp4"
    g.ff(*args,"-c:v","copy","-movflags","+faststart",out)
    v,d,sound=g.probe(out)
    g.require(int(v["nb_frames"])==n and abs(d-n/24)<.045 and sound==audio and
              [v["width"],v["height"]]==size,"超分合成校验失败")
    out.rename(dest/"native.mp4")
