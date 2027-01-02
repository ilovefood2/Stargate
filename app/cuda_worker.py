"""Self-contained CUDA job. Only the reviewed packet is available in the job directory."""
import gc
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tarfile
import urllib.request
import wave

COMFY = "10cdd12609eb17e8a90f2a2dd811b1c82f6107e7"  # v0.46.2
PIFLOW = "d36494a309254a44c175b558abc7cd0719e78082"
H3 = ("Comfy-Org/MiniMax-H3","7361244d1a5a44bb6d1b3e72b9b2fe3d7bba968e")
PI = ("Lakonik/pi-H3","dc5e89e06d898f014f705e6b1108fa5b25f3b396")
WEIGHTS = {
    "fl": ("diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors","e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a"),
    "ref": ("diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors","9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779"),
    "clip": ("text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors","bc2ced0fbea64757fa9acddccfc0b3f4819d1dcf1da6c124d690d368be283923"),
    "video": ("vae/minimax_h3_video_vae_fp16.safetensors","7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522"),
    "audio": ("vae/minimax_h3_audio_vae_fp32.safetensors","8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48"),
    "pi4": ("pi_h3_1_5_4step_adapter/diffusion_pytorch_model.safetensors","5cef4a7638cca4d8f0d2c26cc33ae02c3180ff7645d30d4bbb80b077ec4e0e65"),
    "fl4": ("loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors","c396a9a06f58399e9df9754b18299818d84a2ddd371724ba48fe4a41221437dc"),
    "ref4": ("loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors","5b9ab5ade15d0775676d01a907268a69a1468dc6033b3b0d3ded5502f3ebb84c"),
}


def validate_model_license(job):
    if any(str(row.get("repo","")).lower() in ("sulphurai/sulphur-3","abiray/sulphur-3-gguf") for row in job.get("weights",{}).values()) and job.get("model_license")!="minimax-h3-community-permitted-use":
        raise ValueError("Sulphur-3 license acceptance required before download")


def matches_gpu(gpu,device):
    # G4 is the Colab accelerator label. CUDA reports the physical NVIDIA model.
    if gpu=="G4":
        return bool(re.search(r"\b(?:G4|RTX\s+PRO\s+6000\s+Blackwell)\b",device,re.I))
    return bool(re.search(r"\b"+re.escape(gpu)+r"\b",device,re.I))


def stage(message):
    print("SG_STAGE "+message,flush=True)


def configure_h3_attention(model, torch):
    """Select attention on this H3 ModelPatcher before constructing the guider."""
    # Comfy 0.46.2 can dispatch to a checkpoint's preferred Kitchen INT8
    # kernel even when the global backend is PyTorch and CK disabled CUDA.
    # A model override takes precedence over that preference in wrap_attn.
    version = torch.version.cuda or ""
    major = version.split(".", 1)[0]
    if major.isdecimal() and int(major) >= 13:
        return
    if "optimized_attention_override" in model.model_options["transformer_options"]:
        return
    from comfy.ldm.modules.attention import attention_pytorch
    model.set_model_optimized_attention(attention_pytorch)
    stage("CUDA H3 attention PyTorch SDPA / CK INT8 bypass")


def checkout(repository, revision, folder):
    archive = Path(folder+".tar.gz")
    url = f"https://codeload.github.com/{repository}/tar.gz/{revision}"
    with urllib.request.urlopen(url,timeout=90) as src, archive.open("xb") as dst:
        shutil.copyfileobj(src,dst)
    with tarfile.open(archive) as tar:
        tar.extractall(filter="data")
        Path(tar.getnames()[0].split("/")[0]).rename(folder)


def install(pi):
    import cuda_diagnostics as diagnostic
    diagnostic.mark("dependencies")
    stage("CUDA dependencies")
    checkout("Comfy-Org/ComfyUI",COMFY,"core")
    if pi:
        checkout("Lakonik/ComfyUI-piFlow",PIFLOW,"piflow")
    requirements = [s for s in Path("core/requirements.txt").read_text().splitlines()
                    if s.strip() and not s.startswith(("#","comfyui-"))]
    if importlib.util.find_spec("pip"):
        installer = [sys.executable,"-m","pip","install","--disable-pip-version-check","--no-cache-dir"]
    else:
        installer = ["uv","pip","install","--python",sys.executable,"--no-cache"]
    # Older Hub packages can omit this dependency even on Linux x86_64.
    xet=os.environ.get("HF_XET_CACHE") and os.environ.get("HF_HUB_DISABLE_XET")=="0"
    hub=["huggingface_hub>=0.32","hf-xet>=1.2,<2"] if xet else ["huggingface_hub"]
    sp.run([*installer,"--quiet",*requirements,*hub,"imageio-ffmpeg"],check=True)


