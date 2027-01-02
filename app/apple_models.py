from pathlib import Path
import sys,os,importlib,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pipeline import RUNTIME as R
sys.path[:0]=[str(R/d) for d in ['core','libs']]
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTORCH_ENABLE_MPS_FALLBACK='1')
os.environ.update(TORCHINDUCTOR_COMPILE_THREADS='1',TORCHDYNAMO_DISABLE='1')
from pipeline import probe,require
import gc,subprocess as sp,math,wave
from PIL import Image,ImageOps
import torch,numpy as np
from comfy.cli_args import args
args.cpu=not torch.backends.mps.is_available()
args.disable_metadata=True
torch.set_num_threads(6)
if not args.cpu:
    cap=min(0.45,(12<<30)/torch.mps.recommended_max_memory())
    torch.mps.set_per_process_memory_fraction(cap)
    print(f"GUARD MPS cap={cap*torch.mps.recommended_max_memory()/(1<<30):.2f}GiB")
args.disable_pinned_memory=True
args.disable_smart_memory=True
args.use_pytorch_cross_attention=True
import enum
import av.video.reformatter as avrf
if not hasattr(avrf,'ColorPrimaries'):
    avrf.ColorPrimaries=enum.IntEnum('ColorPrimaries',{'BT2020':9,'BT709':1})
if not hasattr(avrf,'ColorTrc'):
    avrf.ColorTrc=enum.IntEnum('ColorTrc',{'BT709':1,'SMPTE2084':16,'ARIB_STD_B67':18,'IEC61966_2_1':13})

import comfy.sd,comfy.samplers,comfy.sample,comfy.model_management as mm,comfy.utils
import nodes
from comfy_extras import nodes_custom_sampler as sample, nodes_wan as wan, nodes_minimax_h3 as h3
def trim_if_requested():
    if args.cpu or __name__!="__main__":return
    flag=Path(sys.argv[1]).with_name(".trim-mps")
    if not flag.exists():return
    try:flag.unlink()
    except OSError:return
    # Only release idle allocator blocks, never tensors needed for generation.
    try:
        gc.collect()
        before=torch.mps.driver_allocated_memory()
        torch.mps.empty_cache()
        freed=max(0,before-torch.mps.driver_allocated_memory())
        print(f"MPS 缓存回收 {freed/(1<<20):.1f} MiB",flush=True)
    except RuntimeError as exc:
        print("MPS 缓存暂未回收",exc,flush=True)
def progress(v,total,*args,**kwargs):
    trim_if_requested()
    stage="图片采样" if sys.argv[3:4]==["ideogram"] else "torch"
    print(f'PROGRESS {stage} {v}/{total}',flush=True)
comfy.utils.set_progress_bar_global_hook(progress)
print('Apple backend',mm.get_torch_device(),flush=True)
def vae(p,part=None):
    state,meta=comfy.utils.load_torch_file(str(p),safe_load=True,return_metadata=True)
    # The H3 checkpoint includes independent encoder and decoder networks.
    # Avoid constructing 4.5 GiB of decoder weights while computing references.
    if part and 'encoder.down.5.block.0.nin_shortcut.weight' in state:
        keep=('encoder.','quant_conv.') if part=='encode' else ('decoder.','post_quant_conv.')
        state={k:t for k,t in state.items() if k.startswith(keep) or k in ('latents_mean','latents_std')}
        print(f"GUARD VAE {part} weights={sum(t.numel()*t.element_size() for t in state.values())/(1<<30):.2f}GiB")
    model=comfy.sd.VAE(sd=state,metadata=meta)
    model.throw_exception_if_invalid()
    return model
def getmodel(p):
    return comfy.sd.load_diffusion_model(str(p),model_options={},disable_dynamic=True)
def solve(model,pos,latent,noise,method,sigmas,negative=None,cfg=1.):
    guider=(sample.CFGGuider.execute(model,pos,negative,cfg)[0] if negative is not None
            else sample.BasicGuider.execute(model,pos)[0])
    sampler=sample.KSamplerSelect.execute(method)[0]
    return sample.SamplerCustomAdvanced.execute(noise,guider,sampler,sigmas,latent)[0]
