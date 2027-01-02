"""Isolated, explicit Diffusers pipelines; no project paths in remote packets."""
from pathlib import Path
import importlib.metadata
import hashlib
import json
import math
import re
import os
import subprocess
import sys
import zipfile

VACE="wan_vace_14b"
WAN22="wan22_ti2v_5b"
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
    if key==VACE:
        from diffusers import WanVACEPipeline
        return WanVACEPipeline
    if key==WAN22:
        from diffusers import WanPipeline,WanImageToVideoPipeline
        return WanImageToVideoPipeline if image else WanPipeline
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
    fps,stride={VACE:(16,4),WAN22:(24,4),"wan21":(16,4),"hunyuan":(24,4),"ltx":(24,8)}[key]
    w,h=part["width"],part["height"]
    if key==VACE:
        mode=part.get("vace_mode")
        pics,clips=part.get("pictures"),part.get("clips")
        cfg,scale=part.get("guidance"),part.get("conditioning_scale")
        if (type(pics) is not list or type(clips) is not list or
                any(type(x) is not str or not re.fullmatch(r"input[0-4]\.png",x) for x in pics) or
                any(type(x) is not str or not re.fullmatch(r"input[0-4]\.mp4",x) for x in clips) or
                type(cfg) not in (int,float) or not 1<=cfg<=12 or type(scale) not in (int,float) or not 0<=scale<=2 or
                type(part.get("negative_prompt")) is not str or len(part["negative_prompt"])>4000):
            raise ValueError("Invalid VACE conditions")
        if mode=="ref2v":
            if len(pics)>3 or len(clips)>2 or not (pics or clips):raise ValueError("Invalid VACE references")
        elif mode not in ("t2v","i2v","flf2v") or clips or len(pics)!={"t2v":0,"i2v":1,"flf2v":2}[mode]:
            raise ValueError("Invalid VACE keyframes")
    if (part["mode"]!="diffusers_video" or type(w) is not int or type(h) is not int
        or (max(w,h),min(w,h)) not in ((320,192),(832,480),(1280,720 if key==VACE else 736 if key==WAN22 else 704))
        or (key=="wan21" and max(w,h)>832) or part["fps"]!=fps or type(part["seconds"]) not in (float,int)
        or not 0<part["seconds"]<=5 or round(part["seconds"]*fps)<1 or not math.isclose(part["seconds"]*fps,round(part["seconds"]*fps))
        or part["frames"]!=1+math.ceil(max(fps,round(part["seconds"]*fps))/stride)*stride
        or (part["frames"]-1)%stride or type(part["steps"]) is not int or not 4<=part["steps"]<=60
        or type(part["seed"]) is not int or not 0<=part["seed"]<2**31
        or not isinstance(part["prompt"],str) or not 0<len(part["prompt"])<=4000
        or part.get("image") and (key not in ("ltx",WAN22) or part["image"]!="input0.png")):
        raise ValueError("Invalid video packet")
    return key


def local_embeddings(pipe,folder,key,prompt,negative=""):
    """Evaluate T5 in order, loading one verified block at a time from the Data drive."""
    import torch
    from safetensors import safe_open
    from transformers import UMT5EncoderModel,T5EncoderModel
    base=folder/"text_encoder"
    cls=UMT5EncoderModel if key in ("wan21",VACE) else T5EncoderModel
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
        encoded=pipe.encode_prompt(prompt=[prompt,negative],do_classifier_free_guidance=False,
                                   device=torch.device("mps"),max_sequence_length=512 if key in ("wan21",VACE) else 128)
        embeddings=encoded[0]
        values=dict(prompt_embeds=embeddings[:1],negative_prompt_embeds=embeddings[1:])
        if key=="ltx":
            values.update(prompt_attention_mask=encoded[1][:1],negative_prompt_attention_mask=encoded[1][1:])
        return values
    finally:
        pipe.text_encoder=None
        del encoder
        torch.mps.empty_cache()