def weight(key,cache):
    from huggingface_hub import hf_hub_download
    repo,revision = PI if key=="pi4" else H3
    name,digest = WEIGHTS[key]
    stage("H3 "+key)
    root = cache/revision
    path = root/name
    if not path.exists():
        hf_hub_download(repo,name,revision=revision,local_dir=str(root),token=False)
    with path.open("rb") as src:
        if hashlib.file_digest(src,"sha256").hexdigest()!=digest:
            raise ValueError("Invalid weights: "+key)
    return str(path.resolve())


def encode(frames,audio,rate):
    import imageio_ffmpeg
    import torch
    with wave.open("sound.wav","wb") as out:
        out.setparams((audio.shape[1],2,int(rate),0,"NONE","not compressed"))
        out.writeframes((audio[0].T.clamp(-1,1)*32767).short().numpy().tobytes())
    n,h,w,_ = frames.shape
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error","-n","-f","rawvideo",
           "-pix_fmt","rgb24","-s",f"{w}x{h}","-r","24","-i","pipe:0","-i","sound.wav",
           "-c:v","libx264","-preset","fast","-crf","15","-pix_fmt","yuv420p","-c:a","aac",
           "-af","apad","-b:a","256k","-t",str(n/24),"-movflags","+faststart","result.mp4"]
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        for frame in frames:
            if not torch.isfinite(frame).all():
                raise ValueError("Nonfinite frame")
            proc.stdin.write((frame.cpu().float().clamp(0,1)*255).round().byte().numpy().tobytes())
    if proc.returncode:
        raise RuntimeError("Video encoding failed")


def infer(job,files):
    import torch
    import numpy as np
    from PIL import Image
    from comfy.cli_args import args
    args.disable_metadata = True
    import comfy.sd
    import comfy.utils
    import comfy.model_management as mm
    import nodes
    from comfy_extras import nodes_custom_sampler as sampler, nodes_minimax_h3 as h3

    def free():
        mm.unload_all_models()
        gc.collect()
        mm.soft_empty_cache()

    def vae(key):
        state,meta = comfy.utils.load_torch_file(files[key],safe_load=True,return_metadata=True)
        obj = comfy.sd.VAE(sd=state,metadata=meta)
        obj.throw_exception_if_invalid()
        return obj

    def picture(key):
        if key not in job["images"]:
            return None
        with Image.open(key+".png") as src:
            return torch.from_numpy(np.array(src.convert("RGB"))).float().div_(255)[None]

    import cuda_diagnostics as diagnostic
    diagnostic.mark("h3_text_load")
    stage("H3 conditioning")
    clip = comfy.sd.load_clip(ckpt_paths=[files["clip"]],clip_type=comfy.sd.CLIPType.MINIMAX)
    diagnostic.mark("h3_conditioning")
    dims = (job["width"],job["height"],job["frames"])
    if job["mode"]=="ref2v":
        refs = {key:picture(key) for key in job["images"]}
        pos,z = h3.MiniMaxH3ReferenceToVideo.execute(clip,job["prompt"],*dims,"match",
                    vae=vae("video"),ref_images=refs).result
    else:
        pos,z = h3.MiniMaxH3ImageToVideo.execute(clip,vae("video"),job["prompt"],*dims,
                    picture("first"),picture("last")).result
    del clip
    free()
    diagnostic.mark("h3_model_load")
    stage("H3 sampling")
    model = comfy.sd.load_diffusion_model(files["base"],model_options={},disable_dynamic=True)
    model = h3.MiniMaxH3SigmaShift.execute(model,12.,3.)[0]
    if job["profile"]=="pi4":
        import folder_paths
        from piflow.lakonlab_loaders import LakonLabAdapterLoader
        from piflow.piflow_scheduler import PiFlowScheduler
        adapter = Path(files["adapter"])
        folder_paths.folder_names_and_paths["loras"] = ([str(adapter.parent)],{".safetensors"})
        model = LakonLabAdapterLoader().load_adapter(model,adapter.name,1.)[0]
        sigmas = PiFlowScheduler().get_sigmas(model,4,0.,1.,.5)[0]
    else:
        weights = comfy.utils.load_torch_file(files["adapter"],safe_load=True)
        model = comfy.sd.load_bypass_lora_for_models(model,None,weights,1.,0.)[0]
        del weights
        sigmas = sampler.BasicScheduler.execute(model,"simple",4,1.)[0]
    diagnostic.mark("h3_sampler_prepare")
    configure_h3_attention(model, torch)
    diagnostic.mark("h3_sampling")
    samples = sampler.SamplerCustomAdvanced.execute(sampler.RandomNoise.execute(job["seed"])[0],
              sampler.BasicGuider.execute(model,pos)[0],sampler.KSamplerSelect.execute("euler")[0],sigmas,z)[0]
    del model, pos, z
    free()
    diagnostic.mark("h3_vae_decode")
    stage("H3 decoding")
    frames = nodes.VAEDecode().decode(vae("video"),samples)[0]
    if len(frames)!=job["frames"]:
        raise ValueError("Frame count mismatch")
    free()
    audio_vae = vae("audio")
    x = audio_vae.decode(samples["samples"].unbind()[-1]).movedim(-1,1).float().cpu()
    x = x/(x.std(dim=(1,2),keepdim=True)*5).clamp(min=1.)
    rate = samples.get("sample_rate",getattr(audio_vae,"audio_sample_rate_output",
                       getattr(audio_vae,"audio_sample_rate",44100)))
    diagnostic.mark("h3_output")
    encode(frames,x,rate)