def relay(image, model, decoder,seed):
    cond,blank=wan.RelayVSRConditioning.execute(model,image).result
    noise=sample.RandomNoise.execute(seed)[0]
    result=solve(model,cond,blank,noise,'euler',torch.tensor([1.,0.]))
    return wan.VSRDecode.execute(decoder,result,image,1.)[0]
def plain_gguf(path,encoder=False):
    # H3 native files keep the original tensor keys, including vision weights.
    loader=importlib.import_module('custom_nodes.ComfyUI-GGUF.loader')
    import gguf, warnings
    reader=gguf.GGUFReader(str(path))
    if encoder:
        names={t.name for t in reader.tensors}
        if not {'model.layers.49.self_attn.q_proj.weight','visual.patch_embed.proj.weight'}<=names:
            return None
    out={}
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",message="The given NumPy array is not writable")
        for t in reader.tensors:
            shape=torch.Size(tuple(int(x) for x in reversed(t.shape)))
            data=torch.from_numpy(t.data)
            kind=t.tensor_type.name
            if kind=='BF16': val=data.view(torch.bfloat16).reshape(shape)
            elif kind in ('F32','F16'): val=data.reshape(shape)
            else: val=loader.GGMLTensor(data,tensor_type=t.tensor_type,tensor_shape=shape)
            if t.name=='visual.patch_embed.proj.weight':
                if kind not in ('F16','BF16','F32'):val=loader.dequantize_tensor(val,dtype=torch.float16)
                val=val.reshape(1152,3,2,16,16)
            out[t.name]=val
    return out
def loadclip(p):
    if p.suffix.lower()!='.gguf':
        return comfy.sd.load_clip(ckpt_paths=[str(p)],clip_type=comfy.sd.CLIPType.MINIMAX,disable_dynamic=True)
    mod=importlib.import_module('custom_nodes.ComfyUI-GGUF.nodes')
    original=mod.gguf_clip_loader
    def adapted(path,dynamic=False):
        # The selected filename is arbitrary. Use the tensor layout to pick the loader.
        sd=plain_gguf(path,encoder=True)
        return sd if sd is not None else original(path,dynamic=dynamic)
    mod.gguf_clip_loader=adapted
    try:return mod._load_gguf_clip([str(p)],comfy.sd.CLIPType.MINIMAX,disable_dynamic=True)
    finally:mod.gguf_clip_loader=original
def vig_model(p,weights):
    from comfy_extras.nodes_context_windows import MiniMaxH3ContextWindowsNode
    from comfy.weight_adapter import bypass
    vg=importlib.import_module('custom_nodes.ComfyUI-Viggle-Remake').NODE_CLASS_MAPPINGS
    model=getmodel(p)
    # Stage individual CPU tensors before handing them to Metal. Direct MPS
    # transfers from the large file mapping can retain the mapped pages.
    orig_cast=mm.cast_to
    def stage_cast(weight,dtype=None,device=None,non_blocking=False,copy=False,stream=None,r=None):
        if device is not None and torch.device(device).type=='mps' and weight.device.type=='cpu':
            weight=weight.clone()
        return orig_cast(weight,dtype=dtype,device=device,non_blocking=non_blocking,copy=copy,stream=stream,r=r)
    if not args.cpu:mm.cast_to=stage_cast
    print('STAGE Viggle Remake · 加载替换权重')
    base=bypass.BypassForwardHook
    class StreamAdapter(base):
        """Keep each read-only adapter mapped until its own projection runs."""
        def _move_adapter_weights_to_device(self,device,dtype=None):
            if device.type!='mps' or not hasattr(self.adapter,'weights'):
                return super()._move_adapter_weights_to_device(device,dtype)
            self.stream=True
        def _bypass_forward(self,x,*a,**kw):
            if not getattr(self,'stream',False):
                return super()._bypass_forward(x,*a,**kw)
            source=self.adapter.weights
            try:
                self.adapter.weights=tuple(v.clone() if isinstance(v,torch.Tensor) else v for v in source)
                super()._move_adapter_weights_to_device(x.device,x.dtype)
                return super()._bypass_forward(x,*a,**kw)
            finally:self.adapter.weights=source
    bypass.BypassForwardHook=StreamAdapter
    try:
        model=comfy.sd.load_bypass_lora_for_models(model,None,comfy.utils.load_torch_file(str(weights),safe_load=True),1.,0.)[0]
    finally:bypass.BypassForwardHook=base
    print('STAGE Viggle Remake · 转换为逐层加载')
    model=vg['RemakeKeyframeUntil']().run(model,0.9)[0]
    model=MiniMaxH3ContextWindowsNode.execute(model,124,39,'pyramid',True,False)[0]
    model=vg['ViggleRemakeSliceSourceByWindow']().run(model)[0]
    if not args.cpu:
        blocks=model.model.diffusion_model.blocks
        def barrier(module,inputs,out):
            torch.mps.synchronize()
            trim_if_requested()
            if torch.mps.driver_allocated_memory()>6*(1<<30):torch.mps.empty_cache()
            if module is blocks[3] or module is blocks[-1]:
                print(f"GUARD blocks {4 if module is blocks[3] else len(blocks)} MPS driver={torch.mps.driver_allocated_memory()/(1<<30):.2f}GiB")
        for i,block in enumerate(blocks):
            if i%4==3 or i==len(blocks)-1:block.register_forward_hook(barrier)
        print(f'STAGE Viggle Remake · {len(blocks)} blocks · MPS')
    return model,vg

