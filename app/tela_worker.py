"""Pinned native tela runner. Shared argv builder, no shell or user-supplied CLI."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
import tarfile
import time
import tempfile
import urllib.parse
import urllib.request
import zipfile

VERSION="0.6.3"
RELEASES={
    "cu128":(639766208,"d96497dcbb8c9d11392de5737e4914a652366796f8f5e2db6816a799f9eef363"),
    "cu134":(505277567,"a649931eaaf68bf9c1e70bc02c8d792a72a076d38955d011eb9cdcb58247ca76")}
PIKA="1,0.972973,0.923077,0.8,0.571429,0.333333,0"
REMAKE="1,0.990476,0.965243,0.923077,0.8,0.631579,0"


def stage(label):
    print("SG_STAGE "+label,flush=True)


def runtime(cap,driver,sm80=False,sm90=False):
    if sm90:
        if sm80 or cap!="9.0" or driver<570:raise ValueError("H100/H200 SM90 and driver 570+ required")
        return "sm90"
    if sm80:
        if cap!="8.0" or driver<570:raise ValueError("A100 SM80 and driver 570+ required")
        return "sm80"
    if cap not in ("8.6","8.9","12.0") or driver<570:
        raise ValueError("Unsupported GPU or driver")
    return "cu134" if driver>=580 else "cu128"


def valid(path,row):
    if not path.is_file() or path.stat().st_size!=row["size"]:return False
    if "sha256" in row:
        digest=hashlib.sha256()
        expected=row["sha256"]
    else:
        digest=hashlib.sha1(("blob %d\0"%row["size"]).encode())
        expected=row["blob"]
    with path.open("rb") as src:
        for block in iter(lambda:src.read(8<<20),b""):digest.update(block)
    return digest.hexdigest()==expected


def obtain(path,row,url):
    if valid(path,row):return path
    if row.get("gated"):raise ValueError("Missing licensed weights")
    path.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(path.parent).free < row["size"]+(1<<30):raise OSError("Not enough disk")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as dst:
        tmp=Path(dst.name)
    try:
        with urllib.request.urlopen(url,timeout=120) as src,tmp.open("wb") as out:
            if not src.geturl().startswith("https://"):raise ValueError("HTTPS required")
            for block in iter(lambda:src.read(4<<20),b""):
                if out.tell()+len(block)>row["size"]:raise ValueError("Download too large")
                out.write(block)
        if not valid(tmp,row):raise ValueError("Invalid download")
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)
    return path


def binary(cache,variant):
    size,sha=RELEASES[variant]
    name=f"tela-linux-x86_64-{variant}.tar.gz"
    url=f"https://github.com/sfumato-ai/tela/releases/download/v{VERSION}/"+name
    archive=obtain(cache/VERSION/name,dict(size=size,sha256=sha),url)
    # Unpack the freshly verified release under this job, never reuse mutable executables.
    root=Path("release").resolve()
    root.mkdir(mode=0o700)
    with tarfile.open(archive,"r:gz") as tar:
        if hasattr(tarfile,"data_filter"):tar.extractall(root,filter="data")
        else:
            for item in tar:
                if not (item.isdir() or item.isfile()) or item.name.startswith("/") or ".." in Path(item.name).parts:
                    raise RuntimeError("Python tar safety filter required")
                tar.extract(item,root)
    exe=next(p for p in root.rglob("tela") if p.is_file() and os.access(p,os.X_OK))
    libs=[str(p) for p in root.rglob("lib") if p.is_dir()]
    os.environ["LD_LIBRARY_PATH"]=":".join(libs+[os.environ.get("LD_LIBRARY_PATH","")]).strip(":")
    os.environ["PATH"]=str(exe.parent)+":"+os.environ.get("PATH","")
    return str(exe)


def weight(cache,item):
    revision=item["revision"]
    path=Path(item["file"])
    if not re.fullmatch("[a-f0-9]{40}",revision) or path.is_absolute() or ".." in path.parts:
        raise ValueError("Invalid release path")
    url="https://huggingface.co/"+item["repo"]+"/resolve/"+revision+"/"+urllib.parse.quote(str(path))
    shared=cache.parent/revision/path
    if not item.get("gated") and not shared.is_symlink() and valid(shared,item):
        return str(shared)
    return str(obtain(cache/revision/path,item,url))


def command(part,t,files,index,out,previous=None):
    mode=part["mode"]
    a=["render","--offline","--metadata","none","-o",str(out)]
    if mode in ("metal_scale","viggle_2x"):
        return a+["-i",part["source"],"--upscaler",files["base"]+":x2:vae="+files["video"]]
    image=mode=="image"
    ideo=image and t["image"]=="ideogram"
    remake=mode=="viggle"
    a+=["--checkpoint",files["base"],"--text-encoder",files["clip"],
        "--prompt",f"@prompt{index}.txt","--seed",str(part["seed"]),
        "--size",f'{part["width"]}x{part["height"]}',"--frames",str(part["frames"]),
        "--sampler",part["sampler"],"--cfg",str(part.get("cfg",1)),
        "--quant","dit="+t["quant"]]
    if t.get("sm80")=="build":a+=["--quant","attn=int8"]
    if t["text"]=="int4" and not ideo:a+=["--quant","text=w4a8"]
    if "key" in files:a+=["--plato-key",files["key"]]
    if part.get("negative_prompt"):a+=["--prompt-neg",f"@negative{index}.txt"]
    knots=part.get("sigmas") or (REMAKE if remake else PIKA if part.get("pika") else None)
    a+=["--knots",knots] if knots else ["--steps",str(part["steps"])]
    a+=["--lora","none"]
    if "adapter" in files:
        mount="branch" if t["quant"] in ("w4a8","nvfp4") else "fold"
        a+=["--lora",f'{files["adapter"]}:{part.get("strength",1)}:{mount}']
    for i,strength in enumerate(part.get("extras",[])):
        a+=["--lora",f'{files["extra"+str(i)]}:{strength}:branch']
    if not ideo:
        a+=["--spark",t["spark"],"--spark-topk",t["topk"],"--step-cache",t["steps"],
            "--ref-cache",t["refs"],"--ref-tokens",t["tokens"],"--spectral",t["spectral"]]
        if t["residency"]!="auto":a+=["--residency",t["residency"]]
    if image:
        a+=["--vae" if ideo else "--image-vae",files["video"]]
        if ideo:a+=["--snapback",t["snapback"]]
    else:
        a+=["--video-vae",files["video"],"--video-vae-decode",files["video"],
            "--quant","vae-video-enc=fp16","--quant","vae-video-dec=fp16",
            "--audio-vae",files["audio"],"--audio",part.get("forced") or ("none" if remake else "generate")]
        if part.get("audio_shift"):a+=["--shift","12/"+str(part["audio_shift"])]
        if remake:a+=["--remake","on","--ref",part["source"]]
        if t.get("window"):
            a+=["--window-frames",str(t["window"]),"--window-overlap",str(t["overlap"]),
                "--window-blend",t["blend"],"--window-rope",t["rope"]]
        anchor=part.get("tail") or (previous if part.get("overlap") else None)
        if anchor:a+=["--extend",f'{anchor}:{part["overlap"]}:tail']
        for k in ("first","last"):
            if part.get(k):a+=["--"+k+"-frame",part[k]]
        if part.get("refine"):
            r=part["refine"]
            a+=["--latent-upscaler",files["refine"]+f':denoise={r["strength"]}:size={r["width"]}x{r["height"]}']
        if part.get("control"):
            c=part["control"]
            if "mask" in c:a+=["--canvas",c["source"],"--mask",c["mask"]]
            if "hint" in c:
                a+=["--controlnet",files["control"]+f':{c["strength"]}:{c["start"]}:{c["end"]}',"--control",c["hint"]]
    if not ideo and ("--mask" in a or part.get("mask")):
        a+=["--facefix",t["facefix"],"--diff-diffusion",t["diffusion"]]
    pins=[]
    for i,item in enumerate(part.get("images",[]),1):
        if i==1 and (part.get("mask") or part.get("image_strength") is not None):
            a+=["--canvas",item,"--denoise",str(part.get("image_strength") or 1)]
            if part.get("mask"):a+=["--mask",part["mask"]]
            continue
        suffix=":max" if part.get("full_ref") else ""
        if i in part.get("prompt_only_images",[]):suffix+=":prompt"
        a+=["--ref",item+suffix]
        pins.append("none")
    for frame,path in part.get("guides",[]):
        a+=["--ref",path]
        pins.append(str(frame))
    if part.get("pins"):a+=["--pins",part["pins"]]
    elif part.get("guides"):a+=["--pins",",".join(pins)]
    for j,ref in enumerate(part.get("refmods",[])):
        a+=["--refmod",f'./member{index}-{j}.safetensors:{ref["strength"]}']
    for i,(path,audio) in enumerate(part.get("videos",[])):
        a+=["--ref",f"bound{index}-{i}.mp4" if audio else path]
    for sound in part.get("sounds",[]):a+=["--ref",sound]
    return a


def execute(exe,argv):
    # Never pass through model logs, prompts, paths or ANSI control sequences.
    with sp.Popen([exe,*argv],stdout=sp.PIPE,stderr=sp.STDOUT,stdin=sp.DEVNULL) as proc:
        last=None
        reason="render"
        for line in proc.stdout:
            # Only send fixed, non-sensitive diagnoses through the notebook.
            if reason=="render":
                lower=line.lower()
                for needle,label in ((b"out of memory","GPU memory"),(b"no space left","disk space"),
                                     (b"unknown option","option"),(b"invalid argument","argument"),
                                     (b"no such file","missing file"),(b"driver version","driver")):
                    if needle in lower:
                        reason=label
                        break
            for match in re.finditer(rb"(?i)\b(?:step|denoise|sampling)\s*[:= ]*\s*(\d{1,4})\s*/\s*(\d{1,4})\b",line):
                label="step %d/%d"%(int(match[1]),int(match[2]))
                if label!=last:stage(label)
                last=label
        if proc.wait():
            stage(f"tela failed {reason} exit {proc.returncode}")
            raise RuntimeError("tela render failed")


def render(job,exe,files):
    t=job["tela"]
    previous=None
    with zipfile.ZipFile("result.zip","x",allowZip64=True) as z:
        for i,p in enumerate(job["parts"]):
            started=time.monotonic()
            stage(f"tela window {i+1}/{len(job['parts'])}")
            Path(f"prompt{i}.txt").write_text(p.get("prompt",""),encoding="utf-8")
            if p.get("negative_prompt"):Path(f"negative{i}.txt").write_text(p["negative_prompt"],encoding="utf-8")
            for j,ref in enumerate(p.get("refmods",[])):
                latent=Path(ref["file"])
                shape=ref["shape"]
                audio=ref["kind"]=="audio"
                meta=dict(name="reference",source=ref["kind"],kind=ref["kind"],mode="encode",
                          latent_t=shape[-1] if audio else shape[2],latent_h=0 if audio else shape[-2],
                          latent_w=0 if audio else shape[-1])
                info=dict(__metadata__=dict(refmod_meta=json.dumps(meta)),
                          latent=dict(shape=shape,dtype=ref["dtype"],data_offsets=[0,latent.stat().st_size]))
                hdr=json.dumps(info).encode()
                hdr+=b" "*(-len(hdr)%8)
                with Path(f"member{i}-{j}.safetensors").open("xb") as dst,latent.open("rb") as src:
                    dst.write(len(hdr).to_bytes(8,"little")+hdr)
                    shutil.copyfileobj(src,dst)
            for j,(video,wav) in enumerate(p.get("videos",[])):
                if wav:
                    sp.run(["ffmpeg","-nostdin","-v","error","-i",video,"-i",wav,"-map","0:v","-map","1:a",
                            "-c:v","copy","-c:a","aac","-shortest",f"bound{i}-{j}.mp4"],check=True)
            out=f"result{i}"+(".png" if p["mode"]=="image" else ".mp4")
            argv=command(p,t,files,i,out,previous)
            if t.get("checkpoint"):
                k=str(t["checkpoint"])
                if not job.get("resume"):
                    stage("tela save step "+k)
                    execute(exe,command(p,t,files,i,"state.safetensors")+["--stop-after-step",k,"--stop-preview",out])
                    z.write(out)
                    z.write("state.safetensors")
                    continue
                stage("tela resume step "+k)
                argv+=["--canvas","state.safetensors","--resume-step",k]
            if t.get("warm")=="90":
                import tela_session
                tela_session.run(exe,argv,stage)
            else:execute(exe,argv)
            stage(f"tela window {i+1} {time.monotonic()-started:.2f}s")
            if not Path(out).is_file() or not Path(out).stat().st_size:raise ValueError("No result")
            z.write(out)
            previous=out


def ensure_ffmpeg(cache):
    if all(shutil.which(tool) for tool in ("ffmpeg","ffprobe")):return
    stage("tela media tools")
    name="ffmpeg_binaries-1.1.0-py3-none-manylinux1_x86_64.whl"
    url="https://files.pythonhosted.org/packages/59/e0/bc323ac2de7630f6d5dd5f0a2e737fd267a6b02eb904faddc9003b9bb3a7/"+name
    row=dict(size=60253578,sha256="b8a6d67f5895a8a105e25746db3bb3a4d6b76629cde22814f9866fd9af76a399")
    tools=Path("media-tools").resolve()
    tools.mkdir(mode=0o700)
    with zipfile.ZipFile(obtain(cache/name,row,url)) as package:
        for tool in ("ffmpeg","ffprobe"):
            with package.open("ffmpeg/binaries/"+tool) as src,(tools/tool).open("xb") as dst:
                shutil.copyfileobj(src,dst)
            (tools/tool).chmod(0o700)
    os.environ["PATH"]=str(tools)+":"+os.environ.get("PATH","")


def run(job):
    stage("tela driver")
    if platform.machine()!="x86_64" or platform.system()!="Linux":raise ValueError("Linux x86_64 required")
    line=sp.check_output(["nvidia-smi","--query-gpu=compute_cap,driver_version","--format=csv,noheader",
                          "-i",os.environ.get("SG_GPU_UUID","0")],text=True)
    cap,driver=map(str.strip,line.strip().split(","))
    sm80=job["tela"].get("sm80")=="build"
    if sm80!=(job.get("gpu")=="A100"):raise ValueError("A100 requires explicit source build")
    sm90=job["tela"].get("sm90")=="build"
    if sm90!=(job.get("gpu") in ("H100","H200")):raise ValueError("Hopper requires explicit source build")
    variant=runtime(cap,int(driver.split(".")[0]),sm80,sm90)
    if job["tela"]["quant"]=="nvfp4" and cap!="12.0":raise ValueError("Blackwell required")
    cache=Path(os.environ["SG_MODEL_DIR"]).resolve()/"tela"
    cache.mkdir(mode=0o700,parents=True,exist_ok=True)
    os.environ.update(TELA_CACHE=str(Path("runtime-cache").resolve()),TELA_MODELS=str(cache),
                      XDG_CACHE_HOME=str(Path("runtime-cache").resolve()))
    rows=job["weights"]
    for row in rows.values():
        if row.get("gated") and not valid(cache/row["revision"]/row["file"],row):
            stage("tela missing licensed model")
            raise ValueError("Missing licensed weights")
    stage("tela "+VERSION+" "+variant)
    ensure_ffmpeg(cache)
    if job["tela"].get("warm")=="90" and not (sm90 and os.environ.get("SG_TELA_BUILD_ROOT")
                                          and not job["tela"].get("checkpoint")):
        raise ValueError("Warm engine requires cached SM90 SSH video")
    if variant in ("sm80","sm90"):
        import tela_sm80
        exe=tela_sm80.build(cache,obtain,stage,job["gpu"],driver)
    else:exe=binary(cache,variant)
    files={}
    for key,row in rows.items():
        stage("tela verify "+key)
        path=weight(cache,row)
        if key.startswith("q") and "_" in key:files["clip"]=str(Path(path).parent)
        else:files[key]=path
    render(job,exe,files)
