"""Public, revision-pinned downloads only. Run inside the isolated CUDA job."""
import errno
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import urllib.request

from cuda_worker import checkout, install, stage, matches_gpu


class XetRequired(ValueError):
    """The standard Hub HTTP transport cannot start a file over 50 GB."""


class WeightDownloadError(RuntimeError):
    pass


class WeightVerificationError(ValueError):
    pass


class WeightStorageError(WeightDownloadError):
    pass


class WeightAccessError(WeightDownloadError):
    pass


class WeightSourceError(WeightDownloadError):
    pass


class WeightNetworkError(WeightDownloadError):
    pass


def check_space(path,size):
    if not os.environ.get("SG_CHECK_WEIGHT_SPACE") or not size:return
    folder=Path(path)
    while not folder.exists() and folder!=folder.parent:folder=folder.parent
    free=shutil.disk_usage(folder).free
    needed=int(size)+(2<<30)
    if free<needed:
        stage("disk need %.1f free %.1f GiB"%(needed/2**30,free/2**30))
        raise WeightStorageError("model cache space insufficient")

def download_error(exc,path,size):
    # Classify only fixed, non-sensitive reason codes. Never expose signed Hub
    # URLs, headers, access tokens, local paths or remote exception text.
    seen=set();current=exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        http=getattr(getattr(current,"response",None),"status_code",None)
        name=type(current).__name__
        msg=str(current).lower()
        if (getattr(current,"errno",None) in (errno.ENOSPC,errno.EDQUOT)
                or any(s in msg for s in ("no space left on device","disk quota exceeded","not enough space","insufficient disk space"))):
            folder=Path(path)
            while not folder.exists() and folder!=folder.parent:folder=folder.parent
            try:
                free=shutil.disk_usage(folder).free
                stage("disk need %.1f free %.1f GiB"%((size+(2<<30))/2**30,free/2**30))
            except OSError:pass
            return WeightStorageError("model cache space insufficient")
        if http in (401,403) or name=="GatedRepoError":return WeightAccessError("model access denied")
        if http==404 or name in ("EntryNotFoundError","RemoteEntryNotFoundError","RevisionNotFoundError","RepositoryNotFoundError"):
            return WeightSourceError("model source missing")
        if isinstance(current,ValueError) and "regular download method" in msg:return XetRequired("Xet unavailable")
        if http in (408,429,500,502,503,504) or name in ("ConnectError","ReadError","ReadTimeout","ConnectTimeout","Timeout","TimeoutError","ConnectionError","LocalEntryNotFoundError"):
            return WeightNetworkError("model network failure")
        current=current.__cause__ or current.__context__
    return WeightDownloadError("model download failed")