def vace_conditions(p,root):
    """Both backends consume the same normalized, audio-free guide and mask."""
    from PIL import Image,ImageOps
    import imageio_ffmpeg
    size=(p["width"],p["height"])
    count=p["frames"]
    def source(name):
        path=root/name
        if path.is_symlink() or not path.is_file():raise ValueError("Missing VACE asset")
        return path
    def clip(name,mask):
        stream=imageio_ffmpeg.read_frames(str(source(name)),pix_fmt="rgb24")
        frames=[]
        try:
            if tuple(next(stream)["size"])!=size:raise ValueError("VACE guide geometry changed")
            for data in stream:
                if len(frames)>=count:raise ValueError("Too many VACE frames")
                frame=Image.frombytes("RGB",size,data)
                frames.append(frame.convert("L").point(lambda x:255 if x>=128 else 0).convert("RGB") if mask else frame)
        finally:stream.close()
        if len(frames)!=count:raise ValueError("Incomplete VACE guide")
        return frames
    pictures=[]
    for name in p["pictures"]:
        with Image.open(source(name)) as im:
            rgb=ImageOps.exif_transpose(im).convert("RGB")
            if p["vace_mode"]=="ref2v":
                rgb.thumbnail(size,Image.Resampling.LANCZOS)
                pictures.append(rgb)
            else:pictures.append(ImageOps.fit(rgb,size,method=Image.Resampling.LANCZOS))
    result={"conditioning_scale":p["conditioning_scale"]}
    if p["vace_mode"]=="ref2v":
        if pictures:result["reference_images"]=pictures
        if p["clips"]:result["video"]=clip(p["clips"][0],False)
        if len(p["clips"])==2:result["mask"]=clip(p["clips"][1],True)
    elif pictures:
        # White means generate, black means condition on the supplied frame.
        video=[Image.new("RGB",size,(128,128,128))]*count
        mask=[Image.new("RGB",size,"white")]*count
        for index,image in zip((0,-1),pictures):
            video[index]=image;mask[index]=Image.new("RGB",size,"black")
        result.update(video=video,mask=mask)
    return result


