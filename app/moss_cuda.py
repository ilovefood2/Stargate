"""MOSS-Image SFT on a reviewed CUDA node. Only the standard CUDA packet includes this file."""
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

REPO = "OpenMOSS-Team/MOSS-Image-SFT"
REV = "f972bd4b4b9e3852133cc5da954d87bc32cd8fb9"
PIPE_SHA = "1dac1aca9feb1bfdfc727a401e4b67d61a505d3190706d1b7d2d784f88678b31"


def validate(job):
    parts = job.get("parts",[])
    weights = job.get("weights",{})
    item = weights.get("moss",{})
    if (job.get("schema")!=2 or job.get("tela") or job.get("video_diffusers") or job.get("magi2") or
            len(parts)!=1 or parts[0].get("mode")!="image" or parts[0].get("image_engine")!="moss" or
            parts[0].get("images") or set(weights)!={"moss"} or item.get("repo")!=REPO or
            item.get("revision")!=REV or item.get("exact_files") is not True or
            not item.get("files") or any(not p.endswith((".json",".jinja",".safetensors")) for p in item["files"])):
        raise ValueError("invalid MOSS-Image packet")
    return parts[0]


def install():
    deps=["diffusers==0.38.0","transformers==5.3.0","accelerate>=1.10,<2",
          "huggingface-hub>=1.5,<2","hf-xet>=1.2,<2","safetensors>=0.6","Pillow>=10","numpy<2.4"]
    pip=([sys.executable,"-Im","pip","install","--no-cache-dir","--disable-pip-version-check"]
         if importlib.util.find_spec("pip") else ["uv","pip","install","--python",sys.executable,"--no-cache"])
    subprocess.run([*pip,"--quiet",*deps],check=True)


def load_pipeline(folder,stage):
    # Upstream uses a custom pipeline. Fetch that one file at a fixed commit,
    # verify it before import, and never import Python from the model cache.
    from huggingface_hub import hf_hub_download
    source=Path(hf_hub_download(repo_id=REPO,revision=REV,token=False,
                filename="transformer/pipeline_moss_image.py",local_dir=str(folder)))
    if source.is_symlink() or source.stat().st_size!=25060 or hashlib.sha256(source.read_bytes()).hexdigest()!=PIPE_SHA:
        raise ValueError("MOSS pipeline verification failed")
    spec=importlib.util.spec_from_file_location("pipeline_moss_image",source)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    stage("MOSS SFT weights")
    return module


def run(job):
    from cuda_worker import stage,matches_gpu
    from cuda_weights import fetch
    part=validate(job)
    stage("MOSS CUDA dependencies")
    install()
    import torch
    if (not torch.cuda.is_available() or not matches_gpu(job["gpu"],torch.cuda.get_device_name(0))
            or not torch.cuda.is_bf16_supported()):
        raise RuntimeError("MOSS requires BF16 CUDA")
    with tempfile.TemporaryDirectory(prefix="moss-code-") as tmp:
        upstream=load_pipeline(Path(tmp),stage)
        root=Path(fetch(job["weights"],Path(os.environ["SG_MODEL_DIR"]))["moss"])
        os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
        from diffusers import AutoencoderKLFlux2
        from transformers import AutoTokenizer, Qwen3_5Model
        stage("MOSS SFT load")
        local=dict(local_files_only=True)
        pipe=upstream.MOSSImagePipeline(
            transformer=upstream.MOSSImageTransformer.from_pretrained(
                root/"transformer",torch_dtype=torch.bfloat16,use_safetensors=True,**local).eval(),
            scheduler=upstream.MOSSImageScheduler.from_pretrained(root/"scheduler",**local),
            text_encoder=Qwen3_5Model.from_pretrained(
                root/"text_encoder",dtype=torch.bfloat16,use_safetensors=True,**local).eval(),
            tokenizer=AutoTokenizer.from_pretrained(root/"tokenizer",trust_remote_code=False,**local),
            vae=AutoencoderKLFlux2.from_pretrained(root/"vae",torch_dtype=torch.float32,use_safetensors=True,**local).eval())
        pipe.enable_model_cpu_offload()
        pipe.set_progress_bar_config(disable=True)
        step=pipe.scheduler.step
        done=0
        def report(*args,**kwargs):
            nonlocal done
            result=step(*args,**kwargs)
            done+=1
            stage(f"step {done}/{part['steps']}")
            return result
        pipe.scheduler.step=report
        with torch.inference_mode():
            image=pipe(prompt=part["prompt"],negative_prompt=part.get("negative_prompt",""),
                       width=part["width"],height=part["height"],num_inference_steps=part["steps"],
                       guidance_scale=part["guidance"],
                       generator=torch.Generator(device="cpu").manual_seed(part["seed"])).images[0]
        if image.size!=(part["width"],part["height"]):raise ValueError("MOSS output dimensions")
        image.save("result.png",format="PNG")
        with zipfile.ZipFile("result.zip","x") as z:z.write("result.png","result0.png")