def relative_cache(root,name,allow_missing=False):
    """Reject path traversal, symlinks and shared writable cache paths."""
    if (not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_./-]+",name)
            or any(p in ("",".","..") for p in name.split("/"))):return None
    root=Path(root)
    try:
        s=root.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:return None
        current=root
        parts=name.split("/")
        for index,part in enumerate(parts):
            current=current/part
            try:s=current.lstat()
            except FileNotFoundError:return root/name if allow_missing else None
            if stat.S_ISLNK(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o022:return None
            if index!=len(parts)-1 and not stat.S_ISDIR(s.st_mode):return None
        return current
    except OSError:return None

def cache_target(cache,name):
    path=cache/name
    if os.environ.get("SG_WORKSPACE_CACHE") and relative_cache(cache,name,allow_missing=True) is None:
        raise WeightVerificationError("unsafe model cache path")
    return path

def cached_snapshot(root,item,strict=False):
    marker=root/".stargate-complete"
    if strict and (relative_cache(root.parent,root.name+"/.stargate-complete") is None or
                   any(relative_cache(root.parent,root.name+"/"+name) is None for name in item["files"])):
        return False
    return (marker.is_file() and not marker.is_symlink() and
            all(match(root/name,sha) for name,sha in item["files"].items()))

def download(item, path, opts):
    from huggingface_hub import hf_hub_download
    if item.get("size",0)>50_000_000_000:
        from huggingface_hub import constants
        if constants.HF_HUB_DISABLE_XET:
            raise XetRequired("Xet disabled")
        try:
            import hf_xet
        except (ImportError,OSError):
            raise XetRequired("Xet unavailable") from None
        stage("Xet large file")
    check_space(path,item.get("size",0))
    try:
        # Hugging Face local_dir keeps .incomplete files and resumes them.
        # Only a final file that failed SHA verification is force-refetched.
        hf_hub_download(filename=item["file"],force_download=path.exists(),**opts)
    except Exception as exc:
        raise download_error(exc,path,item.get("size",0)) from None
    if not match(path,item["sha256"]):
        raise WeightVerificationError("model verification failed")


def match(path,expected):
    if not path.is_file() or path.is_symlink():return False
    with path.open("rb") as f:
        digest=hashlib.sha256()
        while block:=f.read(4<<20):digest.update(block)
        return digest.hexdigest()==expected


def fetch(weights,cache):
    from huggingface_hub import snapshot_download
    files={}
    legacy=Path(os.environ["SG_LEGACY_MODEL_DIR"]) if os.environ.get("SG_LEGACY_MODEL_DIR") else None
    for key,item in weights.items():
        if item.get("merge"):continue
        stage("weights "+key)
        # Never execute Python from the persistent weight cache.
        root=cache_target(cache,item["revision"])
        opts=dict(repo_id=item["repo"],revision=item["revision"],local_dir=str(root),token=False)
        if "files" in item:
            # A completed snapshot also contains its tokenizer/config files.
            # Reuse only after the pinned shards have passed verification.
            marker=cache_target(cache,item["revision"]+"/.stargate-complete")
            strict=bool(os.environ.get("SG_WORKSPACE_CACHE"))
            if cached_snapshot(root,item,strict):
                stage("cached "+key)
            elif legacy is not None and cached_snapshot(legacy/item["revision"],item,True):
                root=legacy/item["revision"]
                stage("verified legacy "+key)
            else:
                for name in item["files"]:cache_target(cache,item["revision"]+"/"+name)
                marker.unlink(missing_ok=True)
                check_space(root,item.get("size",0))
                try:snapshot_download(**opts,allow_patterns=list(item["files"]) if item.get("exact_files") else [*item["files"],"*.json","*.txt","*.model","*.jinja"])
                except Exception as exc:raise download_error(exc,root,item.get("size",0)) from None
                for name,digest in item["files"].items():
                    if not match(cache_target(cache,item["revision"]+"/"+name),digest):raise WeightVerificationError("model shard verification failed")
                marker.touch(exist_ok=False)
            files[key]=str(root)
            continue
        name=item["file"]
        rel=item["revision"]+"/"+name
        path=cache_target(cache,rel)
        old=relative_cache(legacy,rel) if legacy is not None else None
        if match(path,item["sha256"]):stage("cached "+key)
        elif old is not None and match(old,item["sha256"]):
            path=old
            stage("verified legacy "+key)
        else:
            stage("download "+key+" "+str(round(item.get("size",0)/1e9,1))+" GB")
            if path.is_symlink():raise WeightVerificationError("invalid cache path")
            download(item,path,opts)
            stage("verified "+key)
        files[key]=str(path)
    for key,item in weights.items():
        if not item.get("merge"):continue
        from encoder_merge import merge
        lang,vision=item["merge"]
        stage("assembling "+lang)
        name=item["sha256"]+".gguf"
        target=cache_target(cache,name)
        old=relative_cache(legacy,name) if legacy is not None else None
        verified=match(target,item["sha256"])
        if not verified and old is not None and match(old,item["sha256"]):
            files[key]=str(old)
            stage("verified legacy "+key)
            continue
        if not verified:
            check_space(target,item.get("size",0))
            import tempfile
            with tempfile.TemporaryDirectory(dir=cache) as scratch:
                partial=Path(scratch)/"combined.gguf"
                with open(files[lang],"rb") as a,open(files[vision],"rb") as b,partial.open("xb") as out:
                    merge(a,b,out,weights[lang]["size"])
                if not match(partial,item["sha256"]):raise ValueError("encoder verification failed")
                os.replace(partial,target)
        files[key]=str(target)
    return files


def setup(job):
    part=job["parts"][0]
    def packages(*args):
        import importlib.util
        pip=[sys.executable,"-m","pip","install","--no-cache-dir"] if importlib.util.find_spec("pip") else [
             "uv","pip","install","--no-cache","--python",sys.executable]
        subprocess.run([*pip,"--quiet",*args],check=True)
    stage("CUDA setup")
    if "qwen" in job["weights"]:
        checkout("huggingface/diffusers","c15a6b0ebf732d8e2aa43784943769f1b8b14670","diffusers_src")
        packages("./diffusers_src","transformers>=5.2","accelerate>=1.13","sentencepiece","protobuf")
        if part["cuda"]["quant"]!="none":
            try:
                packages("bitsandbytes>=0.48,<1")
            except subprocess.CalledProcessError:
                stage("CUDA bitsandbytes install unavailable")
    elif "swift" in job["weights"]:
        checkout("H-oliday/SwiftVR","6f96360f561a9162dda36b0a381cb8b46fb4d171","restoration")
        packages("diffusers==0.36.0","transformers==5.2.0","accelerate","decord","einops","imageio","imageio-ffmpeg")
        sys.path.insert(0,str(Path("restoration").resolve()))
    else:
        install(bool(part.get("pi")))
        sys.path.insert(0,str(Path("core").resolve()))
        if any(item.get("file","").endswith(".gguf") for item in job["weights"].values()):
            packages("gguf>=0.13.0","protobuf")
            checkout("city96/ComfyUI-GGUF","6ea2651e7df66d7585f6ffee804b20e92fb38b8a","sg_gguf")
        if part.get("flash"):
            checkout("Video-Rebirth/ComfyUI-HyperFlow-Flash","356649c32dca9a1dd46608d530ccb5e025fb338d","sg_flash")
        if "viggle" in job["weights"]:
            url="https://huggingface.co/Viggle/Viggle-Remake/resolve/7e5be143702dd53b9154482de673b8519ed2d4d6/comfyui/ComfyUI-Viggle-Remake/nodes.py"
            module=Path("sg_viggle.py")
            with urllib.request.urlopen(url,timeout=60) as src:module.write_bytes(src.read())
            if not match(module,"13de28936065112503bc30abefefb356bfb3d51709a51ce28993e8b42001645c"):
                raise ValueError("Viggle extension mismatch")
    import torch
    if not torch.cuda.is_available() or not matches_gpu(job["gpu"],torch.cuda.get_device_name(0)):
        raise RuntimeError("CUDA unavailable")
    import cuda_diagnostics as diagnostic
    diagnostic.mark("weights")
    files=fetch(job["weights"],Path(os.environ["SG_MODEL_DIR"]))
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
    return files


def plain_gguf(path):
    import gguf,torch
    from sg_gguf import loader
    data={}
    for t in gguf.GGUFReader(str(path)).tensors:
        shape=torch.Size(tuple(int(x) for x in reversed(t.shape)))
        raw=torch.from_numpy(t.data)
        kind=t.tensor_type.name
        if kind=="BF16":val=raw.view(torch.bfloat16).reshape(shape)
        elif kind in ("F32","F16"):val=raw.reshape(shape)
        else:val=loader.GGMLTensor(raw,tensor_type=t.tensor_type,tensor_shape=shape)
        if t.name=="visual.patch_embed.proj.weight":
            if kind not in ("F16","BF16","F32"):val=loader.dequantize_tensor(val,dtype=torch.float16)
            val=val.reshape(1152,3,2,16,16)
        data[t.name]=val
    return data


def text_encoder(path):
    import comfy.sd
    if Path(path).name=="qwen3vl_32b_minimax_h3_bf16.safetensors":
        import torch
        if not torch.cuda.is_bf16_supported():raise RuntimeError("BF16 is unavailable on this device")
        stage("CUDA Qwen3-VL BF16")
        return comfy.sd.load_clip(ckpt_paths=[path],clip_type=comfy.sd.CLIPType.MINIMAX,
                                 model_options={"dtype":torch.bfloat16},disable_dynamic=True)
    if path.endswith(".gguf"):
        from sg_gguf import nodes
        return nodes.CLIPLoaderGGUF().load_patcher([path],comfy.sd.CLIPType.MINIMAX,[plain_gguf(path)])
    return comfy.sd.load_clip(ckpt_paths=[path],clip_type=comfy.sd.CLIPType.MINIMAX,disable_dynamic=True)


def diffusion(path,flash=False,opt=None):
    import comfy.sd,nodes,torch
    from cuda_optim import model_options
    options=model_options(opt or {},torch)
    if opt and not flash:stage("CUDA H3 dtype "+str(options.get("dtype","auto")).split(".")[-1])
    if path.endswith(".gguf"):
        import sg_gguf
        from sg_gguf import nodes as gg
        nodes.NODE_CLASS_MAPPINGS.update(sg_gguf.NODE_CLASS_MAPPINGS)
        if not flash:
            model=comfy.sd.load_diffusion_model_state_dict(plain_gguf(path),model_options=dict(options,custom_operations=gg.GGMLOps()),disable_dynamic=True)
            return gg.GGUFModelPatcher.clone(model)
    if flash:
        from sg_flash.loader_nodes import load_hyperflow
        return load_hyperflow(path)
    return comfy.sd.load_diffusion_model(path,model_options=options,disable_dynamic=True)


def vae(path):
    import comfy.sd,comfy.utils
    state,meta=comfy.utils.load_torch_file(path,safe_load=True,return_metadata=True)
    obj=comfy.sd.VAE(sd=state,metadata=meta)
    obj.throw_exception_if_invalid()
    return obj
