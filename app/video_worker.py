"""Isolated, explicit Diffusers pipelines; no project paths in remote packets."""
from pathlib import Path
import importlib.metadata
import json
import os
import subprocess
import sys
import zipfile

CLOUD=__name__!="__main__"
def stage(name):print(("SG_STAGE " if CLOUD else "STAGE ")+name,flush=True)

PINNED={"diffusers":"0.36.0","transformers":"4.57.3","huggingface-hub":"0.36.2",
        "accelerate":"1.12.0","imageio-ffmpeg":"0.6.0","safetensors":"0.7.0"}
AUX=("sentencepiece","protobuf","ftfy","Pillow","psutil","pyyaml","numpy<2.4","hf-xet>=1.1,<2")


def setup():
    # The SSH runner isolates this CUDA environment from H3/Qwen. It already
    # installs torch matching the verified GPU driver; do not replace torch.
    try:
        ready=all(importlib.metadata.version(k)==v for k,v in PINNED.items())
        ready=ready and all(importlib.metadata.version(x) for x in
                            ("sentencepiece","protobuf","ftfy","Pillow","psutil","pyyaml","numpy","hf-xet"))
    except importlib.metadata.PackageNotFoundError:ready=False
    if ready:return
    stage("Diffusers dependencies")
    subprocess.run([sys.executable,"-Im","pip","install","--no-input","--disable-pip-version-check","--no-cache-dir",
                    "--quiet","--index-url","https://pypi.org/simple",*[f"{k}=={v}" for k,v in PINNED.items()],*AUX],check=True)


def pipeline_class(key,image=False):
    # Import only the chosen real Diffusers pipeline. No dynamic remote code.
    if key=="wan21" and not image:
        from diffusers import WanPipeline
        return WanPipeline
    if key=="hunyuan" and not image:
        from diffusers import HunyuanVideoPipeline
        return HunyuanVideoPipeline
    if key=="ltx":
        from diffusers import LTXPipeline,LTXImageToVideoPipeline
        return LTXImageToVideoPipeline if image else LTXPipeline
    raise ValueError("Unsupported video mode")


def validate(part):
    key=part.get("family")
    fps,stride={"wan21":(16,4),"hunyuan":(24,4),"ltx":(24,8)}[key]
    w,h=part["width"],part["height"]
    if (part["mode"]!="diffusers_video" or type(w) is not int or type(h) is not int
        or (max(w,h),min(w,h)) not in ((320,192),(832,480),(1280,704))
        or (key=="wan21" and max(w,h)>832) or part["fps"]!=fps or type(part["seconds"]) is not int
        or not 1<=part["seconds"]<=5 or part["frames"]!=part["seconds"]*fps+1
        or (part["frames"]-1)%stride or type(part["steps"]) is not int or not 4<=part["steps"]<=60
        or type(part["seed"]) is not int or not 0<=part["seed"]<2**31
        or not isinstance(part["prompt"],str) or not 0<len(part["prompt"])<=4000
        or part.get("image") and (key!="ltx" or part["image"]!="input0.png")):
        raise ValueError("Invalid video packet")
    return key


def local_embeddings(pipe,folder,key,prompt):
    """Evaluate T5 in order, loading one verified block at a time from the Data drive."""
    import torch
    from safetensors import safe_open
    from transformers import UMT5EncoderModel,T5EncoderModel
    base=folder/"text_encoder"
    cls=UMT5EncoderModel if key=="wan21" else T5EncoderModel
    config=cls.config_class.from_pretrained(str(base),local_files_only=True)
    with torch.device("meta"):
        encoder=cls(config).eval()
    mapping=json.loads((base/"model.safetensors.index.json").read_text())["weight_map"]
    def load(mod,prefix):
        weights={}
        for name in mod.state_dict():
            full=prefix+name
            shard=mapping[full]
            if Path(shard).name!=shard or not shard.endswith(".safetensors"):
                raise ValueError("Invalid local T5 shard")
            with safe_open(str(base/shard),framework="pt",device="cpu") as f:
                weights[name]=f.get_tensor(full).to(dtype=torch.bfloat16).to("mps")
        mod.load_state_dict(weights,strict=True,assign=True)
    def unload(mod,args,output):
        torch.mps.synchronize()
        mod.to_empty(device="meta")
    def preload(i):
        def before(mod,args):
            load(mod,f"encoder.block.{i}.")
            print(f"PROGRESS T5 {i+1}/{config.num_layers}",flush=True)
        return before
    load(encoder.shared,"shared.")
    encoder.encoder.embed_tokens=encoder.shared
    load(encoder.encoder.final_layer_norm,"encoder.final_layer_norm.")
    for i,block in enumerate(encoder.encoder.block):
        block.register_forward_pre_hook(preload(i))
        block.register_forward_hook(unload)
    pipe.text_encoder=encoder
    try:
        # One weight read for both positive and empty negative prompts.
        encoded=pipe.encode_prompt(prompt=[prompt,""],do_classifier_free_guidance=False,
                                   device=torch.device("mps"),max_sequence_length=512 if key=="wan21" else 128)
        embeddings=encoded[0]
        values=dict(prompt_embeds=embeddings[:1],negative_prompt_embeds=embeddings[1:])
        if key=="ltx":
            values.update(prompt_attention_mask=encoded[1][:1],negative_prompt_attention_mask=encoded[1][1:])
        return values
    finally:
        pipe.text_encoder=None
        del encoder
        torch.mps.empty_cache()


