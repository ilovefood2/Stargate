"""Execute reviewed Stargate windows in order in ONE Colab runtime."""
import contextlib
import gc
import os
from pathlib import Path
import zipfile

from cuda_worker import stage,encode,configure_h3_attention
import cuda_weights as weights
import cuda_optim
import cuda_reuse


def schedule(s):
    if s.get("sigmas"):return [float(n) for n in s["sigmas"].split(",")]
    if s.get("pika"):return [1.,.972973,.923077,.8,.571429,.333333,0.]
    if s["mode"]=="viggle":return [1.,.990476,.965243,.923077,.8,.631579,0.]
    n=s["steps"]
    return [12*(n-i)/(12*(n-i)+i) for i in range(n+1)]


def picture(name):
    import numpy as np,torch
    from PIL import Image
    if not name:return None
    with Image.open(name) as src:
        return torch.from_numpy(np.array(src.convert("RGB"))).float().div_(255)[None]


def video_frames(path,limit=None):
    import av,torch
    with av.open(path) as src:
        for i,f in enumerate(src.decode(video=0)):
            if limit and i>=limit:break
            yield torch.from_numpy(f.to_ndarray(format="rgb24")).float().div_(255)


def footage(path,n):
    import torch
    frames=list(video_frames(path,n))
    if not frames:raise ValueError("empty video")
    return torch.stack(frames)


def audio(path):
    if not path:return None
    import numpy as np,torch,av
    with av.open(path) as src:
        if not src.streams.audio:return None
        resampler=av.AudioResampler(format="fltp",layout="stereo",rate=32000)
        arrays=[x.to_ndarray() for f in src.decode(audio=0) for x in resampler.resample(f)]
        arrays.extend(x.to_ndarray() for x in resampler.resample(None))
    if not arrays:raise ValueError("empty audio")
    return dict(waveform=torch.from_numpy(np.concatenate(arrays,axis=-1))[None],sample_rate=32000)