def render(p,folder,device,root):
    import torch
    import imageio_ffmpeg
    key=validate(p)
    cls=pipeline_class(key,bool(p.get("image")))
    if device=="mps":
        if not torch.backends.mps.is_available():raise RuntimeError("Metal unavailable")
    elif device=="cuda":
        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():raise RuntimeError("CUDA BF16 unavailable")
        if key=="hunyuan" and torch.cuda.get_device_properties(0).total_memory<76*(1<<30):
            raise RuntimeError("HunyuanVideo requires 80GB GPU")
    else:raise ValueError("Unknown device")
    stage("Load "+cls.__name__)
    # Hunyuan uses a pair of distinct encoders; only T5 families can use
    # the streaming single-encoder optimization.
    stream_t5=device=="mps" and key in ("wan21",VACE,"ltx")
    overrides={"text_encoder":None} if stream_t5 else {}
    pipe=cls.from_pretrained(str(folder),**overrides,local_files_only=True,use_safetensors=True,
                             torch_dtype=torch.bfloat16,low_cpu_mem_usage=True)
    pipe.set_progress_bar_config(disable=True)
    if key==WAN22:
        if not pipe.config.expand_timesteps or pipe.vae.config.scale_factor_spatial!=16 or pipe.vae.config.scale_factor_temporal!=4:
            raise ValueError("Wrong TI2V architecture")
        if p.get("image") and pipe.image_encoder is not None:
            raise ValueError("Wrong TI2V image conditioning")
    if key in ("wan21",VACE,WAN22):pipe.vae.to(dtype=torch.float32)
    if key==VACE:
        from diffusers import UniPCMultistepScheduler
        shift=5.0 if max(p["width"],p["height"])==1280 else 3.0
        pipe.scheduler=UniPCMultistepScheduler.from_config(pipe.scheduler.config,flow_shift=shift)
    if hasattr(pipe.vae,"enable_tiling"):pipe.vae.enable_tiling()
    if key==VACE and device=="cuda" and torch.cuda.get_device_properties(0).total_memory<46*(1<<30):
        stage("VACE sequential CPU offload")
        pipe.enable_sequential_cpu_offload()
    elif device=="cuda" and torch.cuda.get_device_properties(0).total_memory<55*(1<<30):
        pipe.enable_model_cpu_offload()
    else:pipe.to(device)
    def progress(_pipeline,step,_timestep,values):
        print(("SG_STAGE step " if CLOUD else "PROGRESS Diffusers ")+f"{step+1}/{p['steps']}",flush=True)
        return values
    gen=torch.Generator(device="cpu").manual_seed(p["seed"])
    opts=dict(prompt=p["prompt"],width=p["width"],height=p["height"],num_frames=p["frames"],
              num_inference_steps=p["steps"],generator=gen,callback_on_step_end=progress,
              guidance_scale={VACE:p.get("guidance",5.0),WAN22:5.0,"wan21":5.0,"ltx":3.0,"hunyuan":6.0}[key],output_type="pil")
    if key==VACE:
        opts.update(vace_conditions(p,root))
        if device=="cuda":opts["negative_prompt"]=p["negative_prompt"]
    if key=="ltx":opts["frame_rate"]=p["fps"]
    if key in ("ltx",WAN22) and p.get("image"):
        from PIL import Image,ImageOps
        path=root/p["image"]
        if not path.is_file() or path.is_symlink():raise ValueError("Invalid first frame")
        with Image.open(path) as image:
            opts["image"]=ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"),(p["width"],p["height"]),method=Image.Resampling.LANCZOS)
    stage("Encode prompt and sample")
    with torch.inference_mode():
        if stream_t5:opts.update(local_embeddings(pipe,folder,key,opts.pop("prompt"),p.get("negative_prompt","")))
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
    if key==VACE:
        row=job["weights"]["video_diffusers"]
        if (row.get("revision")!="db79b90c60bbb45ceec9e41b9d5a4df934538ac4" or
                row.get("exact_files") is not True or len(row.get("files",{}))!=28):
            raise ValueError("Wrong VACE snapshot")
    if key==WAN22:
        row=job["weights"]["video_diffusers"]
        digest=hashlib.sha256(json.dumps(row.get("files",{}),sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if (row.get("revision")!="b8fff7315c768468a5333511427288870b2e9635" or row.get("size")!=34201418400 or
            row.get("exact_files") is not True or digest!="20895017d2dadaafaab7ece2009bddae1cc7feea50d033be1f71c9b99a6873c5"):
            raise ValueError("Wrong Wan 2.2 TI2V snapshot")
    if repo!={WAN22:"wan-ai/wan2.2-ti2v-5b-diffusers",VACE:"wan-ai/wan2.1-vace-14b-diffusers","wan21":"wan-ai/wan2.1-t2v-1.3b-diffusers","ltx":"lightricks/ltx-video","hunyuan":"hunyuanvideo-community/hunyuanvideo"}[key]:raise ValueError("Wrong licensed model family")

def run(job):
    if not job.get("video_diffusers") or len(job.get("parts",[]))!=1 or set(job["weights"])!={"video_diffusers"}:
        raise ValueError("Invalid video job")
    p=job["parts"][0]
    if p.get("family")=="ltx25_distilled_22b":
        import ltx25_worker
        ltx25_worker.run(job,Path.cwd())
        with zipfile.ZipFile("result.zip","x",compression=zipfile.ZIP_STORED) as z:z.write("result.mp4","result0.mp4")
        return
    key=validate(p)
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
    packet=json.loads((root/"job.json").read_text())
    if "parts" in packet:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        import ltx25_worker
        ltx25_worker.run_local(packet,root,Path(sys.argv[2]))
    else:render(packet,Path(sys.argv[2]),"mps",root)
