"""Local Ref2VA reference latents. Catalog IDs never accept absolute paths."""
from functools import lru_cache
from pathlib import Path
import math
import json
import os
import subprocess
import tempfile
import threading
import uuid

import materials
import model_paths as mp
import pipeline as g
from pipeline import require

FOLDER = g.RUNTIME / "refmods"
KINDS = ("image", "video", "audio")
_LOCK = threading.RLock()
_state = dict(running=False, message="", error="", saved="")
_child = None
_cancel = threading.Event()


def _folder():
    require(not FOLDER.is_symlink(), "RefMod 目录不能为符号链接")
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    return FOLDER


def _path(name):
    require(isinstance(name, str) and Path(name).name == name and
            name.endswith(".safetensors") and not name.startswith("."), "无效 RefMod 文件名")
    path = _folder()/name
    require(not path.is_symlink() and path.is_file(), "找不到 RefMod，请重新选择")
    return path


@lru_cache(maxsize=256)
def _inspect(path, stamp):
    result = subprocess.run([g.BIN, "refmod-info", path], env=g.CLEAN, timeout=15,
                            capture_output=True, encoding="utf-8", errors="replace")
    require(result.returncode == 0, "无法读取 RefMod · " + path.name)
    items = {}
    for line in result.stdout.splitlines():
        member, kind, compressed, tokens, title = line.split(" ", 4)
        name = bytes.fromhex(title).decode("utf-8", "replace") or path.stem
        index = int(member)
        items[index] = dict(file=path.name, member=index, name=name, kind=KINDS[int(kind)-1],
                            compressed=bool(int(compressed)), tokens=int(tokens))
    require(items, "未找到支持的 RefMod")
    return items


def inspect(path):
    st=path.stat()
    return _inspect(path,(st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size))


def catalog():
    items,skipped=[],[]
    for path in sorted(_folder().glob("*.safetensors")):
        try:
            items.extend(inspect(_path(path.name)).values())
        except (ValueError, OSError, subprocess.SubprocessError):
            skipped.append(path.name)
    return dict(items=items, skipped=skipped, folder=str(FOLDER))


def configure(p,spec):
    selected=p.get("refmods",[])
    require(isinstance(selected,list) and len(selected)<=12,"最多 12 个 RefMod")
    if not selected:return
    require(spec["mode"]=="ref2v" and spec["backend"]=="metal","RefMod 需要 Metal 参考生成或人物替换")
    counts=dict(image=len(spec["images"]),video=len(spec["videos"]),
                audio=len(spec["sounds"])+sum(bool(a) for _,a in spec["videos"]))
    available=12-sum(counts.values())
    resolved=[]
    used=set()
    for row in selected:
        require(isinstance(row,dict) and type(row.get("member")) is int, "请重新选择 RefMod")
        path,member=_path(row.get("file")),row["member"]
        info=inspect(path).get(member)
        require(info and (path,member) not in used,"RefMod 成员无效或重复")
        strength=float(row.get("strength",1))
        require(math.isfinite(strength) and .01<=strength<=1, "RefMod 强度范围为 0.01–1")
        used.add((path,member))
        copies=row.get("copies",1)
        require(type(copies) is int and 1<=copies<=4,"RefMod 份数范围为 1–4")
        if info["kind"]=="audio":
            # The audio latent has two tokens per time step and a hop of 800.
            spec["refmod_audio_samples"]=spec.get("refmod_audio_samples",0)+int(info["tokens"])*400*copies
            require(spec["refmod_audio_samples"]<=480000, "RefMod 音频合计不能超过 15 秒，请降低份数")
        counts[info["kind"]]+=copies
        resolved.extend([(str(path),member,strength)]*copies)
    require(len(resolved)<=available,"最多使用 12 份参考素材（含 RefMod）")
    require(counts["image"]<=9 and counts["video"]<=4 and counts["audio"]<=3,
            "含 RefMod 在内，最多 9 张图、4 条视频和 3 条音频")
    spec["refmods"]=resolved


def environment(spec,env):
    for i,(path,member,strength) in enumerate(spec.get("refmods",[])):
        env[f"STARGATE_RENDER_REFMOD{i}"]=path
        env[f"STARGATE_RENDER_REFMOD_MEMBER{i}"]=str(member)
        env[f"STARGATE_RENDER_REFMOD_STRENGTH{i}"]=str(strength)
        g.say(f"STAGE RefMod · {Path(path).name} · {member+1 or 1} · {strength:.2f}")


def audio_samples(source):
    """Use the audio stream length (container/video length may differ)."""
    result=subprocess.run(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
                           "stream=duration:format=duration","-of","json",source],
                          env=g.CLEAN,timeout=15,capture_output=True)
    require(result.returncode==0,"无法读取参考音频")
    data=json.loads(result.stdout)
    require(data.get("streams"),"参考素材没有音轨")
    seconds=float(data["streams"][0].get("duration",data.get("format",{}).get("duration",0)))
    require(math.isfinite(seconds) and seconds>=2,"参考音频至少需要 2 秒")
    return round(seconds*32000)


