"""Portable storyboard with explicit per-shot, output-frame anchor indices.

The local service previews a bounded archive without importing anything.
After a deliberate import confirmation, the same exact archive is checked
again and its PNGs enter the ordinary user-owned local library. No archive
member is ever extracted to a user-controlled path, no code is executed,
and no cloud/model action is part of either operation.
"""
import base64
import hashlib
import json
import re
import stat
import struct
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path

import pipeline as g
from pipeline import require

LIMIT=256<<20
PNG_LIMIT=64<<20
MANIFEST_LIMIT=1<<20
MEMBERS=257
FILE=re.compile(r"anchors/[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.png")
SECRET=re.compile(r"(?:hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|LLM_\d+_[A-Za-z0-9_-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
CONTROLS={
    "h3":"prompt clipSelect vaeVideo vaeAudio width height duration steps sampler seed loraSelect loraStrength macExport xaCurve xaAudio xaRefine xaAmount xaRelay xaCFG xaGuide xaMount xaSlg xaLayers xaSkipStrength xaFrom xaTo xaNegative xaCtrl xaEdge xaStrength xaStart xaEnd lvOn lvSecs lvWin lvOverlap lvFollow lvChain lvStyle lvFace lvLoop woCrf woMetal woResident woSteps woSpark woDNA woSpectral woPlato woJoin woReduce woReuse woLive woCount woFace sgAudio sgSize",
    "vace":"prompt vmRes vmAspect vmSec vmSteps vmSeed vmQuality vmCfg vmControl vmNegative",
    "ltx25":"prompt vmRes vmAspect vmSec vmSteps vmSeed vmQuality vmLtxOffload vmLtxStrength"
}

def exact(x,keys):
    return type(x) is dict and set(x)==set(keys)

def identifier(x):
    return type(x) is str and 0<len(x)<=256 and not re.search(r"[/\\\0\r\n]",x) and not SECRET.search(x)

def text(x,n):
    return type(x) is str and 0<len(x.strip())<=n and "\0" not in x and not SECRET.search(x)

def duplicate_keys(pairs):
    result={}
    for k,v in pairs:
        require(k not in result,"分镜包 JSON 包含重复字段")
        result[k]=v
    return result

def no_constant(_):
    raise ValueError("Invalid JSON constant")

def preset(p,fps):
    require(exact(p,("stargate_preset","version","kind","family","model","mode","controls","compute","extensions"))
            and p["stargate_preset"]=="generation" and type(p["version"]) is int and p["version"]==2
            and p["kind"]=="video" and p["mode"]=="flf2v" and type(p["family"]) is str and p["family"] in CONTROLS and identifier(p["model"]),
            "分镜包需要支持首尾帧的完整视频参数")
    family=p["family"];c=p["controls"];q=p["compute"];z=p["extensions"]
    require(type(c) is dict and c and set(c)<=set(CONTROLS[family].split()),"分镜包包含未知参数")
    for k,v in c.items():
        require(type(v) in (str,bool) and (type(v) is bool or len(v)<=8000 and "\0" not in v and not SECRET.search(v)),
                "分镜包参数无效")
        if k not in ("prompt","xaNegative","vmNegative"):
            require(type(v) is bool or not re.search(r"[/\\\r\n]",v),"分镜包参数不得包含路径")
    require(text(c.get("prompt"),4000 if family!="h3" else 8000),"分镜包缺少提示词")
    require(exact(q,("provider","gpu","standard","cache")) and q["provider"] in ("local","hyperstack","deepinfra_ssh","colab","modal","runpod","deepinfra")
            and (q["gpu"]=="" or identifier(q["gpu"])) and type(q["standard"]) is bool and type(q["cache"]) is bool,
            "分镜包仅允许运行环境提示，不接收节点或凭据")
    require(exact(z,("adapters","dials","short_edge")) and z["short_edge"] is None,"分镜包附加参数无效")
    for key,name in (("adapters","name"),("dials","id")):
        rows=z[key]
        require(type(rows) is list and len(rows)<=32 and (family=="h3" or not rows),"分镜包适配器无效")
        for row in rows:
            allowed={name,"strength"}|({"hold"} if name=="id" else set())
            require(type(row) is dict and set(row)<=allowed and identifier(row.get(name))
                    and type(row.get("strength")) in (float,int) and abs(row["strength"])<=5 and
                    ("hold" not in row or type(row["hold"]) is bool),"分镜包适配器参数无效")
    require((family=="h3" and fps==24) or (family=="vace" and p["model"]=="wan_vace_14b" and fps==16)
            or (family=="ltx25" and p["model"]=="ltx25_distilled_22b" and fps==24),"模型与分镜时间轴帧率不一致")
    if family=="ltx25":
        require(set(c)==set(CONTROLS[family].split()),"LTX 2.5 分镜包缺少完整参数")
        require(c.get("vmRes") in ("preview","480","720","1080") and c.get("vmSteps")=="11"
                and c.get("vmLtxOffload") in ("disk","cpu") and c.get("vmQuality") in ("native","720","1080")
                and (c["vmQuality"]=="native" or c["vmQuality"]==c["vmRes"]),"LTX 2.5 完整参数无效")
    return family

def manifest(raw):
    try:
        m=json.loads(raw.decode("utf-8"),object_pairs_hook=duplicate_keys,parse_constant=no_constant)
    except (UnicodeError,ValueError,RecursionError):raise ValueError("分镜包 manifest.json 无效") from None
    require(exact(m,("stargate_storyboard","version","title","fps","preset","shots")) and
            m["stargate_storyboard"]=="timeline" and type(m["version"]) is int and m["version"]==1
            and text(m["title"],180) and type(m["fps"]) is int and m["fps"] in (16,24)
            and type(m["shots"]) is list and 1<=len(m["shots"])<=128,"不支持的分镜包格式")
    fps=m["fps"];family=preset(m["preset"],fps)
    limit=360 if family=="h3" else 80 if family=="vace" else 72 if m["preset"]["controls"]["vmRes"]=="1080" else 120
    used=set()
    for shot in m["shots"]:
        require(exact(shot,("title","frames","seed","prompt","keyframes")) and text(shot["title"],180)
                and type(shot["frames"]) is int and (5 if family=="h3" else 2)<=shot["frames"]<=limit and
                type(shot["seed"]) is int and 0<=shot["seed"]<2**31 and
                text(shot["prompt"],8000 if family=="h3" else 4000) and type(shot["keyframes"]) is list,
                "分镜时长、种子或提示词无效")
        keys=shot["keyframes"];n=len(keys)
        require(2<=n<=(5 if family=="ltx25" else 2),"此模型只支持每镜首尾帧，LTX 2.5 支持最多五个时序帧")
        frames=[];files=[]
        for key in keys:
            require(exact(key,("frame","file")) and type(key["frame"]) is int and
                    type(key["file"]) is str and FILE.fullmatch(key["file"]) is not None and ".." not in key["file"],
                    "关键帧文件名或帧号无效")
            frames.append(key["frame"]);files.append(key["file"]);used.add(key["file"])
        require(len(set(files))==n and frames==sorted(set(frames)) and frames[0]==0 and frames[-1]==shot["frames"]-1,
                "关键帧必须从 0 到本镜最后一帧，严格按时间排列")
    require(len(used)<MEMBERS,"分镜包素材过多")
    return m,used

def png(path,size):
    # Validate bounded still PNG framing and CRC, not merely an extension.
    # APNG and excessive decoded surfaces are rejected before codec probing.
    with path.open("rb") as f:
        require(f.read(8)==b"\x89PNG\r\n\x1a\n","关键帧不是 PNG 图片")
        first=True;seen_data=False
        while True:
            header=f.read(8)
            require(len(header)==8,"PNG 截断")
            length,kind=struct.unpack(">I4s",header)
            require(length<=size and f.tell()+length+4<=size,"PNG 块长度无效")
            require(kind not in (b"acTL",b"fcTL",b"fdAT"),"分镜关键帧必须是静态 PNG")
            if first:
                require(kind==b"IHDR" and length==13,"PNG 缺少有效图像头")
                data=f.read(length);w,h=struct.unpack(">II",data[:8])
                require(0<w<=4096 and 0<h<=4096 and w*h<=4096*2160,"关键帧尺寸过大")
                checksum=zlib.crc32(data,zlib.crc32(kind));first=False
            else:
                require(kind!=b"IHDR","PNG 重复图像头")
                checksum=zlib.crc32(kind);left=length
                while left:
                    d=f.read(min(left,1<<20));require(bool(d),"PNG 截断")
                    checksum=zlib.crc32(d,checksum);left-=len(d)
            crc=f.read(4)
            require(len(crc)==4 and struct.unpack(">I",crc)[0]==checksum,"PNG 校验失败")
            if kind==b"IDAT":seen_data=True
            if kind==b"IEND":
                require(seen_data and length==0 and f.tell()==size,"PNG 含不支持的尾部数据")
                return w,h

def thumbnail(path):
    result=subprocess.run(["ffmpeg","-v","error","-nostdin","-threads","1","-f","png_pipe",
        "-i",str(path),"-map","0:v:0","-frames:v","1","-an","-sn","-threads","1",
        "-vf","scale=240:160:force_original_aspect_ratio=decrease,setsar=1","-map_metadata","-1",
        "-c:v","mjpeg","-q:v","5","-f","image2pipe","pipe:1"],env=g.CLEAN,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15)
    require(result.returncode==0 and 0<len(result.stdout)<=256*1024 and result.stdout.startswith(b"\xff\xd8"),
            "关键帧图片无法解码")
    return base64.b64encode(result.stdout).decode("ascii")

def inspect(file,root,*,thumbnails=True):
    """Inspect only; unpack into fixed ephemeral names, never supplied paths."""
    with zipfile.ZipFile(file) as z:
        infos=z.infolist()
        require(1<len(infos)<=MEMBERS and not z.comment,"分镜包文件数量或注释无效")
        names={}
        total=0
        for entry in infos:
            name=entry.filename;mode=stat.S_IFMT(entry.external_attr>>16)
            require(name==entry.orig_filename and name.casefold() not in names and
                    (name=="manifest.json" or FILE.fullmatch(name) is not None and ".." not in name)
                    and not entry.is_dir() and mode in (0,stat.S_IFREG)
                    and not (entry.flag_bits&1) and entry.compress_type==zipfile.ZIP_STORED
                    and 0<entry.file_size==entry.compress_size<=(MANIFEST_LIMIT if name=="manifest.json" else PNG_LIMIT),
                    "分镜包禁止路径、链接、额外文件、重复项或压缩的图片")
            names[name.casefold()]=entry;total+=entry.file_size
        require(total<=LIMIT and "manifest.json" in names,"分镜包过大或缺少 manifest.json")
        m,used=manifest(z.read("manifest.json"))
        require(set(z.namelist())=={"manifest.json",*used},"分镜包文件必须与关键帧清单完全匹配")
        anchors=[];paths={}
        for i,name in enumerate(sorted(used)):
            path=root/f"anchor-{i:04d}.png";entry=z.getinfo(name)
            h=hashlib.sha256()
            with z.open(entry) as src,path.open("xb") as out:
                count=0
                while data:=src.read(1<<20):
                    count+=len(data);require(count<=entry.file_size,"关键帧大小无效")
                    out.write(data);h.update(data)
            require(count==entry.file_size,"关键帧大小不符")
            w,hh=png(path,count)
            # Decode the actual bytes even on the commit path (no trusted
            # preview assumed). Encoded thumbnails are only returned locally.
            thumb=thumbnail(path)
            record=dict(file=name,width=w,height=hh,bytes=count,sha256=h.hexdigest())
            if thumbnails:record["thumbnail"]=thumb
            anchors.append(record);paths[name]=path
        digests={a["file"]:a["sha256"] for a in anchors}
        for shot in m["shots"]:
            require(len({digests[k["file"]] for k in shot["keyframes"]})==len(shot["keyframes"]),
                    "同一镜的关键帧不能是重复图像")
        return m,anchors,paths

def receive(stream,size,library,expected=None):
    require(type(size) is int and 0<size<=LIMIT,"分镜包不得超过 256 MiB")
    if expected is not None:require(type(expected) is str and re.fullmatch(r"[0-9a-f]{64}",expected),"请先核对分镜包预览")
    require(library.folder.is_dir() and not library.folder.is_symlink(),"素材库路径异常")
    g.room(library.folder,3*size+4*g.GIB)
    with tempfile.TemporaryDirectory(dir=library.folder.parent,prefix=".storyboard-import-") as tmp:
        root=Path(tmp);archive=root/"bundle.zip";h=hashlib.sha256();left=size
        with archive.open("xb") as out:
            while left:
                data=stream.read(min(1<<20,left));require(bool(data),"分镜包上传中断")
                out.write(data);h.update(data);left-=len(data)
        digest=h.hexdigest()
        with archive.open("rb") as source:require(source.read(4)==b"PK\x03\x04","请选择标准 ZIP 分镜包")
        require(expected is None or digest==expected,"分镜包已改变，请重新预览")
        try:m,anchors,paths=inspect(archive,root,thumbnails=expected is None)
        except (OSError,zipfile.BadZipFile,subprocess.TimeoutExpired,RuntimeError) as e:raise ValueError("分镜包或关键帧无法验证") from None
        if expected is None:
            return dict(digest=digest,manifest=m,anchors=anchors,total_bytes=sum(a["bytes"] for a in anchors),
                        total_frames=sum(s["frames"] for s in m["shots"]))
        # All metadata and images passed before the first library write.
        ids={}
        for a in anchors:
            with paths[a["file"]].open("rb") as image:
                ids[a["file"]]=library.receive(image,a["bytes"],"png",Path(a["file"]).name)["path"]
        return dict(digest=digest,manifest=m,assets=ids)
