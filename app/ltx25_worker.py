"""LTX-2.5 official native DistilledPipeline for local and reviewed cloud jobs.

Weights are gated. Never call a model download API, pass credentials, or
substitute a checkpoint. Run the public inference code pinned to v1.6.3 in
its own device environment. No generated audio is returned.
"""
import hashlib
import contextlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import subprocess
import struct
import sys
import tarfile
import urllib.request

MODEL = "ltx25_distilled_22b"
REPO = "Lightricks/LTX-2.5"
REVISION = "69ecadd4932572caf956135d41cbcdbd697aa442"
SOURCE = "c3a7efb18256cba2d76cc32f5b47811d7c9ad642"
SOURCE_SHA = "bd99c12eaf47bd6e70dc7911016d4dd242ad5a8c05069989b869fcc0ed920b06"
MANIFEST_SHA = "e12c4821d186b4c118567038d15db38f0e41ffe3102c9102c033ce9a00e1c2f6"
BYTES = 71114917404
LICENSE = "ltx-2-x-community-permitted-use"
COMPONENTS = {
    "transformer_path":"diffusion_models/ltx-2.5-22b-distilled-transformer-bf16.safetensors",
    "text_encoder_path":"text_encoders/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors",
    "video_vae_path":"vae/ltx-2.5-video-vae-bf16.safetensors",
    "audio_vae_path":"vae/ltx-2.5-audio-vae-bf16.safetensors",
    "spatial_upsampler_path":"latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
}
SIZES = ((320,192),(832,512),(1280,768),(1920,1088))
SG1 = (1.,.99375,.9875,.98125,.975,.909375,.725,.421875,0.)
SG2 = (.909375,.725,.421875,0.)
PINNED = {"transformers":"5.14.1","accelerate":"1.12.0","safetensors":"0.7.0",
          "av":"16.0.1","openimageio":"3.1.9.0","colour-science":"0.4.7","numpy":"2.3.5",
          "scipy":"1.16.3","pillow":"12.0.0","einops":"0.8.1","cloudpickle":"3.1.2","tqdm":"4.67.1"}

def stage(name):
    print("SG_STAGE "+name,flush=True)

def verify_manifest(job):
    row=job["weights"]["video_diffusers"]
    if (job.get("model_license")!=LICENSE or row.get("repo")!=REPO or row.get("revision")!=REVISION
            or row.get("size")!=BYTES or row.get("gated") is not True or row.get("exact_files") is not True
            or set(row.get("files",{}))!=set(COMPONENTS.values()) or set(row.get("file_sizes",{}))!=set(COMPONENTS.values())):
        raise ValueError("Wrong licensed LTX snapshot")
    rows={name:[row["file_sizes"][name],digest] for name,digest in row["files"].items()}
    if hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()!=MANIFEST_SHA:
        raise ValueError("Wrong licensed LTX manifest")
    return rows

def validate(part):
    fields={"mode","family","width","height","seconds","fps","frames","prompt","steps","seed","ltx25_offload","ltx25_mode","keyframes"}
    explicit="keyframe_timeline" in part
    if explicit:fields.add("keyframe_timeline")
    if set(part)!=fields or part["family"]!=MODEL or part["mode"]!="diffusers_video":
        raise ValueError("Invalid LTX packet")
    w,h=part["width"],part["height"]; seconds=part["seconds"]; frames=part["frames"]
    if (type(w) is not int or type(h) is not int or (max(w,h),min(w,h)) not in SIZES
        or w%64 or h%64 or type(seconds) not in (float,int) or not 0<seconds<=(3 if max(w,h)==1920 else 5)
        or part["fps"]!=24 or not math.isclose(seconds*24,round(seconds*24)) or
        frames!=1+math.ceil(max(24,round(seconds*24))/8)*8
        or type(part["steps"]) is not int or part["steps"]!=11
        or type(part["seed"]) is not int or not 0<=part["seed"]<2**31
        or not isinstance(part["prompt"],str) or not 0<len(part["prompt"])<=4000 or "\0" in part["prompt"]
        or part["ltx25_offload"] not in ("cpu","disk")):
        raise ValueError("Invalid LTX resolution or sampling")
    mode=part["ltx25_mode"]; keys=part["keyframes"]
    if mode not in ("t2v","i2v","flf2v","ref2v") or type(keys) is not list:
        raise ValueError("Invalid LTX keyframes")
    n=len(keys)
    if (mode=="ref2v" and not 2<=n<=5) or (mode!="ref2v" and n!={"t2v":0,"i2v":1,"flf2v":2}[mode]):
        raise ValueError("Invalid LTX keyframe count")
    indices=[0] if n==1 else [round(i*(frames-1)/(n-1)) for i in range(n)] if n else []
    if explicit:
        if part["keyframe_timeline"] is not True or mode!="ref2v" or any(type(k) is not dict or type(k.get("index")) is not int for k in keys):
            raise ValueError("Invalid explicit LTX timeline")
        indices=[k["index"] for k in keys]
        if indices!=sorted(set(indices)) or indices[0]!=0 or indices[-1]!=frames-1 or any(i>=round(seconds*24)-1 for i in indices[:-1]):
            raise ValueError("Invalid explicit LTX frame indices")
    names=set()
    for key,idx in zip(keys,indices):
        if (type(key) is not dict or set(key)!={"image","index","strength"} or key["index"]!=idx
            or type(key["index"]) is not int or type(key["image"]) is not str
            or not re.fullmatch(r"input[0-4]\.png",key["image"]) or key["image"] in names
            or type(key["strength"]) not in (int,float) or not .1<=key["strength"]<=1):
            raise ValueError("Invalid LTX keyframe")
        names.add(key["image"])
    return MODEL

