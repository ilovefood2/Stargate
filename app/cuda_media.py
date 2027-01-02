"""Image and restoration adapters for Stargate's Colab workbench."""
from pathlib import Path
import math
import subprocess as sp
import sys

import cuda_weights as weights
import cuda_optim
from cuda_reuse import ImageSteps
from cuda_worker import stage
from cuda_workbench import solve,picture,video_frames


def locate(pipe,source,query,size):
    """Resolve an edit-region query with the pipeline's Qwen3-VL encoder."""
    import re
    from PIL import Image,ImageDraw,ImageFilter
    prompt="Find "+query+" in this picture. Return only a JSON bbox_2d [x0,y0,x1,y1] on a 0 to 1000 grid."
    messages=[{"role":"user","content":[{"type":"image","image":source.convert("RGB")},{"type":"text","text":prompt}]}]
    tokens=pipe.processor.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,
                                              return_dict=True,return_tensors="pt").to("cuda")
    reply=pipe.text_encoder.generate(**tokens,max_new_tokens=80,do_sample=False)
    text=pipe.processor.batch_decode(reply[:,tokens.input_ids.shape[-1]:],skip_special_tokens=True)[0]
    found=re.search(r"\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]",text)
    if not found:raise ValueError("Could not locate edit target")
    a,b,c,d=map(int,found.groups())
    if not (0<=a<c<=1000 and 0<=b<d<=1000):raise ValueError("Invalid edit region")
    w,h=size
    mask=Image.new("L",size)
    ImageDraw.Draw(mask).rectangle([a*w/1000,b*h/1000,c*w/1000,d*h/1000],fill=255)
    return mask.filter(ImageFilter.GaussianBlur(max(2,min(size)//96)))


def qwen(s,files):
    import torch,cuda_diagnostics as diagnostic
    diagnostic.mark("qwen_load")
    stage("Qwen pipeline load")
    from diffusers import QwenImage21Pipeline
    from PIL import Image
    opt=s["cuda"]
    pipe,dtype=cuda_optim.load_qwen(QwenImage21Pipeline,files["qwen"],opt,torch,stage)
    diagnostic.mark("qwen_conditioning")
    cache=ImageSteps(pipe,opt,stage)
    refs=[Image.open(x).convert("RGBA") for x in s["images"]]
    w,h=s["width"],s["height"]
    gen=torch.Generator(device="cuda").manual_seed(s["seed"])
    editing=s["image_engine"]=="edit"
    mask=locate(pipe,refs[0],s["auto_mask"],(w,h)) if s.get("auto_mask") else None
    strength=s.get("edit_strength",1.) if editing else 1-s.get("image_strength",0.)
    opts=dict(prompt=s["prompt"],image=refs if refs and editing else None,
              height=h,width=w,num_inference_steps=s["steps"],generator=gen,
              negative_prompt=s["negative_prompt"] if s["guidance"]>1 else None,
              true_cfg_scale=s["guidance"],use_kv_cache=opt["kv"],
              output_resolution=s.get("reference_resolution",1024),callback_on_step_end=cache.progress)
    if refs and strength<1:
        from diffusers.pipelines.qwenimage21.pipeline_qwenimage21 import calculate_shift
        from PIL import ImageOps
        src=ImageOps.fit(refs[0],(w,h))
        image=pipe.image_processor.preprocess(src,height=h,width=w).unsqueeze(2).to("cuda",dtype=dtype)
        x=pipe._encode_vae_image(image,gen)
        x=pipe._pack_latents(x,1,x.shape[1],x.shape[-2],x.shape[-1])
        noise=torch.randn(x.shape,device=x.device,dtype=x.dtype,generator=gen)
        n=opt["steps"]
        raw=[i/s["steps"] for i in range(n,0,-1)]
        cfg=pipe.scheduler.config
        mu=calculate_shift(x.shape[1],cfg.get("base_image_seq_len",256),cfg.get("max_image_seq_len",4096),
                           cfg.get("base_shift",.5),cfg.get("max_shift",1.15))
        pipe.scheduler.set_timesteps(sigmas=raw,device="cuda",mu=mu)
        opts.update(sigmas=raw,latents=torch.lerp(x,noise,float(pipe.scheduler.sigmas[0])),num_inference_steps=n)
    diagnostic.mark("qwen_sampling")
    stage("Qwen sampler execute")
    with cache.install():
        result=pipe(**opts).images[0].convert("RGBA")
    diagnostic.mark("qwen_output")
    if mask:result=Image.composite(result,refs[0].resize((w,h)),mask)
    result.save("result.png")


def still(s,files):
    import cuda_diagnostics as diagnostic
    diagnostic.mark("image")
    stage("image")
    if "qwen" in files:return qwen(s,files)
    import torch,comfy.model_management as mm
    from PIL import Image
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3ImageConditioning
    diagnostic.mark("h3_vae_load")
    stage("H3 image VAE load")
    v=weights.vae(files["video"])
    diagnostic.mark("h3_text_load")
    stage("H3 image text encoder load")
    clip=weights.text_encoder(files["clip"])
    diagnostic.mark("h3_conditioning")
    stage("H3 image conditioning")
    refs={str(i):picture(name) for i,name in enumerate(s["images"])}
    pos,z=MiniMaxH3ImageConditioning.execute(clip,s["prompt"],s["width"],s["height"],v,
                                             None if s.get("image_strength") else refs).result
    del clip
    mm.unload_all_models()
    levels=[1.,.967523694,.887548506,.75,.532773912,.232008874,0.]
    if s.get("image_strength"):
        diagnostic.mark("h3_source_encode")
        stage("H3 source VAE encode")
        start=s["image_strength"]
        levels=[start]+[n for n in levels if n<start]
        if len(levels)>7:levels.pop(1)
        import comfy.utils
        im=comfy.utils.common_upscale(refs["0"].movedim(-1,1),s["width"],s["height"],"lanczos","center")
        z["samples"]=v.encode(im.movedim(1,-1))
    diagnostic.mark("h3_model_load")
    stage("H3 image denoiser load")
    model=weights.diffusion(files["base"],opt=s["cuda"])
    out=solve(s,model,pos,z,torch.tensor(levels))
    del model
    diagnostic.mark("h3_vae_decode")
    stage("H3 image VAE decode")
    im=v.decode(out["samples"]).reshape(-1,s["height"],s["width"],3)[0]
    diagnostic.mark("h3_output")
    stage("H3 image output")
    Image.fromarray((im.float().clamp(0,1)*255).round().byte().cpu().numpy()).save("result.png")


def restore_chunk(s,x,model,vae,seed):
    import torch,comfy.utils,nodes
    if s["slot"]=="relay":
        from comfy_extras import nodes_wan
        pos,z=nodes_wan.RelayVSRConditioning.execute(model,x).result
        samples=solve(dict(mode="relay",seed=seed),model,pos,z,torch.tensor([1.,0.]))
        return nodes_wan.VSRDecode.execute(vae,samples,x,1.)[0]
    from comfy_extras import nodes_seedvr as sv
    resized=comfy.utils.common_upscale(x.movedim(-1,1),s["width"],s["height"],"lanczos","disabled").movedim(1,-1)
    prepared=sv.SeedVR2Preprocess.execute(resized)[0]
    latent=nodes.VAEEncode().encode(vae,prepared)[0]
    pos,neg=sv.SeedVR2Conditioning.execute(model,latent).result
    samples=nodes.common_ksampler(model,seed,1,1.,"euler","simple",pos,neg,latent)[0]
    raw=nodes.VAEDecode().decode(vae,samples)[0]
    return sv.SeedVR2PostProcessing.execute(raw,resized,"none")[0]


def scale(s,files):
    import torch,imageio_ffmpeg,cuda_diagnostics as diagnostic
    diagnostic.mark("upscale")
    from fractions import Fraction
    stage("upscale "+s["slot"])
    if s["slot"]=="swiftvr":
        from swiftvr import SwiftVRPipeline
        import os
        ffmpeg=Path("ffmpeg").resolve()
        ffmpeg.symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
        os.environ["PATH"]=str(ffmpeg.parent)+":"+os.environ.get("PATH","")
        dtype=torch.float16 if torch.cuda.get_device_capability(0)[0]<8 else torch.bfloat16
        pipe=SwiftVRPipeline.from_pretrained(files["swift"]).to("cuda",dtype=dtype,
                                                               attention_backend="sdpa",torch_compile=False)
        pipe.restore_video(s["source"],"swift.mp4",resolution=(s["width"],s["height"]),
                           fps=float(Fraction(s["fps"])),verbose=False)
        # Preserve the original rational frame rate exactly.
        sp.run([str(ffmpeg),"-v","error","-i","swift.mp4","-an","-vf",f"setpts=N/({s['fps']}*TB)",
                "-r",s["fps"],"-frames:v",str(s["frames"]),"-c:v","libx264","-crf","14","-pix_fmt","yuv420p","result.mp4"],check=True)
        return
    model=weights.diffusion(files["base"])
    vae=weights.vae(files["video"])
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin","-f","rawvideo","-pix_fmt","rgb24",
         "-s",f"{s['width']}x{s['height']}","-r",s["fps"],"-i","pipe:0","-an","-c:v","libx264","-crf","14",
         "-pix_fmt","yuv420p","result.mp4"]
    span=s.get("window",31)
    frames=[]
    count=0
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        def emit(batch,n):
            nonlocal count
            result=restore_chunk(s,torch.stack(batch),model,vae,s["seed"]+count)
            if tuple(result.shape[1:])!=(s["height"],s["width"],3) or len(result)<n:raise ValueError("upscale shape")
            for frame in result[:n]:
                proc.stdin.write((frame.cpu().float().clamp(0,1)*255).round().byte().numpy().tobytes())
                count+=1
            stage(f"upscale {count}/{s['frames']}")
        for frame in video_frames(s["source"],s["frames"]):
            frames.append(frame)
            if len(frames)==span:
                emit(frames,len(frames)-1)
                frames=frames[-1:]
        if frames:
            n=len(frames)
            if n==1:frames.append(frames[-1])
            emit(frames,n)
    if proc.returncode or count!=s["frames"]:raise ValueError("upscale length")