def render(p,folder,device,root):
    import torch
    import imageio_ffmpeg
    key=validate(p)
    cls=pipeline_class(key,bool(p.get("image")))
    if device=="mps":
        if not torch.backends.mps.is_available():raise RuntimeError("Metal unavailable")
        if key=="hunyuan" or max(p["width"],p["height"])>832 or p["seconds"]>3:
            raise ValueError("Unsupported local model or canvas")
    elif device=="cuda":
        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():raise RuntimeError("CUDA BF16 unavailable")
        if key=="hunyuan" and torch.cuda.get_device_properties(0).total_memory<76*(1<<30):
            raise RuntimeError("HunyuanVideo requires 80GB GPU")
    else:raise ValueError("Unknown device")
    stage("Load "+cls.__name__)
    overrides={"text_encoder":None} if device=="mps" else {}
    pipe=cls.from_pretrained(str(folder),**overrides,local_files_only=True,use_safetensors=True,
                             torch_dtype=torch.bfloat16,low_cpu_mem_usage=True)
    pipe.set_progress_bar_config(disable=True)
    if key=="wan21":pipe.vae.to(dtype=torch.float32)
    if hasattr(pipe.vae,"enable_tiling"):pipe.vae.enable_tiling()
    if device=="cuda" and torch.cuda.get_device_properties(0).total_memory<55*(1<<30):
        pipe.enable_model_cpu_offload()
    else:pipe.to(device)
    def progress(_pipeline,step,_timestep,values):
        print(("SG_STAGE step " if CLOUD else "PROGRESS Diffusers ")+f"{step+1}/{p['steps']}",flush=True)
        return values
    gen=torch.Generator(device="cpu").manual_seed(p["seed"])
    opts=dict(prompt=p["prompt"],width=p["width"],height=p["height"],num_frames=p["frames"],
              num_inference_steps=p["steps"],generator=gen,callback_on_step_end=progress,
              guidance_scale={"wan21":5.0,"ltx":3.0,"hunyuan":6.0}[key],output_type="pil")
    if key=="ltx":
        opts["frame_rate"]=p["fps"]
        if p.get("image"):
            from PIL import Image,ImageOps
            path=root/p["image"]
            if not path.is_file() or path.is_symlink():raise ValueError("Invalid first frame")
            with Image.open(path) as image:opts["image"]=ImageOps.fit(image.convert("RGB"),(p["width"],p["height"]))
    stage("Encode prompt and sample")
    with torch.inference_mode():
        if device=="mps":opts.update(local_embeddings(pipe,folder,key,opts.pop("prompt")))
        frames=pipe(**opts).frames[0]
    if len(frames)!=p["frames"]:raise RuntimeError("Unexpected frame count")
    stage("Encode video")
    writer=imageio_ffmpeg.write_frames(str(root/"result.mp4"),(p["width"],p["height"]),fps=p["fps"],
        codec="libx264",pix_fmt_in="rgb24",pix_fmt_out="yuv420p",quality=None,macro_block_size=1,
        output_params=["-crf","14","-movflags","+faststart"])
    writer.send(None)
    try:
        for frame in frames:
            if frame.size!=(p["width"],p["height"]):raise RuntimeError("Unexpected frame dimensions")
            writer.send(frame.convert("RGB").tobytes())
    finally:writer.close()


def validate_license_packet(job,key):
    expected={"ltx":"ltx-0.9-rail-m-academic-research","hunyuan":"hunyuan-community-permitted-use"}.get(key)
    if expected and job.get("model_license")!=expected:raise ValueError("Model license acceptance required before download")
    repo=job["weights"]["video_diffusers"].get("repo","").lower()
    if repo!={"wan21":"wan-ai/wan2.1-t2v-1.3b-diffusers","ltx":"lightricks/ltx-video","hunyuan":"hunyuanvideo-community/hunyuanvideo"}[key]:raise ValueError("Wrong licensed model family")

def run(job):
    if not job.get("video_diffusers") or len(job.get("parts",[]))!=1 or set(job["weights"])!={"video_diffusers"}:
        raise ValueError("Invalid video job")
    p=job["parts"][0];key=validate(p)
    validate_license_packet(job,key)
    from cuda_weights import fetch
    import torch
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():raise RuntimeError("CUDA BF16 required")
    if not os.environ.get("SG_MODEL_DIR"):raise ValueError("Missing node model directory")
    minimum=76 if key=="hunyuan" else 22
    if torch.cuda.get_device_properties(0).total_memory < minimum*(1<<30):raise ValueError("Insufficient VRAM before download")
    setup()
    folders=fetch(job["weights"],Path(os.environ["SG_MODEL_DIR"]))
    render(p,Path(folders["video_diffusers"]),"cuda",Path.cwd())
    with zipfile.ZipFile("result.zip","x",compression=zipfile.ZIP_STORED) as z:z.write("result.mp4","result0.mp4")


if __name__=="__main__":
    root=Path(sys.argv[1])
    render(json.loads((root/"job.json").read_text()),Path(sys.argv[2]),"mps",root)