def verified_files(job,cache):
    from cuda_weights import relative_cache, match, WeightAccessError, WeightVerificationError
    rows=verify_manifest(job)
    paths={}
    stage("LTX 2.5 licensed SHA256")
    for name,(size,digest) in rows.items():
        path=relative_cache(cache,REVISION+"/"+name)
        if path is None or not path.is_file() or path.stat().st_size!=size:
            raise WeightAccessError("licensed model must be preloaded")
        if not match(path,digest):raise WeightVerificationError("licensed weight checksum mismatch")
        paths[name]=str(path)
    return {k:paths[v] for k,v in COMPONENTS.items()}

def ready():
    try:
        return (all(importlib.metadata.version(k)==v for k,v in PINNED.items())
                and importlib.metadata.version("ltx-core")==importlib.metadata.version("ltx-pipelines")=="1.6.3"
                and importlib.metadata.version("torch").split("+")[0]==importlib.metadata.version("torchaudio").split("+")[0]=="2.9.1"
                and Path(sys.prefix,".stargate-ltx25-"+SOURCE).is_file())
    except importlib.metadata.PackageNotFoundError:return False

def setup(root):
    if ready():return
    # Same CUDA 12.8/13.0 torch already selected by the verified node runner.
    import torch
    if torch.__version__.split("+")[0]!="2.9.1" or torch.version.cuda not in ("12.8","13.0"):
        raise RuntimeError("Unsupported isolated LTX torch")
    pip=[sys.executable,"-Im","pip","install","--no-input","--disable-pip-version-check","--no-cache-dir","--quiet"]
    stage("LTX 2.5 runtime dependencies")
    cu=torch.version.cuda.replace(".","")
    subprocess.run([*pip,"--index-url","https://download.pytorch.org/whl/cu"+cu,"torchaudio==2.9.1"],check=True)
    # Locked direct requirements; use the source's supported Transformers interval.
    constraints=root/"ltx-constraints.txt"
    constraints.write_text("torch==2.9.1\ntorchvision==0.24.1\ntorchaudio==2.9.1\n"+"\n".join(f"{k}=={v}" for k,v in PINNED.items())+"\n")
    subprocess.run([*pip,"--index-url","https://pypi.org/simple","-c",str(constraints),
                    "uv-build==0.9.30",*[f"{k}=={v}" for k,v in PINNED.items()]],check=True)
    # Source code only. The tarball is a pinned official release with an
    # independently recorded SHA256; never fetch weights in this workflow.
    archive=root/"ltx-source.tar.gz"
    with urllib.request.urlopen("https://codeload.github.com/Lightricks/LTX-2/tar.gz/"+SOURCE,timeout=90) as src:
        data=src.read(8<<20)
    if hashlib.sha256(data).hexdigest()!=SOURCE_SHA:raise RuntimeError("LTX source verification failed")
    archive.write_bytes(data)
    with tarfile.open(archive) as tar:tar.extractall(path=root,filter="data")
    source=root/("LTX-2-"+SOURCE)/"packages"
    subprocess.run([*pip,"--no-build-isolation","--no-deps",str(source/"ltx-core"),str(source/"ltx-pipelines")],check=True)
    subprocess.run([sys.executable,"-Im","pip","check"],check=True)
    Path(sys.prefix,".stargate-ltx25-"+SOURCE).touch()
    if not ready():raise RuntimeError("LTX runtime verification failed")

def ram_available():
    with open("/proc/meminfo","r") as stream:
        for line in stream:
            if line.startswith("MemAvailable:"):return int(line.split()[1])<<10
    return 0