def image(path):
    if not path:return None
    with Image.open(path) as im:
        require(im.width*im.height<=60_000_000,"图片过大")
        im=ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((2048,2048))
        return torch.from_numpy(np.array(im)).float().div_(255)[None]

def raw(path,fmt):
    return ['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(path),*fmt,'pipe:1']

def sound(path,seconds):
    if not path or not probe(path)[2]:return None
    b=sp.check_output(raw(path,['-vn','-t',str(seconds),'-ac','2','-ar','48000','-f','f32le']))
    return dict(waveform=torch.from_numpy(np.frombuffer(b,'<f4').copy().reshape(-1,2).T)[None],sample_rate=48000)

def read_frames(path,limit,w,h,crop=False):
    scale=f"scale={w}:{h}"
    if crop:scale+=f":force_original_aspect_ratio=increase,crop={w}:{h}"
    command=raw(path,['-an','-vf',f'fps=24,{scale}','-frames:v',str(limit),'-pix_fmt','rgb24','-f','rawvideo'])
    with sp.Popen(command,stdout=sp.PIPE) as proc:
        try:
            while True:
                b=proc.stdout.read(w*h*3)
                if not b:break
                require(len(b)==w*h*3,'视频解码不完整')
                yield torch.from_numpy(np.frombuffer(b,np.uint8).copy().reshape(h,w,3))
        finally:
            if proc.poll() is None and not proc.stdout.closed:proc.stdout.close()
        require(proc.wait()==0,'视频解码失败')

def footage(path,limit,short=0):
    vid,d,_=probe(path)
    w,h=vid['width'],vid['height']
    if short:
        long=short*16//9//32*32
        if min(w,h)!=short or h%32 or w%32:
            w,h=(long,short) if w>=h else (short,long)
    else:
        r=min(1,1280/max(w,h))
        w,h=max(32,round(w*r)),max(32,round(h*r))
    require(limit*w*h<=850_000_000,"该视频过大，请先缩短时长或降低分辨率")
    data=torch.empty((limit,h,w,3),dtype=torch.float32)
    n=0
    for frame in read_frames(path,limit,w,h,bool(short)):
        data[n].copy_(frame).div_(255)
        n+=1
    require(n>=5,'源视频过短')
    return data[:n]

def encode(dest,blocks,audio=None,relay_size=None):
    proc=None
    n=0
    try:
        for frames in blocks:
            if not len(frames):continue
            if proc is None:
                h,w=frames.shape[1:3]
                cmd=['ffmpeg','-v','error','-n','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','24','-i','pipe:0']
                video_path=dest/('picture.mp4' if audio else 'native.mp4')
                if relay_size and relay_size!=[w,h]:
                    from pipeline import relay_video_args
                    cmd+=relay_video_args(relay_size)
                    w,h=relay_size
                    print(f'STAGE RelayVSR · 导出 {w} × {h}',flush=True)
                else:cmd+=['-c:v','libx264','-preset','fast','-crf','15','-pix_fmt','yuv420p']
                cmd+=['-movflags','+faststart',str(video_path)]
                proc=sp.Popen(cmd,stdin=sp.PIPE)
            for f in frames:
                if f.dtype==torch.uint8:
                    proc.stdin.write(f.numpy().tobytes())
                    n+=1
                    continue
                require(bool(torch.isfinite(f).all()),'模型输出非有限值')
                proc.stdin.write((f.detach().cpu().float().clamp(0,1)*255).round().byte().numpy().tobytes())
                n+=1
    finally:
        if proc:
            try:proc.stdin.close()
            finally:proc.wait()
    require(n and proc.returncode==0,'视频编码失败')
    if audio:
        sp.run(['ffmpeg','-v','error','-nostdin','-n','-i',str(video_path),'-i',str(audio),'-map','0:v:0','-map','1:a:0','-c:v','copy','-af','asetpts=PTS-STARTPTS,apad','-c:a','aac','-b:a','256k','-t',str(n/24),'-movflags','+faststart',str(dest/'native.mp4')],check=True)
        duration=float(sp.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=duration','-of','csv=p=0',str(dest/'native.mp4')]))
        require(abs(duration-n/24)<.04,'音轨时长与视频不符')
    info,dur,has=probe(dest/'native.mp4')
    require(int(info['nb_frames'])==n and info['width']==w and info['height']==h,'输出校验失败')
    if audio:require(has,'音轨校验失败')
    print(f'STAGE 媒体检查通过 · {w}×{h} · {n} 帧 · 音轨 {has}')

def upscale(s,dest):
    from pipeline import relay_probe
    import relay_local as local
    info,seconds,a=relay_probe(s['source'])
    w,h=info['width'],info['height']
    total=max(1,round(seconds*24))
    size=s.get("relay_size",[w*2,h*2])
    # The eager kernel's score budget is per head. Keep every attention
    # mask small even when the source is already 1080p or larger.
    if not args.cpu:
        from comfy_kitchen.backends.eager import na
        na.NA_SCORE_BUDGET=min(na.NA_SCORE_BUDGET,1<<19)
    print(f'STAGE RelayVSR · 检查分段 · {total} 帧',flush=True)
    model=decoder=None
    limit=288
    def trim():
        gc.collect()
        if not args.cpu:
            torch.mps.synchronize()
            torch.mps.empty_cache()
    def render_part(batch,count,offset,tmp,cache):
        nonlocal limit,model,decoder
        if model is None:
            print('STAGE RelayVSR · 载入原版模型及 Flash 解码器',flush=True)
            model=getmodel(s['relay'])
            decoder=vae(s['decoder'])
        def infer(frames,x,y,end_x,end_y,keep):
            tile=torch.stack([f[y:end_y,x:end_x] for f in frames]).float().div_(255)
            result=relay(tile,model,decoder,s['seed']+offset)
            require(tuple(result.shape)==(len(frames),2*(end_y-y),2*(end_x-x),3),'RelayVSR 返回尺寸不符合 2×')
            pixels=result[:keep].detach().cpu().float()
            require(torch.isfinite(pixels).all().item(),'超分输出非有限值')
            return pixels.clamp_(0,1).mul_(255).round_().byte().numpy()
        def report(i,tiles):
            if i:trim()
            def status(v,steps,*unused,**kw):
                trim_if_requested()
                if steps==1 and v:return
                if v in (0,1,steps) or v%5==0:
                    # Start on a clean line after tqdm's carriage return.
                    label=f"第 {offset//local.SPAN+1} 段 · 块 {i+1}/{tiles}"
                    fraction=0
                    if steps>1:
                        decode=steps==len(batch)
                        label+=f" · {'解码' if decode else '推理'} {v}/{steps}"
                        fraction=(0.1+0.9*v/steps) if decode else 0.1*v/steps
                    progress=min(9999,int(10000*(offset+count*(i+fraction)/tiles)/total))
                    print(f'\nPROGRESS RelayVSR · {label} {progress}/10000',flush=True)
            comfy.utils.set_progress_bar_global_hook(status)
            status(0,1)
        while True:
            try:
                pixels=local.render_tiles(batch,count,infer,report,limit,cache)
                break
            except RuntimeError as exc:
                if args.cpu or limit<=192 or "out of memory" not in str(exc).lower():raise
                cache.clear()
                limit=224 if limit>224 else 192
                print(f'STAGE RelayVSR · 内存不足，当前段改用 {limit}px 分块重试',flush=True)
            trim()
        trim()
        # Stream uint8 frames rather than expanding the whole UHD window to float.
        encode(tmp,(torch.from_numpy(frame[None]) for frame in pixels),relay_size=size)
    frames=read_frames(s['source'],total+2,w,h)
    local.run(s,dest,frames,total,size,a,render_part)

def free():
    mm.unload_all_models()
    gc.collect()
    mm.soft_empty_cache()

class OnePassText:
    """Release the GGUF encoder after its single scheduled prompt pass."""
    def __init__(self,path):
        self.clip=loadclip(Path(path))
    def tokenize(self,*args,**kwargs):
        return self.clip.tokenize(*args,**kwargs)
    def encode_from_tokens_scheduled(self,*args,**kwargs):
        print("STAGE Viggle · 文本编码")
        result=self.clip.encode_from_tokens_scheduled(*args,**kwargs)
        self.clip=None
        free()
        print("STAGE Viggle · 已释放文本编码器")
        return result

class LazyEncoder:
    def __init__(self,path,label,previous=None):
        self.path,self.label,self.previous=path,label,previous
        self.model=None
    def encode(self,x):
        if self.model is None:
            if self.previous is not None:
                self.previous.model=None
                free()
            print("STAGE Viggle · "+self.label)
            self.model=vae(self.path,'encode')
        return self.model.encode(x)

def prepare_vig(s):
    path=s['source']
    dur=probe(path)[1]
    require(s.get('diagnostic') or dur>=90/24,'Viggle 源视频至少 90 帧（24 fps）')
    frames=min(991,round(dur*24))
    x=footage(path,frames,s['short_edge'])
    n=len(x)
    nf=5+17*math.ceil((n-5)/17)
    if n<nf:x=torch.cat((x,x[-1:].expand(nf-n,-1,-1,-1)))
    print(f'STAGE Viggle Remake · {n} 帧 · {nf} 帧窗口输入')
    vg=importlib.import_module('custom_nodes.ComfyUI-Viggle-Remake').NODE_CLASS_MAPPINGS
    pics=[image(i) for i in s['images']]+[None]*3
    clip=OnePassText(s['clip'])
    v=LazyEncoder(s['vae'],'视频及参考图编码')
    a=LazyEncoder(s['audio_vae'],'音频编码',v)
    pos,latent=vg['RemakeConditioning']().run(clip,v,a,x,s['prompt'],pics[0],s.get("swap",{}).get("pins",""),nf,s['short_edge'],sound(path,n/24),*pics[1:4])
    return pos,latent,n

def prepare_h3(s):
    print("STAGE 加载文本编码器")
    clip=loadclip(Path(s['clip']))
    pos,z=condition_h3(s,clip)
    if s.get("magi_refine"):
        from comfy.nested_tensor import NestedTensor
        x,y=z["samples"].unbind()
        frames=list(read_frames(s["source_movie"],s["frames"],s["width"],s["height"],crop=True))
        require(frames,"原片没有可用画面")
        frames.extend([frames[-1]]*(s["frames"]-len(frames)))
        source=vae(s["vae"],"encode").encode(torch.stack(frames).float()/255)
        require(source.shape==x.shape and torch.isfinite(source).all(),"H3 精修原片编码尺寸无效")
        z["samples"]=NestedTensor((source.to(x),y))
        z["noise_mask"]=NestedTensor((torch.ones_like(x),torch.zeros_like(y)))
    if s.get("guides"):
        enc=vae(s["vae"],"encode")
        for i,item in enumerate(s["guides"],1):
            print(f"STAGE 关键帧 {i}/{len(s['guides'])} · #{item['frame']}")
            pos=h3.MiniMaxH3AddGuide.execute(pos,z,item["frame"],vae=enc,image=image(item["path"]))[0]
    neg=None
    if s.get("cfg",1)>1:
        neg=clip.encode_from_tokens_scheduled(clip.tokenize(s["negative_prompt"] or " "))
        for entry in neg:
            for key in ("minimax_refs","minimax_keyframes"):
                if key in pos[0][1]:entry[1][key]=pos[0][1][key]
    return (pos,neg),z

def condition_h3(s,clip):
    print("STAGE 加载素材编码器")
    v=vae(s['vae'],'encode')
    w,h,f=s['width'],s['height'],s['frames']
    if s['mode']!='ref2v':
        return h3.MiniMaxH3ImageToVideo.execute(clip,v,s['prompt'],w,h,f,image(s.get('first')),image(s.get('last'))).result
    a=vae(s['audio_vae'])
    imgs={}
    for i,k in enumerate(s['images']):
        print(f"STAGE 读取参考图 {i+1}/{len(s['images'])}")
        imgs[str(i)]=image(k)
    videos={f'ref_video_{i}':footage(k,f) for i,(k,_) in enumerate(s['videos'])}
    bound={f'ref_video_audio_{i}':sound(k,f/24) for i,(_,k) in enumerate(s['videos']) if k}
    audios={str(i):sound(k,f/24) for i,k in enumerate(s['sounds'])}
    # The bundled reference node calls VAE.encode once per still, then per video.
    # Wrap only the interfaces the node calls, without retaining encoder instances.
    from types import SimpleNamespace
    count=0
    def encode_visual(*args,**kw):
        nonlocal count
        count+=1
        print(f"STAGE 素材编码 {count}/{len(imgs)+len(videos)}")
        return v.encode(*args,**kw)
    def tokens(*args,**kw):
        print("STAGE 视觉与提示词分词")
        return clip.tokenize(*args,**kw)
    def text(*args,**kw):
        print("STAGE 视觉与提示词编码")
        return clip.encode_from_tokens_scheduled(*args,**kw)
    prompt_encoder=SimpleNamespace(tokenize=tokens,encode_from_tokens_scheduled=text)
    return h3.MiniMaxH3ReferenceToVideo.execute(prompt_encoder,s['prompt'],w,h,f,'match',
                                                SimpleNamespace(encode=encode_visual),a,imgs,videos,bound,audios).result

def apply_control(s,model):
    import folder_paths
    from comfy_extras.nodes_model_patch import ModelPatchLoader
    ctrl=s["control"]
    path=Path(ctrl["model"])
    folder_paths.folder_names_and_paths["model_patches"]=([str(path.parent)],{".safetensors"})
    patch=ModelPatchLoader().load_model_patch(path.name)[0]
    def read(key):
        f=ctrl.get(key)
        if not f:return None
        if Path(f).suffix.lower() in (".png",".webp",".jpg",".jpeg",".bmp",".tiff"):return image(f)
        return footage(f,s["frames"])
    mask=read("mask")
    hint=read("hint")
    if ctrl.get("edges"):
        from comfy_extras.nodes_canny import Canny
        print("STAGE H3 · Canny")
        # Bound intermediate GPU memory independently of clip length.
        for i in range(0,len(hint),2):
            part=hint[i:i+2]
            part.copy_(Canny.execute(part,.4,.8)[0].to(part))
    return h3.MiniMaxH3FunControlNetApply.execute(model,patch,vae(s["vae"],"encode"),
             ctrl["strength"],ctrl["start"],ctrl["end"],control_video=hint,
             mask=None if mask is None else mask.mean(-1),source_video=read("source"))[0]

def guided_model(s,model):
    guide=s.get("guidance_mode")
    if guide:
        print("STAGE H3 · MPS CFG · "+guide,flush=True)
        if guide=="zero_star":
            from comfy_extras.nodes_cfg import CFGZeroStar
            model=CFGZeroStar.execute(model)[0]
        elif guide=="tcfg":
            from comfy_extras.nodes_tcfg import TCFG
            model=TCFG.execute(model)[0]
        elif guide=="norm":
            # Audio and video are packed as [B, 1, N]. Normalize over features,
            # not the singleton channel axis.
            def normalize(args):
                out=args["denoised"]
                norm=lambda t:torch.linalg.vector_norm(t.float().flatten(1),dim=1)
                ratio=(norm(args["cond_denoised"])/norm(out).clamp_min(1e-8)).clamp(max=1.)
                return out*ratio.to(out).reshape((-1,)+(1,)*(out.ndim-1))
            model=model.clone()
            model.set_model_sampler_post_cfg_function(normalize)
        elif guide=="apg":
            from comfy_extras.nodes_apg import APG
            model=APG.execute(model,0.,5.,0.)[0]
        else:raise ValueError("Unknown guidance")
    if s.get("slg"):
        from comfy_extras.nodes_slg import SkipLayerGuidanceDiT
        opt=s["slg"]
        require(max(opt["layers"])<len(model.model.diffusion_model.blocks),"SLG 层号超出模型范围")
        layers=",".join(map(str,opt["layers"]))
        print("STAGE H3 · MPS SLG · "+layers,flush=True)
        model=SkipLayerGuidanceDiT.execute(model,opt["strength"],opt["start"],opt["end"],layers)[0]
    return model

def sample_h3(s,pos,latent):
    if s['mode']=='viggle':
        model,vg=vig_model(s['model'],s['viggle'])
        trim_if_requested()
        noise=vg['RemakeNoise']().run(pos,s['seed'])[0]
        sigmas=torch.tensor([1.,.990476,.965243,.923077,.8,.631579,0.])
        return solve(model,pos,latent,noise,'euler',sigmas)
    if s['flash']:
        hf=importlib.import_module('custom_nodes.ComfyUI-HyperFlow-Flash.loader_nodes')
        model=hf.load_hyperflow(s['model'])
        sigmas=hf.step_sigmas(s['steps'])
    else:
        if s['model'].lower().endswith('.gguf'):
            mod=importlib.import_module('custom_nodes.ComfyUI-GGUF.nodes')
            sd=plain_gguf(s['model'])
            model=comfy.sd.load_diffusion_model_state_dict(sd,model_options={'custom_operations':mod.GGMLOps()},disable_dynamic=True)
            model=mod._clone_patcher_to_gguf(model)
        else:model=getmodel(s['model'])
        if s.get('lora'):
            weights=comfy.utils.load_torch_file(s['lora'],safe_load=True)
            loader=comfy.sd.load_lora_for_models if s.get("lora_mount")=="merge" else comfy.sd.load_bypass_lora_for_models
            model=loader(model,None,weights,s['strength'],0.)[0]
        sigmas=sample.BasicScheduler.execute(model,'simple',s['steps'],1.)[0]
        if s.get("magi_refine"):sigmas=torch.linspace(s["magi_refine"],0,s["steps"]+1)
    model=guided_model(s,model)
    positive,negative=pos
    if s.get("control"):
        print("STAGE H3 Fun ControlNet · MPS")
        model=apply_control(s,model)
    def generate():
        return solve(model,positive,latent,sample.RandomNoise.execute(s['seed'])[0],s['sampler'],sigmas,negative,s.get("cfg",1.))
    if s.get("dials"):
        import advanced
        print("STAGE H3 Dial · MPS · "+str(len(s["dials"])))
        return advanced.with_dials(model,s["dials"],torch,generate)
    return generate()

def audio_out(s,samples,path):
    latent=samples['samples']
    if latent.is_nested:latent=latent.unbind()[-1]
    a=vae(s['audio_vae'])
    x=a.decode(latent).movedim(-1,1).float().cpu()
    x=x/(x.std(dim=(1,2),keepdim=True)*5).clamp(min=1.)
    rate=samples.get('sample_rate',getattr(a,'audio_sample_rate_output',getattr(a,'audio_sample_rate',44100)))
    with wave.open(str(path),'wb') as f:
        f.setparams((x.shape[1],2,int(rate),0,'NONE','not compressed'))
        f.writeframes((x[0].T.clamp(-1,1)*32767).short().numpy().tobytes())
    return path
def cpu_data(x):
    # Store only generated tensors and primitive metadata in our private job directory.
    if isinstance(x,comfy.nested_tensor.NestedTensor):
        return {"__av__":[cpu_data(t) for t in x.unbind()]}
    if isinstance(x,torch.Tensor):return x.detach().cpu().contiguous().clone()
    if isinstance(x,dict):return {k:cpu_data(v) for k,v in x.items()}
    if isinstance(x,(tuple,list)):return [cpu_data(v) for v in x]
    if x is None or type(x) in (str,int,float,bool):return x
    raise ValueError("Unexpected stage output "+type(x).__name__)

def restore(x):
    if isinstance(x,dict):
        if set(x)=={"__av__"}:return comfy.nested_tensor.NestedTensor(x["__av__"])
        return {k:restore(v) for k,v in x.items()}
    if isinstance(x,list):return [restore(v) for v in x]
    return x

def phase(s,dest,stage,tmp):
    import comfy.nested_tensor
    require(mm.get_torch_device().type=='mps' or os.environ.get('STARGATE_TEST_CPU')=='1','未检测到 Apple MPS 设备，请从 Finder 启动Stargate')
    if stage=='ideogram':
        from comfy_extras.nodes_ideogram4 import ideogram4_sigmas
        print("STAGE Ideogram · Qwen3-VL 8B 编码提示词",flush=True)
        clip=comfy.sd.load_clip(ckpt_paths=[s["clip"]],clip_type=comfy.sd.CLIPType.IDEOGRAM4)
        pos=clip.encode_from_tokens_scheduled(clip.tokenize(s["prompt"]))
        del clip
        free()
        w,h=s["width"],s["height"]
        sigmas=ideogram4_sigmas(s["steps"],w,h,0.,1.75)
        print("STAGE Ideogram 4.6 · INT8 · Euler",flush=True)
        model=getmodel(s["model"])
        latent={"samples":torch.zeros(1,128,h//16,w//16)}
        samples=solve(model,pos,latent,sample.RandomNoise.execute(s["seed"])[0],"euler",sigmas)["samples"].cpu()
        del model,pos
        free()
        print("STAGE FLUX.2 VAE · 解码图片",flush=True)
        pixels=vae(s["vae"]).decode(samples)[0].float().cpu()
        require(tuple(pixels.shape)==(h,w,3) and torch.isfinite(pixels).all().item(),"Ideogram 解码失败")
        Image.fromarray(pixels.mul(255).round().clamp(0,255).byte().numpy()).save(dest/"image.png")
        return
    if stage=='relay':
        require(s['mode']=='viggle_2x','任务类型不符')
        return upscale(s,dest)
    vig=s['mode']=='viggle'
    if stage=='condition':
        print('STAGE 编码提示词与素材')
        if vig:pos,z,n=prepare_vig(s)
        else:pos,z=prepare_h3(s);n=s['frames']
        torch.save(cpu_data((pos,z,n)),tmp/'inputs.pt')
    elif stage=='sample':
        # Comfy defaults to SHARED on MPS, which places the entire transformer
        # on the accelerator at once. NO_VRAM casts individual layers on demand.
        if not args.cpu:mm.vram_state=mm.VRAMState.NO_VRAM
        print('STAGE Apple · 分层采样',mm.vram_state.name)
        pos,z,n=restore(torch.load(tmp/'inputs.pt',map_location='cpu',weights_only=True))
        samples=sample_h3(s,pos,z)
        print('STAGE 采样完成 · 保存中间结果')
        torch.save(cpu_data((samples,n)),tmp/'samples.pt')
        if s.get('diagnostic'):os.link(tmp/'samples.pt',dest/'diagnostic-samples.pt')
    elif stage=='decode':
        print('STAGE 视频与音频解码')
        if not args.cpu:mm.vram_state=mm.VRAMState.NO_VRAM
        samples,n=restore(torch.load(tmp/'samples.pt',map_location='cpu',weights_only=True))
        frames=nodes.VAEDecode().decode(vae(s['vae'],'decode'),samples)[0][:n]
        require(len(frames)==n,'解码帧数不足')
        audio=(s['source'] if probe(s['source'])[2] else None) if vig else audio_out(s,samples,dest/'sound.wav')
        encode(dest,[frames],audio)
    else:raise ValueError('未知任务阶段')
    if not args.cpu:
        torch.mps.synchronize()
        trim_if_requested()
        print(f"GUARD {stage} MPS driver={torch.mps.driver_allocated_memory()/(1<<30):.2f}GiB")
if __name__=='__main__':
    config=Path(sys.argv[1])
    with torch.inference_mode():phase(json.loads(config.read_text()),Path(sys.argv[2]),sys.argv[3],config.parent)
