"""MAGI-2 offline sampler. Executed only from a fresh Stargate job folder."""
import os,sys,math,json,re,subprocess as sp,time,wave,zipfile,importlib,types
from pathlib import Path
def stage(s):
    if sys.platform=="darwin":
        print(("PROGRESS MAGI-2 "+s[5:]) if s.startswith("step ") else "STAGE "+s,flush=True)
    else:print("SG_STAGE "+s,flush=True)
def load_modules(core,models):
    import torch
    sys.path.insert(0,str(core))
    from comfy.cli_args import args
    args.disable_metadata=True
    args.use_pytorch_cross_attention=True
    args.disable_xformers=True
    import folder_paths,comfy.sd,comfy.utils
    for k in ("diffusion_models","vae","loras","text_encoders"):
        folder_paths.add_model_folder_path(k,str(models/k),is_default=True)
    # Import only the node implementations. The HTTP routes and server are unnecessary.
    mod=types.ModuleType("stargate_feihou")
    mod.__path__=[str(core/"custom_nodes/EasyMAGI2")]
    sys.modules[mod.__name__]=mod
    return importlib.import_module(mod.__name__+".nodes")

def encode(samples,video_vae,audio_vae,frames,fps):
    import imageio_ffmpeg, torch
    x,y=samples["samples"].unbind()
    rgb=video_vae.decode(x).flatten(0,1).float().cpu()
    if rgb.ndim!=4 or len(rgb)+1<frames or not torch.isfinite(rgb).all():raise ValueError("video decode")
    wav=audio_vae.decode(y)[0].float().cpu()
    if wav.ndim!=2 or wav.shape[-1]!=2 or not torch.isfinite(wav).all():raise ValueError("audio decode")
    with wave.open("sound.wav","wb") as out:
        out.setparams((2,2,44100,0,"NONE",""))
        out.writeframes((wav.clamp(-1,1)*32767).short().numpy().tobytes())
    h,w=rgb.shape[1:3]
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-loglevel","error","-f","rawvideo","-s",f"{w}x{h}",
        "-pix_fmt","rgb24","-r",str(fps),"-i","-","-i","sound.wav","-map","0:v","-map","1:a",
        "-af",f"apad,atrim=end_sample={round(44100*frames/fps)}","-c:v","libx264","-threads","6",
        "-preset","fast","-pix_fmt","yuv420p","-crf","13","-c:a","aac","-b:a","256k",
        "-movflags","+faststart","result.mp4"]
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        for i in range(frames):
            frame=rgb[min(i,len(rgb)-1)]
            proc.stdin.write((frame.clamp(0,1)*255).round().byte().numpy().tobytes())
        proc.stdin.close()
        if proc.wait():raise RuntimeError("export failed")
    with zipfile.ZipFile("result.zip","x",allowZip64=True) as z:z.write("result.mp4","result0.mp4")

def verified_variant(s,models,mac=False):
    from magi_fetch import VARIANTS,check_manifest,location
    model=s["magi_model"]
    if model not in VARIANTS:raise ValueError("unknown MAGI-2 variant")
    marker=models/VARIANTS[model].marker
    if not marker.is_file() or marker.is_symlink():raise RuntimeError("model download incomplete")
    rows=json.loads(marker.read_bytes())
    return check_manifest(model,rows)

def check_components(models,variant):
    rows=json.loads((models/variant.marker).read_bytes())
    from magi_fetch import location
    for row in rows:
        file=location(models,row["file"])
        if file.is_symlink() or not file.is_file() or file.stat().st_size!=row["size"]:
            raise ValueError("Missing or changed "+variant.label+" component "+file.name)

