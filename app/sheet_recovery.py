"""Private, local-only recovery for incomplete four-view image tasks.

Only generated PNG panels and a small integrity receipt are retained. No
original reference image, prompt, face data, endpoint or credential is copied.
A resumed task snapshots the prior approved prefix, never regenerates it.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import tempfile

import pipeline as g
from pipeline import require
import work_hold

FOLDER="sheet-recovery"
JOB=re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}")
NAME=re.compile(r"(?:raw|panel|candidate)-[0-3]-[0-9a-f]{24}[.]png")
LIMIT=128*1024**2
MAX_RECEIPT=32768

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()

def png_size(path):
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and not path.is_symlink() and 24<st.st_size<=LIMIT,
            "设定图恢复文件格式无效")
    with path.open("rb") as f:header=f.read(24)
    require(header[:8]==b"\x89PNG\r\n\x1a\n" and header[12:16]==b"IHDR","设定图恢复图片无效")
    w,h=struct.unpack(">II",header[16:24])
    require(64<=w<=2048 and 64<=h<=2048,"设定图恢复图片尺寸无效")
    return (w,h)

def model_fingerprint(path):
    """Stat actual selected model components, never scan or hash huge weights."""
    p=Path(path)
    if not p.exists():return str(p)
    def sig(x):
        st=x.stat()
        return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]
    if p.is_file():return [str(p),sig(p)]
    rows=[]
    for i,f in enumerate(sorted(p.rglob("*"))):
        require(i<2048,"模型目录过大，无法安全核对恢复参数")
        if f.is_file():
            rows.append([str(f.relative_to(p)),sig(f)])
    return [str(p),sig(p),rows]

def scope(s):
    """Stable hash only. Source/parameter changes cannot reuse old accepted views."""
    import image_models as im
    keys=set(im.IMAGE_FIELDS)|{"image_engine","width","height","seed","steps","prompt","mode"}
    fields={k:s[k] for k in sorted(keys) if k in s and k not in ("composite","manual_mask")}
    refs=s.get("sources",s.get("images",[]))
    # Match original content, not a renamed or edited ID. The hash includes
    # its ordered reference role in the normalized settings above.
    fields["refs"]=[[str(Path(p).name),sha(Path(p))] for p in refs]
    fields["engine"]=s.get("local_backend",s.get("backend"))
    fields["runtime"]="cloud" if s.get("cloud") else "local"
    if s.get("cloud"):
        fields["weights"]=s.get("weights")
        fields["cuda"]=s.get("cuda")
        fields["license"]=s.get("model_license")
    else:
        fields["models"]=[model_fingerprint(s[k]) for k in ("model","clip") if s.get(k)]
    return hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def private(folder,create=False):
    if create:
        try:folder.mkdir(mode=0o700)
        except FileExistsError:pass
    st=folder.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077,
            "设定图恢复目录不安全")
    return folder

def safe_file(folder,entry):
    name=entry.get("file")
    require(isinstance(name,str) and NAME.fullmatch(name),"恢复分栏名称无效")
    path=folder/name
    require(png_size(path)==tuple(entry["size"]) and re.fullmatch("[0-9a-f]{64}",entry["sha256"])
            and sha(path)==entry["sha256"],"设定图恢复分栏已变化")
    return path

def copy_png(folder,kind,index,path):
    path=Path(path)
    size=png_size(path);digest=sha(path)
    name=f"{kind}-{index}-{digest[:24]}.png"
    dest=folder/name
    if not dest.exists():
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=folder,prefix=".panel-",delete=False) as f:
                tmp=Path(f.name)
                with path.open("rb") as src:shutil.copyfileobj(src,f,1<<20)
                f.flush();os.fsync(f.fileno())
            require(sha(tmp)==digest,"设定图恢复复制校验失败")
            tmp.replace(dest);tmp=None
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    row=dict(file=name,size=list(size),sha256=digest)
    safe_file(folder,row)
    return row

def read(job,*,verify=True):
    import character_sheet as sheet
    require(isinstance(job,str) and JOB.fullmatch(job),"设定图恢复编号无效")
    parent=g.HISTORY/job
    require(parent.is_dir() and not parent.is_symlink() and not (parent/"image.png").exists(),"该任务没有未完成设定图")
    folder=private(parent/FOLDER)
    receipt=folder/"checkpoint.json"
    st=receipt.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=MAX_RECEIPT and st.st_uid==os.getuid() and not st.st_mode&0o077,
            "设定图恢复记录无效")
    data=json.loads(receipt.read_text())
    require(isinstance(data,dict) and data.get("schema")==1 and re.fullmatch("[0-9a-f]{64}",data.get("scope","")),
            "设定图恢复记录无效")
    requested,actual=tuple(data["requested"]),tuple(data["actual"])
    require(requested in sheet.SIZES and actual in sheet.SIZES,"恢复版式无效")
    accepted=data["accepted"];candidates=data["candidates"];attempts=data["attempts"]
    require(type(accepted) is list and len(accepted)<=4 and type(candidates) is list and len(candidates)<=3
            and type(attempts) is list and len(attempts)==4 and all(type(n) is int and 0<=n<=100000 for n in attempts),
            "设定图恢复记录无效")
    for i,row in enumerate(accepted):
        target=(sheet.SIZES[actual] if i else actual[0]-3*sheet.SIZES[actual],actual[1])
        require(row.get("index")==i and tuple(row["raw"]["size"])==(sheet.working_width(*requested,i),requested[1])
                and tuple(row["panel"]["size"])==target and row["method"] in ("crop","fit") and type(row["padded"]) is bool,
                "已通过分栏尺寸无效")
        if verify:
            safe_file(folder,row["raw"]);safe_file(folder,row["panel"])
    for row in candidates:
        require(row.get("index")==len(accepted) and len(accepted)<4 and type(row.get("reason")) is str and len(row["reason"])<=200
                and type(row.get("seed")) is int and 0<=row["seed"]<2**31
                and tuple(row["raw"]["size"])==(sheet.working_width(*requested,row["index"]),requested[1]),
                "待检查分栏记录无效")
        if verify:safe_file(folder,row["raw"])
    return folder,data

def files(data):
    return [part for row in data["accepted"] for part in (row["raw"],row["panel"])]+[row["raw"] for row in data["candidates"]]

def public(job):
    try:
        folder,data=read(job,verify=True)
        return dict(job_id=job,accepted=[dict(index=x["index"],file=x["panel"]["file"]) for x in data["accepted"]],
                    candidates=[dict(index=x["index"],file=x["raw"]["file"],reason=x["reason"],seed=x["seed"]) for x in data["candidates"]],
                    layout=data["actual"],remaining=4-len(data["accepted"]))
    except (ValueError,OSError,TypeError,KeyError,AttributeError):return None

def image_path(job,name):
    folder,data=read(job,verify=False)
    allowed={x["file"]:x for x in files(data)}
    require(isinstance(name,str) and name in allowed,"找不到恢复分栏")
    return safe_file(folder,allowed[name])

def resolve(s,job):
    import character_sheet as sheet
    require(s.get("character_sheet") and isinstance(job,str) and JOB.fullmatch(job),"设定图恢复编号无效")
    parent=g.HISTORY/job
    require(not work_hold.writing(parent),"设定图仍在生成；请等待停止")
    folder,data=read(job)
    require(data["scope"]==scope(s),"原人物描述、模型、参考图或参数已改变，无法安全续用分栏；请恢复原参数")
    require(len(data["accepted"]) or any(data["attempts"]),"没有可恢复的分栏")
    return dict(job=job,folder=str(folder),data=data,
                paths=[str(folder/"checkpoint.json"),*[str(safe_file(folder,x)) for x in files(data)]])

class Save:
    def __init__(self,s,dest):
        self.dest=Path(dest);self.key=scope(s);self.folder=self.dest/FOLDER
    def write(self,requested,actual,records,frames,candidates,attempts):
        folder=private(self.folder,True)
        accepted=[dict(index=r["index"],raw=copy_png(folder,"raw",r["index"],r["raw"]),
                       panel=copy_png(folder,"panel",r["index"],f["path"]),method=f["method"],padded=f["padded"])
                  for r,f in zip(records,frames)]
        failed=[dict(index=r["index"],raw=copy_png(folder,"candidate",r["index"],r["raw"]),
                     reason=r["reason"][:200],seed=r["seed"]) for r in candidates]
        data=dict(schema=1,scope=self.key,requested=list(requested),actual=list(actual),
                  accepted=accepted,candidates=failed,attempts=list(attempts))
        with tempfile.NamedTemporaryFile(dir=folder,mode="w",prefix=".receipt-",delete=False) as f:
            pending=Path(f.name);json.dump(data,f,ensure_ascii=False,separators=(",",":"));f.flush();os.fsync(f.fileno())
        try:pending.replace(folder/"checkpoint.json")
        finally:pending.unlink(missing_ok=True)
        keep={x["file"] for x in files(data)}
        for p in folder.iterdir():
            if NAME.fullmatch(p.name) and p.name not in keep and p.is_file() and not p.is_symlink():p.unlink()
    def clear(self):
        clear(self.folder)

def clear(folder):
    try:private(folder)
    except FileNotFoundError:return
    # Do not recursively remove arbitrary files placed by the user.
    for p in folder.iterdir():
        if (NAME.fullmatch(p.name) or p.name=="checkpoint.json") and p.is_file() and not p.is_symlink():
            p.unlink()
    try:folder.rmdir()
    except OSError:pass

def discard(job):
    require(isinstance(job,str) and JOB.fullmatch(job),"设定图恢复编号无效")
    parent=g.HISTORY/job
    with work_hold.hold(parent,exclusive=True):
        folder,_=read(job,verify=False)
        clear(folder)
    return dict(ok=True)

def manual_finish(job,name,confirmed):
    """Publish a new local sheet only after explicit visual rear-view approval."""
    import character_sheet as sheet
    import time,uuid
    require(confirmed is True and isinstance(job,str) and JOB.fullmatch(job),"请人工核对并确认完整单人背面")
    parent=g.HISTORY/job
    with work_hold.hold(parent,exclusive=True):
        folder,data=read(job)
        require(len(data["accepted"])==3,"须有三个已通过的视角才可本机合成")
        match=next((r for r in data["candidates"] if r["raw"]["file"]==name and r["index"]==3),None)
        require(match is not None and match["reason"] in sheet.MANUAL_REAR_REASONS,
                "仅可人工核对姿态或脚踝识别不确定的背面候选；已知构图错误不可采用")
        raw=safe_file(folder,match["raw"]);raw_size=tuple(match["raw"]["size"])
        actual=tuple(data["actual"]);target=(sheet.SIZES[actual],actual[1])
        raw_geometry=sheet.inspect(raw)
        problem=sheet.manual_rear_uncertainty(raw_geometry,raw_size)
        require(not problem,"该背面候选仍不可采用 · "+problem)
        problem,rect=sheet.whole_frame_rect(raw_geometry,raw_size,target)
        require(not problem,"该背面候选无法完整放入分栏 · "+problem)
        meta=parent/"job.json"
        require(not meta.is_symlink() and meta.is_file() and meta.stat().st_size<=1<<20,"原任务参数不可用")
        settings=json.loads(meta.read_text())
        require(settings.get("mode")=="image" and settings.get("character_sheet") is True and
                [settings.get("width"),settings.get("height")]==data["requested"],"原任务参数与设定图不符")
        # Save as a separate local assembly. The original failed task and its
        # actual remote usage remain unchanged; no model inference or upload.
        with tempfile.TemporaryDirectory(prefix=".sheet-manual-",dir=g.HISTORY) as tmp:
            root=Path(tmp)
            back=root/"back.png"
            padded=sheet.fit_frame(raw,back,target,rect)
            require(png_size(back)==target,"人工核对背面尺寸无效")
            problem=sheet.manual_rear_uncertainty(sheet.inspect(back),target)
            require(not problem,"合成后的背面仍不可采用 · "+problem)
            frames=[dict(path=safe_file(folder,row["panel"]),method=row["method"],padded=row["padded"])
                    for row in data["accepted"]]+[dict(path=back,method="fit",padded=padded)]
            pending=root/"image.png"
            g.ff(*[arg for frame in frames for arg in ("-i",frame["path"])],
                 "-filter_complex","[0:v][1:v][2:v][3:v]hstack=inputs=4,format=rgb24","-frames:v","1",pending)
            require(png_size(pending)==actual,"本机合成设定图尺寸无效")
            # A private new job folder is published only after complete pixel
            # and metadata verification. No original checkpoints are deleted.
            dest=g.HISTORY/(time.strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8])
            stage=root/"complete"
            stage.mkdir(mode=0o700)
            pending.replace(stage/"image.png")
            settings.update(sheet_manual_reviewed=True,sheet_manual_source=job)
            settings.pop("sheet_resume",None)
            for key in list(settings):
                if key.startswith("license_"):settings.pop(key,None)
            (stage/"job.json").write_text(json.dumps(settings,ensure_ascii=False,indent=2))
            (stage/"render.log").write_text("STAGE 使用此前通过分栏 · 用户明确核对背面候选\nRESULT 本机合成完成 · 无新 GPU 生成\n")
            sheet.layout_metadata(stage,tuple(data["requested"]),actual,frames)
            require(not dest.exists(),"本机成品编号冲突")
            stage.rename(dest)
            return dict(ok=True,image=dest.name+".png",manual_reviewed=True)


def manual_profile(job,name,confirmed):
    """Fork an approved prefix without replacing the original recovery or submitting a render."""
    import character_sheet as sheet
    import time,uuid
    require(confirmed is True and isinstance(job,str) and JOB.fullmatch(job),"请先人工核对左侧全身图")
    parent=g.HISTORY/job
    with work_hold.hold(parent,exclusive=True):
        folder,data=read(job)
        require(len(data["accepted"])==2,"需要已通过的特写和正面图")
        match=next((r for r in data["candidates"] if r["raw"]["file"]==name and r["index"]==2),None)
        require(match and match["reason"] in sheet.MANUAL_REAR_REASONS,"只可核对关键点不确定的左侧候选")
        raw=safe_file(folder,match["raw"])
        size=tuple(match["raw"]["size"])
        layout=tuple(data["actual"])
        target=(sheet.SIZES[layout],layout[1])
        geometry=sheet.inspect(raw)
        reason=sheet.manual_profile_problem(geometry,size)
        require(not reason,"左侧候选不可采用 · "+reason)
        problem,rect=sheet.whole_frame_rect(geometry,size,target)
        require(not problem,"左侧候选无法完整放入分栏 · "+problem)
        meta=parent/"job.json"
        require(not meta.is_symlink() and meta.is_file() and meta.stat().st_size<=1<<20,"原任务参数不可用")
        settings=json.loads(meta.read_text())
        require(settings.get("mode")=="image" and settings.get("character_sheet") is True and
                [settings.get("width"),settings.get("height")]==data["requested"],"原任务参数与设定图不符")
        with tempfile.TemporaryDirectory(prefix=".profile-",dir=g.HISTORY) as scratch:
            root=Path(scratch)
            panel=root/"profile.png"
            padded=sheet.fit_frame(raw,panel,target,rect)
            require(png_size(panel)==target,"侧面分栏尺寸无效")
            reason=sheet.manual_profile_problem(sheet.inspect(panel),target)
            require(not reason,"排版后侧面不可采用 · "+reason)
            next_id=time.strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:8]
            stage=root/"accepted"
            stage.mkdir(mode=0o700)
            copy=private(stage/FOLDER,True)
            for entry in data["accepted"]:
                for key in ("raw","panel"):
                    source=safe_file(folder,entry[key])
                    shutil.copyfile(source,copy/source.name)
                    safe_file(copy,entry[key])
            data["accepted"].append(dict(index=2,raw=copy_png(copy,"raw",2,raw),
                panel=copy_png(copy,"panel",2,panel),method="fit",padded=padded))
            data.update(candidates=[],profile_reviewed=True)
            (copy/"checkpoint.json").write_text(json.dumps(data,ensure_ascii=False))
            (copy/"checkpoint.json").chmod(0o600)
            settings.pop("sheet_resume",None)
            settings.update(sheet_profile_source=job,sheet_profile_seed=match["seed"])
            (stage/"job.json").write_text(json.dumps(settings,ensure_ascii=False))
            (stage/"render.log").write_text("STAGE 已人工确认左侧全身，待续生成背面\n")
            stage.rename(g.HISTORY/next_id)
    return dict(ok=True,checkpoint=public(next_id))