def refmod(item):
    import torch
    import torch.nn.functional as F
    dtype={"F16":torch.float16,"BF16":torch.bfloat16,"F32":torch.float32}[item["dtype"]]
    x=torch.frombuffer(bytearray(Path(item["file"]).read_bytes()),dtype=dtype).view(item["shape"]).float()
    if not torch.isfinite(x).all():raise ValueError("invalid RefMod")
    strength=item["strength"]
    if item["kind"]=="audio":
        if strength!=1:
            a=x.flatten(1,2)
            smooth=F.interpolate(F.adaptive_avg_pool1d(a,max(1,a.size(-1)//8)),size=a.size(-1),mode="linear",align_corners=False)
            x=torch.lerp(smooth.view_as(x),x,strength)
        return dict(kind="audio",audio_latent=x,ref_audio_t=x.shape[-1])
    _,_,t,h,w=x.shape
    if strength!=1:
        small=F.adaptive_avg_pool3d(x,(t,max(1,h//8),max(1,w//8)))
        x=torch.lerp(F.interpolate(small,(t,h,w),mode="trilinear",align_corners=False),x,strength)
    block=dict(kind=item["kind"],latent=x,latent_h=h,latent_w=w)
    if item["kind"]=="video":block.update(latent_t=t,audio_latent=None,ref_audio_t=0)
    return block


def hold_audio(z,track,vae):
    import torch
    from comfy.nested_tensor import NestedTensor
    v,a=z["samples"].unbind()
    frames=a.shape[-1]
    wav=track["waveform"][...,:frames*800]
    wav=torch.nn.functional.pad(wav,(0,frames*800-wav.size(-1)))
    clean=vae.encode(wav.movedim(1,-1))[...,:frames]
    if clean.shape!=a.shape:raise ValueError("forced audio length")
    z.update(samples=NestedTensor((v,clean)),noise_mask=NestedTensor((torch.ones_like(v),torch.zeros_like(clean))))


def condition(s,clip,v,a,previous):
    import torch,node_helpers
    from comfy_extras import nodes_minimax_h3 as h3
    w,h,n=s["width"],s["height"],s["frames"]
    images=[picture(x) for x in s["images"]]
    if s["mode"]=="viggle":
        import sg_viggle as vg
        guide=footage(s["source"],n)
        if len(guide)<n:guide=torch.cat((guide,guide[-1:].expand(n-len(guide),-1,-1,-1)))
        refs=images+[None]*3
        return vg.RemakeConditioning().run(clip,v,a,guide,s["prompt"],refs[0],s["pins"],n,
                   s["short_edge"],audio(s.get("forced")),*refs[1:4])
    if s["mode"]=="ref2v":
        videos={f"ref_video_{i}":footage(movie,n) for i,(movie,_) in enumerate(s["videos"])}
        bound={f"ref_video_audio_{i}":audio(track) for i,(_,track) in enumerate(s["videos"]) if track}
        sounds={str(i):audio(p) for i,p in enumerate(s["sounds"])}
        pos,z=h3.MiniMaxH3ReferenceToVideo.execute(clip,s["prompt"],w,h,n,"max" if s["full_ref"] else "match",
                  v,a,{str(i):im for i,im in enumerate(images)},videos,bound,sounds).result
        refs=[r for i,r in enumerate(pos[0][1].get("minimax_refs",[]),1)
              if i not in s.get("prompt_only_images",[])]
        refs.extend(refmod(r) for r in s["refmods"])
        pos=node_helpers.conditioning_set_values(pos,{"minimax_refs":refs})
    else:
        pos,z=h3.MiniMaxH3ImageToVideo.execute(clip,v,s["prompt"],w,h,n,picture(s.get("first")),picture(s.get("last"))).result
    for index,name in s["guides"]:
        pos=h3.MiniMaxH3AddGuide.execute(pos,z,index,vae=v,image=picture(name))[0]
    if s.get("tail"):
        pos=h3.MiniMaxH3AddGuide.execute(pos,z,0,vae=v,audio_vae=a,image=footage(s["tail"],s["overlap"]),
                                         audio=audio(s["tail"]))[0]
    if previous is not None:
        overlap=s["overlap"]
        if not overlap:raise ValueError("missing overlap")
        pv,pa=previous
        length=h3.video_latent_t(overlap)
        keyframes=list(pos[0][1].get("minimax_keyframes",[]))
        anchor=dict(resolved_frame_index=0,latent=pv[:,:,-length:])
        if not s.get("forced"):anchor["audio_latent"]=pa[..., -round(overlap*40/24):]
        keyframes.append(anchor)
        pos=node_helpers.conditioning_set_values(pos,{"minimax_keyframes":keyframes})
    if s.get("forced"):hold_audio(z,audio(s["forced"]),a)
    return pos,z


def viggle(model):
    import sg_viggle as vg
    from comfy_extras.nodes_context_windows import MiniMaxH3ContextWindowsNode
    from comfy.context_windows import IndexListCallbacks
    m=MiniMaxH3ContextWindowsNode.execute(vg.RemakeKeyframeUntil().run(model,.9)[0],124,39,"pyramid",True,False)[0]
    handler=m.model_options["context_handler"]
    # Keep the first video reference on the same timeline as the target.
    def slice_ref(key,condition,window,x,device,new_item):
        if key!="minimax_payload":return None
        updated=m.model.resize_cond_for_context_window(key,condition,window,x,device,retain_index_list=handler.cond_retain_index_list)
        current=updated if updated is not None else condition
        payload=dict(current.cond)
        refs=list(payload.get("refs") or [])
        indices=list(window.index_list)
        if not refs or refs[0]["latent"].shape[2]!=window.total_frames:return updated
        refs[0]=dict(refs[0],latent=refs[0]["latent"][:,:,indices],latent_t=len(indices))
        payload.pop("layout",None)
        payload["refs"]=refs
        payload["cond_video_latents"]=[b["latent"] for b in [*(payload.get("keyframes") or []),*refs] if "latent" in b]
        return current._copy_with(payload)
    handler.callbacks.setdefault("callbacks",{}).setdefault(IndexListCallbacks.RESIZE_COND_ITEM,{})["stargate"]=[slice_ref]
    return m


def network(s,files):
    import torch,comfy.sd,comfy.utils,folder_paths
    from comfy_extras import nodes_minimax_h3 as h3,nodes_custom_sampler as sam
    model=weights.diffusion(files["base"],s.get("flash"),s.get("cuda"))
    if s.get("flash"):
        from sg_flash.loader_nodes import step_sigmas
        return model,step_sigmas(s["steps"])
    shift=s.get("audio_shift",12. if s["mode"]!="ref2v" and "adapter" in files else 3.)
    model=h3.MiniMaxH3SigmaShift.execute(model,12.,shift)[0]
    if s.get("pi"):
        from piflow.lakonlab_loaders import LakonLabAdapterLoader
        from piflow.piflow_scheduler import PiFlowScheduler
        f=Path(files["adapter"])
        folder_paths.folder_names_and_paths["loras"]=([str(f.parent)],{".safetensors"})
        model=LakonLabAdapterLoader().load_adapter(model,f.name,s["strength"])[0]
        sigmas=PiFlowScheduler().get_sigmas(model,s["steps"],0.,1.,.5)[0]
    elif s.get("sampler") not in ("euler","lcm"):
        sigmas=sam.BasicScheduler.execute(model,"simple",s["steps"],1.)[0]
    else:sigmas=torch.tensor(schedule(s))
    if s.get("sigmas"):sigmas=torch.tensor(schedule(s))
    layers=[("extra%d"%i,value) for i,value in enumerate(s.get("extras",[]))]
    if "adapter" in files and not s.get("pi"):layers.insert(0,("adapter",s["strength"]))
    if "viggle" in files:layers.insert(0,("viggle",1.))
    for key,strength in layers:
        sd=comfy.utils.load_torch_file(files[key],safe_load=True)
        load=comfy.sd.load_bypass_lora_for_models if key=="viggle" or files["base"].endswith(".safetensors") else comfy.sd.load_lora_for_models
        model=load(model,None,sd,strength,0.)[0]
    if s["mode"]=="viggle":model=viggle(model)
    if "control" in s:
        from comfy_extras.nodes_model_patch import ModelPatchLoader
        f=Path(files["control"])
        folder_paths.folder_names_and_paths["model_patches"]=([str(f.parent)],{".safetensors"})
        patch=ModelPatchLoader().load_model_patch(f.name)[0]
        c=s["control"]
        def media(k):
            if k not in c:return None
            return picture(c[k]) if c[k].endswith(".png") else footage(c[k],s["frames"])
        mask,hint=media("mask"),media("hint")
        if c["edges"]:
            from comfy_extras.nodes_canny import Canny
            hint=Canny.execute(hint,.4,.8)[0]
        model=h3.MiniMaxH3FunControlNetApply.execute(model,patch,weights.vae(files["video"]),
                c["strength"],c["start"],c["end"],control_video=hint,
                mask=mask.mean(-1) if mask is not None else None,source_video=media("source"))[0]
    return model,sigmas


def progress(step,total,preview=None,**_):
    stage(f"step {step}/{total}")


def preview_callback(original,z):
    # Joint H3 latents can arrive flattened. Send only a small JPEG of
    # the video plane, not intermediate model tensors.
    import io,base64
    import comfy.utils
    import latent_preview
    from comfy.latent_formats import MiniMaxH3Video
    fmt=MiniMaxH3Video()
    decoder=latent_preview.Latent2RGBPreviewer(fmt.latent_rgb_factors,fmt.latent_rgb_factors_bias)
    shapes=[v.shape for v in z["samples"].unbind()]
    def make(model,steps,x0_output_dict=None):
        inner=original(model,steps,x0_output_dict)
        def callback(n,x0,x,total):
            inner(n,x0,x,total)
            try:
                video=x0.unbind()[0] if x0.is_nested else comfy.utils.unpack_latents(x0,shapes)[0]
                img=decoder.decode_latent_to_preview(video)
                img.thumbnail((256,256))
                out=io.BytesIO()
                img.convert("RGB").save(out,"JPEG",quality=78)
                print("SG_PREVIEW "+base64.b64encode(out.getvalue()).decode(),flush=True)
            except (TypeError,IndexError,AttributeError,ValueError,RuntimeError):
                stage("preview unavailable")
        return callback
    return make


def solve(s,model,pos,z,sigmas,neg=None):
    import torch,cuda_diagnostics as diagnostic
    h3=s["mode"] in ("image","flf2v","t2v","i2v","ref2v","viggle")
    if h3:
        diagnostic.mark("h3_sampler_prepare")
        configure_h3_attention(model,torch)
    from comfy_extras import nodes_custom_sampler as sam
    if s["mode"]=="viggle":
        import sg_viggle
        noise=sg_viggle.RemakeNoise().run(pos,s["seed"])[0]
    else:noise=sam.RandomNoise.execute(s["seed"])[0]
    guider=sam.CFGGuider.execute(model,pos,neg,s["cfg"])[0] if neg else sam.BasicGuider.execute(model,pos)[0]
    with contextlib.ExitStack() as hooks:
        opt=s.get("cuda",{})
        hooks.enter_context(cuda_optim.precision(model,opt,stage))
        if opt.get("reuse"):
            hooks.enter_context(cuda_reuse.h3_sampling(model.model.diffusion_model,opt["reuse"],sigmas,stage))
        if s.get("live_preview"):
            import latent_preview
            original=latent_preview.prepare_callback
            hooks.callback(setattr,latent_preview,"prepare_callback",original)
            latent_preview.prepare_callback=preview_callback(original,z)
        for mode,values in s.get("offsets",{}).items():
            target=getattr(model.model.diffusion_model,{"pre":"condition_proj","post":"token_refiner"}[mode])
            def steer(layer,inputs,output,offset=torch.tensor(values)):return output+offset.to(output)
            hooks.callback(target.register_forward_hook(steer).remove)
        if h3:
            diagnostic.mark("h3_sampling")
            stage("H3 sampler execute")
        return sam.SamplerCustomAdvanced.execute(noise,guider,sam.KSamplerSelect.execute(s.get("sampler","euler"))[0],sigmas,z)[0]


def video(s,files,previous,pool):
    import torch,comfy.model_management as mm,nodes,folder_paths
    from comfy_extras import nodes_minimax_h3 as h3
    import cuda_diagnostics as diagnostic
    diagnostic.mark("h3_text_load")
    stage("conditioning")
    clip=pool.get("clip",weights.text_encoder,files["clip"])
    diagnostic.mark("h3_vae_load")
    v=pool.get("video-vae",weights.vae,files["video"])
    a=pool.get("audio-vae",weights.vae,files["audio"])
    diagnostic.mark("h3_conditioning")
    pos,z=condition(s,clip,v,a,previous)
    if s.get("magi_input"):
        from comfy.nested_tensor import NestedTensor
        stage("MAGI-2 to H3 video encoding")
        x,y=z["samples"].unbind()
        source=v.encode(footage(s["magi_input"],s["frames"]))
        if source.shape!=x.shape or not torch.isfinite(source).all():raise ValueError("H3 source shape")
        z["samples"]=NestedTensor((source.to(x),y))
        z["noise_mask"]=NestedTensor((torch.ones_like(x),torch.zeros_like(y)))
    neg=None
    if s.get("cfg",1)>1:
        neg=clip.encode_from_tokens_scheduled(clip.tokenize(s.get("negative_prompt") or " "))
        for entry in neg:
            for key in ("minimax_refs","minimax_keyframes"):
                if key in pos[0][1]:entry[1][key]=pos[0][1][key]
    del clip
    pool.release_if_needed(mm)
    stage("sampling")
    # All windows of this job share the pinned weights and sampler. Each
    # condition, noise generator and step cache is constructed per window.
    diagnostic.mark("h3_model_load")
    model,sigmas=pool.get("denoiser",network,s,files)
    if s.get("magi_input"):
        if not .10<=s["magi_refine"]<=.35:raise ValueError("H3 strength")
        sigmas=torch.linspace(s["magi_refine"],0,s["steps"]+1)
    samples=solve(s,model,pos,z,sigmas,neg)
    if s.get("refine"):
        diagnostic.mark("h3_refine")
        from comfy_extras.nodes_hunyuan import LatentUpscaleModelLoader
        from comfy.nested_tensor import NestedTensor
        stage("refine")
        p=Path(files["refine"])
        folder_paths.folder_names_and_paths["latent_upscale_models"]=([str(p.parent)],{".safetensors"})
        up=LatentUpscaleModelLoader.execute(p.name)[0]
        r=s["refine"]
        enlarged=h3.MiniMaxH3LatentUpscaleWithModel.execute(up,samples,r["width"],r["height"])[0]
        x,y=enlarged["samples"].unbind()
        enlarged["noise_mask"]=NestedTensor((torch.ones_like(x),torch.zeros_like(y)))
        samples=solve(s,model,pos,enlarged,torch.linspace(r["strength"],0,5),neg)
    del model
    pool.release_if_needed(mm)
    diagnostic.mark("h3_vae_decode")
    stage("decoding")
    x,y=samples["samples"].unbind()
    if s.get("pi")==2:
        from piflow.lakonlab_loaders import DWDDecode
        frames=DWDDecode().decode(samples)[0]
    else:frames=nodes.VAEDecode().decode(v,samples)[0]
    if len(frames)!=s["frames"]:raise ValueError("video length mismatch")
    sound=a.decode(y).movedim(-1,1).float().cpu()
    sound=sound/(sound.std(dim=(1,2),keepdim=True)*5).clamp(min=1.)
    rate=samples.get("sample_rate",getattr(a,"audio_sample_rate_output",getattr(a,"audio_sample_rate",44100)))
    diagnostic.mark("h3_output")
    encode(frames,sound,rate)
    Path("sound.wav").unlink()
    return x[:,:,-17:].cpu().clone(),y[...,-94:].cpu().clone()


def run(job):
    files=weights.setup(job)
    import torch,cuda_media,time,cuda_diagnostics as diagnostic
    diagnostic.mark("startup")
    opt=job["parts"][0]["cuda"]
    cuda_optim.configure(opt,torch,stage)
    pool=cuda_optim.WindowModels(job,torch,stage)
    if "qwen" not in files and "swift" not in files:
        from comfy.cli_args import args
        args.disable_metadata=True
        if opt.get("mode")!="original":
            args.use_pytorch_cross_attention=True
            args.disable_xformers=True
        import comfy.sd,comfy.utils,nodes
        comfy.utils.set_progress_bar_global_hook(progress)
    previous=None
    with torch.inference_mode(),zipfile.ZipFile("result.zip","x",allowZip64=True) as result:
        for i,s in enumerate(job["parts"]):
            stage(f"window {i+1}/{len(job['parts'])}")
            torch.cuda.reset_peak_memory_stats()
            started=time.monotonic()
            if s["mode"]=="image":
                cuda_media.still(s,files)
                output=Path("result.png")
            else:
                if s["mode"] in ("viggle_2x","metal_scale"):cuda_media.scale(s,files)
                else:previous=video(s,files,previous,pool)
                output=Path("result.mp4")
            torch.cuda.synchronize()
            stage(f"CUDA window {i+1} {time.monotonic()-started:.2f}s peak {torch.cuda.max_memory_allocated()/1024**3:.2f}GiB")
            result.write(output,f"result{i}"+output.suffix)
            output.unlink()
            if not pool.enabled:
                gc.collect()
                torch.cuda.empty_cache()