def run(s,core,models,mac=False):
    import torch
    variant=verified_variant(s,models,mac)
    check_components(models,variant)
    if not mac:
        import cuda_diagnostics as diagnostic
        diagnostic.mark("magi_model_load")
    stage("MAGI-2 initialize "+variant.label)
    n=load_modules(core,models)
    import comfy.model_management as mm,comfy.utils
    from comfy_extras import nodes_custom_sampler as sam
    if mm.get_torch_device().type!=("mps" if mac else "cuda"):raise RuntimeError("unexpected device")
    # comfy-kitchen's compiled masked INT8 attention needs CUDA 13.
    # Keep the independent MAGI expert kernels on CUDA 12, with torch SDPA for attention.
    if mac or int((torch.version.cuda or '0').split('.')[0])<13:
        native=importlib.import_module("stargate_feihou.engine.native")
        native._int8=lambda: None
        stage("MAGI-2 PyTorch SDPA")
    if mac:
        from magi_mac import enable
        torch.set_num_threads(4)
        enable(n,torch,s["magi_model"])
    tick=time.monotonic()
    engine=n.FeiHouEasyMAGI2Loader().load(variant.directory,"qwen3.5_27b_w4a8_int.safetensors",
             "wan2.2_vae.safetensors","ear_vae_44k.pyt",n.tiering.MODE_STREAM if mac else n.tiering.MODE_AUTO,0,0)[0]
    if s["lora"]:
        engine=n.FeiHouEasyMAGI2Lora().add(engine,"magi2_dmd2_v3_4-6step_WIP_g0042.safetensors",s["lora"])[0]
    stage("MAGI-2 loaded "+variant.label)
    items=[]
    for kind,field in (("image","images"),("video","videos"),("audio","sounds")):
        for slot,name in enumerate(s.get(field,[]),1):
            if not re.fullmatch(r"input\d+\.(png|wav|mp4)",name):raise ValueError("media")
            items.append(n.media_tools.MediaItem(kind,slot,str(Path(name).resolve())))
    r=next(key for key in n.RESOLUTIONS if key.startswith(str(s["resolution"])+"P"))
    mode={"t2v":n.MODE_TEXT,"i2v":n.MODE_FIRST,"ref2v":n.MODE_REFERENCE}[s["mode"]]
    if not mac:diagnostic.mark("magi_conditioning")
    stage("MAGI-2 conditioning")
    model,context=n.FeiHouEasyMAGI2().generate(engine,s['prompt'],mode,s["aspect"],r,s["seconds"],str(s["fps"]),s["seed"],
                                               dict(items=items,video_audio=s.get("video_audio",False)))
    positive,z,noise,v,a,fps,_=n.FeiHouEasyMAGI2Output().unpack(context)
    def sample(z,steps,denoise):
        guider=sam.BasicGuider.execute(model,positive)[0]
        algo=sam.KSamplerSelect.execute("euler")[0]
        sigmas=sam.BasicScheduler.execute(model,"simple",steps,denoise)[0]
        return sam.SamplerCustomAdvanced.execute(noise,guider,algo,sigmas,z)[0]
    def progress(i,total,*args,**kw):
        if total in (s["steps"],3,5):stage(f"step {i}/{total}")
    comfy.utils.set_progress_bar_global_hook(progress)
    if not mac:diagnostic.mark("magi_sampling")
    stage("MAGI-2 sampling")
    result=sample(z,s["steps"],1.)
    if s.get("second"):
        stage("MAGI-2 second pass")
        large=n.FeiHouEasyMAGI2Second().enlarge(context,result,1.5)[0]
        result=sample(large,3 if s["lora"] else 5,.30)
    if not mac:diagnostic.mark("magi_decode")
    stage("MAGI-2 decoding")
    encode(result,v,a,s["frames"],fps)
    stage(f"MAGI-2 complete {time.monotonic()-tick:.1f}s")
def provision(part):
    """Standard non-SSH CUDA nodes get only the selected signed manifest."""
    import shutil
    from magi_fetch import check_manifest,install
    model=part["magi_model"]
    rows=json.loads(Path("magi_files.json").read_bytes())
    check_manifest(model,rows)
    base=Path(os.environ["SG_MODEL_DIR"]).resolve()
    models=base/"MAGI-2"
    # Keep the Python environment separate from potentially mounted model storage.
    home=Path.cwd()/"stargate-magi2"
    for folder in (home,home/"tmp",home/"pipcache",models):
        folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        if folder.is_symlink() or folder.stat().st_uid!=os.getuid():raise RuntimeError("unsafe MAGI directory")
    if shutil.disk_usage(home).free<20<<30:raise RuntimeError("MAGI-2 runtime space")
    env=dict(os.environ,SG_MAGI_HOME=str(home),SG_MAGI_MODELS=str(models))
    stage("MAGI2 setup")
    sp.run([sys.executable,"-Im","venv",str(home/"env")],check=True,env=env)
    sp.run(["/bin/bash","magi_install.sh"],check=True,env=env)
    install(models,rows,model=model)
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",TOKENIZERS_PARALLELISM="false")
    os.execve(str(home/"env/bin/python"),[str(home/"env/bin/python"),"-IBu",str(Path(__file__).resolve())],env)


def main():
    local=sys.platform=="darwin"
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    if local:os.chdir(sys.argv[1])
    job=json.loads(Path("job.json").read_text())
    part=job["parts"][0]
    if not local and not os.environ.get("SG_MAGI_MODELS"):provision(part)
    import torch
    home=Path(os.environ["SG_MAGI_HOME"])
    models=Path(os.environ["SG_MAGI_MODELS"])
    with torch.inference_mode():run(part,home/"ComfyUI",models,local)
    if not local:stage("complete")

if __name__=="__main__":
    if sys.platform=="darwin":
        main()
    else:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        import cuda_diagnostics as diagnostic
        diagnostic.mark("magi_setup")
        try:main()
        except Exception as exc:
            diagnostic.emit(exc)
            stage("failed "+diagnostic.exception_class(exc))
            raise SystemExit(1) from None