def run(job,root):
    part=job["parts"][0]
    validate(part)
    import torch
    if (not torch.cuda.is_available() or not torch.cuda.is_bf16_supported()
            or torch.cuda.get_device_properties(0).total_memory < 44*(1<<30) or torch.cuda.mem_get_info()[0]<40*(1<<30)):
        raise RuntimeError("LTX 2.5 requires 48GB class CUDA BF16")
    if ram_available()<(64 if part["ltx25_offload"]=="cpu" else 24)*(1<<30):
        raise RuntimeError("Insufficient RAM for requested LTX offload")
    if os.environ.get("SG_WORKSPACE_CACHE")!="1" or not os.environ.get("SG_MODEL_DIR"):
        raise RuntimeError("LTX requires verified independent storage")
    paths=verified_files(job,Path(os.environ["SG_MODEL_DIR"]))
    setup(root)
    # No more upstream network or token access after the isolated source install.
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    render(part,paths,root)

@contextlib.contextmanager
def sampler_progress(samplers):
    """Report actual completed native denoise steps, not invented percentages."""
    original=samplers.tqdm
    completed=0
    def report(iterable,*args,**kwargs):
        nonlocal completed
        if not isinstance(iterable,range) or len(iterable) not in (8,3):
            yield from original(iterable,*args,**kwargs)
            return
        for step in iterable:
            yield step
            completed+=1
            if completed<=11:stage(f"step {completed}/11")
    samplers.tqdm=report
    try:yield
    finally:samplers.tqdm=original

def run_local(job,root,folder):
    # Local installations are offline. Both the exact gated manifest and
    # the local verification stamp must still match at worker launch.
    import torch
    import video_models as vm
    if not torch.backends.mps.is_available():raise RuntimeError("MPS unavailable")
    verify_manifest(job)
    if not vm.snapshot_state(MODEL,folder)[1]:raise ValueError("LTX snapshot changed")
    part=job["parts"][0]
    validate(part)
    if not all(importlib.metadata.version(k)=="1.6.3" for k in ("ltx-core","ltx-pipelines")):
        raise RuntimeError("LTX 2.5 needs ltx-core and ltx-pipelines 1.6.3")
    paths={k:str(vm.safe_file(folder,name)) for k,name in COMPONENTS.items()}
    render(part,paths,root,device="mps")


def render(part,paths,root,device="cuda"):
    import torch
    from ltx_pipelines.distilled import DistilledPipeline
    from ltx_pipelines.utils.model_paths import ModelPaths
    from ltx_pipelines.utils.types import ImageConditioningInput,OffloadMode
    from ltx_pipelines.utils.constants import DISTILLED_SIGMA_VALUES,STAGE_2_DISTILLED_SIGMA_VALUES
    from ltx_pipelines.utils.media_io import encode_video
    import ltx_pipelines.utils.samplers as samplers
    if tuple(DISTILLED_SIGMA_VALUES)!=SG1 or tuple(STAGE_2_DISTILLED_SIGMA_VALUES)!=SG2:
        raise RuntimeError("Unexpected distilled schedule")
    validate(part)
    images=[]
    for row in part["keyframes"]:
        path=root/row["image"]
        if not path.is_file() or path.is_symlink():raise ValueError("Missing LTX keyframe")
        with path.open("rb") as image:head=image.read(24)
        if len(head)!=24 or head[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or struct.unpack(">II",head[16:24])!=(part["width"],part["height"]):
            raise ValueError("LTX keyframe must match the approved native canvas")
        images.append(ImageConditioningInput.at(str(path),row["index"],row["strength"]))
    components=dict(paths)
    upsampler=components.pop("spatial_upsampler_path")
    stage("Load LTX 2.5 native pipeline")
    pipeline=DistilledPipeline(ModelPaths.from_split(**components),upsampler,loras=(),
                               device=torch.device(device),quantization=None,
                               offload_mode=OffloadMode(part["ltx25_offload"]))
    stage("LTX 2.5 encode and sample 8 plus 3")
    with torch.inference_mode(),sampler_progress(samplers):
        result=pipeline(prompt=part["prompt"],seed=part["seed"],height=part["height"],width=part["width"],
                        frame_rate=24.,images=images,num_frames=part["frames"],enhance_prompt=False)
        if result.num_frames!=part["frames"]:raise RuntimeError("Unexpected LTX native frames")
        stage("LTX 2.5 native video encode")
        # A/V model internally conditions audio, but the deliverable is silent.
        encode_video(result.video,24.,None,root/"result.mp4",video_chunks_number=None,crf=14)