def main():
    job = json.loads(Path("job.json").read_text())
    gpu_id = os.environ.get("SG_GPU_UUID","0")
    device = sp.check_output(["nvidia-smi","--query-gpu=name","--format=csv,noheader","-i",gpu_id],text=True).strip()
    if not matches_gpu(job["gpu"],device):
        card=next((gpu for gpu in job.get("backups",[]) if matches_gpu(gpu,device)),None)
        if not card or job.get("schema")!=2:raise RuntimeError("Wrong GPU")
        sys.path.insert(0,str(Path.cwd()))
        import cuda_optim
        job["gpu"]=card
        for part in job["parts"]:
            if "cuda" in part:part["cuda"]=cuda_optim.for_gpu(part["cuda"],card)
    stage(job["gpu"])
    os.environ.update(HF_HUB_DISABLE_IMPLICIT_TOKEN="1",HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_PROGRESS_BARS="1",PIP_NO_INPUT="1")
    if job.get("schema")==2:
        validate_model_license(job)
        sys.path.insert(0,str(Path.cwd()))
        sys.modules["cuda_worker"]=sys.modules[__name__]
        if "moss" in job["weights"]:
            from moss_cuda import run
        elif job.get("video_diffusers"):
            from video_worker import run
        elif job.get("tela"):
            from tela_worker import run
        else:
            from cuda_workbench import run
        import cuda_diagnostics as diagnostic
        diagnostic.mark("tela" if job.get("tela") else "moss" if "moss" in job["weights"] else "diffusers" if job.get("video_diffusers") else "dependencies")
        run(job)
        stage("complete")
        return
    install(job["profile"]=="pi4")
    sys.path[:0] = [str(Path("core").resolve()),str(Path.cwd())]
    import torch
    if not torch.cuda.is_available() or not matches_gpu(job["gpu"],torch.cuda.get_device_name(0)):
        raise RuntimeError("CUDA unavailable")
    import cuda_diagnostics as diagnostic
    diagnostic.mark("weights")
    cache = Path(os.environ["SG_MODEL_DIR"])
    files = {k:weight(k,cache) for k in ("clip","video","audio")}
    files["base"] = weight("ref" if job["mode"]=="ref2v" else "fl",cache)
    files["adapter"] = weight(job["profile"],cache)
    os.environ["HF_HUB_OFFLINE"] = "1"
    with torch.inference_mode():
        infer(job,files)
    stage("complete")


if __name__=="__main__":
    # Isolated Python omits the script directory; load only our bundled helper.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import cuda_diagnostics as diagnostic
    try:main()
    except Exception as exc:
        diagnostic.emit(exc)
        stage("failed "+diagnostic.exception_class(exc))
        # A raw traceback can contain prompts, paths and credentials.
        # Preserve nonzero exit status without printing the exception text.
        raise SystemExit(1) from None