def _plan(body,media):
    name=materials.label(body.get("name"),36)
    inputs=body.get("inputs")
    require(isinstance(inputs,list) and 1<=len(inputs)<=32,"请提供图片、视频或音频")
    kinds={materials.content_type(v).split("/")[0] for v in inputs}
    require(len(kinds)==1 and (len(inputs)==1 or kinds=={"image"}),"只有图片可堆叠，最多 32 张")
    kind=next(iter(kinds))
    sources=[media(v) for v in inputs]
    cap=int(body.get("cap",576))
    frames=int(body.get("frames",22))
    pool=int(body.get("pool",16))
    steps=int(body.get("steps",20))
    seconds=int(body.get("seconds",15))
    compressed=bool(body.get("compressed")) and kind!="audio"
    require(cap in (384,576,768,1024) and frames in (5,22,39,56) and pool in (8,16,24,32)
            and 0<=steps<=200 and 2<=seconds<=15, "请检查 RefMod 提取参数，音频时长为 2–15 秒")
    if kind=="audio":audio_samples(sources[0])
    return [name,str(1+KINDS.index(kind)),str(int(compressed)),str(cap),str(frames),
            str(pool),str(steps if compressed else 0),str(seconds),*sources]


def _run(cmd,work):
    global _child
    with _LOCK:
        require(not _cancel.is_set(),"已停止")
        _child=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,cwd=work,env=g.CLEAN,
                                encoding="utf-8",errors="replace")
        proc=_child
    line=""
    try:
        with proc:
            for raw in proc.stdout:
                if raw.strip():
                    line=raw.strip()[-360:]
                    if line.startswith("PROGRESS "):
                        with _LOCK:_state.update(message=line[9:])
        require(not _cancel.is_set(),"已停止")
        require(proc.returncode==0,line or "提取失败")
    finally:
        with _LOCK:_child=None


def _extract(args):
    result={}
    try:
        with g.model_lock(),tempfile.TemporaryDirectory(dir=_folder(),prefix=".extract-") as scratch:
            work=Path(scratch)
            g.room(work,3*g.GIB)
            audio=args[1]=="3"
            slot="audio" if audio else "video"
            weight=mp.path(mp.read(),slot)
            mp.inspect(slot,weight)
            relative="audio_vae" if audio else "video_vae/source"
            dest=work/"Ref2VA"/relative
            dest.mkdir(parents=True)
            (dest/"model.safetensors").symlink_to(weight.resolve(strict=True))
            config=mp.FL_BASE/relative/"config.json"
            if config.is_file():(dest/"config.json").symlink_to(config)
            (work/"h3_shaders.metal").symlink_to(g.BIN.parent.parent/"Resources/h3_shaders.metal")
            out=work/"latent.safetensors"
            for i,source in enumerate(args[8:],8):
                require(not _cancel.is_set(),"已停止")
                if audio:
                    wav=work/"audio.wav"
                    _run(["ffmpeg","-v","error","-nostdin","-n","-i",source,"-vn","-t",args[7],
                          "-ar","32000","-ac","2",wav],work)
                    args[i]=str(wav)
                else:
                    info,_,_=g.probe(source)
                    require(info and max(info["width"],info["height"])<=4*min(info["width"],info["height"]),
                            "请先裁剪过宽或过高的素材")
                    if args[1]=="2" and Path(source).suffix.lower() not in (".mov",".mp4",".m4v"):
                        mov=work/"source.mp4"
                        _run(["ffmpeg","-v","error","-nostdin","-n","-i",source,"-an","-vf","fps=24",
                              "-c:v","libx264","-pix_fmt","yuv420p","-crf","14",mov],work)
                        args[i]=str(mov)
            _run([g.BIN,"extract-refmod",work,out,*args],work)
            inspect(out)
            target=FOLDER/(args[0]+"-"+uuid.uuid4().hex[:10]+".safetensors")
            with _LOCK:
                require(not _cancel.is_set(),"已停止")
                os.link(out,target)
            result=dict(message="已保存",saved=target.name)
    except Exception as exc:
        result=dict(message="已停止" if _cancel.is_set() else "",error="" if _cancel.is_set() else str(exc)[:400])
    finally:
        with _LOCK:_state.update(running=False,**result)


def busy():
    with _LOCK:return _state["running"]


def stop():
    with _LOCK:
        _cancel.set()
        if _child and _child.poll() is None:
            _child.terminate()
            def force(proc):
                if proc.poll() is None:proc.kill()
            timer=threading.Timer(4,force,(_child,))
            timer.daemon=True
            timer.start()


def handle(body,media,active):
    action=body.get("action")
    if action=="list":return catalog()
    if action=="stop":
        if busy():stop()
    elif action=="extract":
        require(not active(),"有任务运行或排队，请稍后再提取 RefMod")
        args=_plan(body,media)
        with _LOCK:
            require(not busy(),"正在提取 RefMod")
            _cancel.clear()
            _state.update(running=True,message="正在提取",error="",saved="")
            threading.Thread(target=_extract,args=(args,),daemon=True).start()
    else:require(action=="status","无效 RefMod 操作")
    with _LOCK:return dict(_state)
