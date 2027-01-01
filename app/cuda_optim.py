"""The Mac plans the optimization. Only the Colab process imports GPU libraries."""
import contextlib
import gc


def qwen_steps(s):
    strength = s.get("edit_strength", 1.0) if s["image_engine"] == "edit" else 1 - s.get("image_strength", 0.)
    return max(1, round(s["steps"] * strength))


def plan(s, params, weights, windows):
    """Use the resolved job, never arbitrary optimization arguments from a client."""
    if "moss" in weights:return dict(kind="moss",dtype="BF16",offload=True)
    if "qwen" in weights:
        n = qwen_steps(s)
        edit = s["image_engine"] == "edit"
        requested = s["quantize"]
        # Use the higher precision neighbour for MLX's 6-bit option.
        quant = {4: "NF4", 6: "INT8", 8: "INT8", "none": "none"}[requested]
        return dict(kind="qwen", quant=quant, requested=requested, steps=n,
                    dtype="FP16" if s["compute_precision"] == "float16" else "BF16",
                    offload=s["low_ram"], kv=s.get("use_kv_cache", True),
                    similar=bool(n >= 10 and edit and s.get("use_step_cache") and s.get("use_kv_cache")),
                    ratio=s.get("step_cache_ratio", 0.) if not edit and n >= 10 else 0.)
    if s["mode"] in ("metal_scale", "viggle_2x"):
        return dict(kind="scale", engine=s["slot"])
    mode = params.get("metal_mode", "quality") if s["mode"] != "image" else "quality"
    if mode not in ("int8", "original", "quality"):
        raise ValueError("无效的 CUDA 加速模式")
    reuse = s.get("reuse", "")
    if reuse and (reuse not in ("denoise", "core") or s["sampler"] != "euler" or s["steps"] < 10
                  or any(s.get(k) for k in ("swap", "flash", "finish_op", "refine", "pika", "pi", "cfg", "control", "dials"))):
        raise ValueError("CUDA 采样复用仅适用于普通 H3 Euler，至少 10 步")
    base = weights["base"]["file"].lower()
    return dict(kind="h3", mode=mode, reuse=reuse, reuse_blocked=bool(params.get("reuse") and not reuse),
                int8_weights="int8" in base or "remix_animate_v2_pruned" in base,
                retain=windows > 1 and mode != "original" and not s.get("sulphur") and not base.endswith("ref2va_pruned_bf16.safetensors"),
                # HyperFlow provides its own operations and model loader.
                dtype="auto" if mode=="original" or s.get("flash") else "BF16")


def for_gpu(opt,gpu):
    """Adapt hardware-dependent choices without changing checkpoints or sampler settings."""
    if gpu not in ("T4","L4"):return opt
    result=dict(opt)
    if gpu=="T4":
        if result.get("dtype")=="BF16":result["dtype"]="FP16"
        if result.get("mode")=="int8":result["tf32"]=False
    if result["kind"]=="qwen":result["offload"]=True
    return result


def estimate_reuse(steps, interval):
    return sum(i % interval != 0 for i in range(steps - 1))


def describe(opt, steps, english=False):
    """A preview of requested settings. Hardware-dependent results arrive in the log."""
    def tr(zh, en):
        return en if english else zh
    parts = []
    if opt["kind"]=="moss":return tr("BF16 · 分阶段卸载到 CPU","BF16 · Component CPU offload")
    if opt["kind"]=="qwen":
        quant = opt["quant"]
        parts.append(opt["dtype"] + " · " + ("6-bit → " if opt["requested"]==6 else "") +
                     ("bitsandbytes "+quant if quant!="none" else tr("不量化","Unquantized")))
        if opt["kv"]:parts.append(tr("KV 缓存","KV cache"))
        if opt["offload"]:parts.append(tr("按组件卸载到 CPU","Component CPU offload"))
        if opt["similar"]:parts.append(tr("首块相似度缓存，可能影响细节","First-block similarity cache, may affect detail"))
        if opt["ratio"]:parts.append(tr("采样复用 ","Step reuse ")+f"{opt['ratio']:.0%}")
        if opt["steps"]<10:parts.append(tr("实际不足 10 步，关闭步缓存","Step cache off below 10 effective steps"))
        if quant!="none":parts.append(tr("量化不可用时回退到计算精度","Falls back to compute precision if unavailable"))
    elif opt["kind"]=="h3":
        if opt["mode"]=="original":
            parts.append(tr("引擎默认精度","Engine defaults"))
        else:
            parts.append(opt["dtype"] if opt["dtype"]!="auto" else tr("模型默认精度","Model precision"))
            if opt["mode"]=="int8":
                parts.append(tr("兼容层优先 INT8","Prefer INT8 for compatible layers") if opt["int8_weights"]
                             else tr("保留当前权重精度","Keep checkpoint format"))
                if opt.get("tf32",True):parts.append("TF32")
        if opt["retain"]:parts.append(tr("按显存余量跨窗口复用模型","Reuse models across windows when memory permits"))
        if opt["reuse_blocked"]:
            parts.append(tr("此任务不支持采样复用，所有步骤完整计算","Incompatible with reuse. All steps run in full."))
        if opt["reuse"]:
            interval=2 if opt["reuse"]=="denoise" else 4
            label=tr("降噪复用","Denoiser reuse") if interval==2 else tr("主干残差复用","Core residual reuse")
            parts.append(f"{label} · {estimate_reuse(steps,interval)}/{steps} "+tr("步，可能影响细节","steps, may affect detail"))
    if opt.get("mode")!="original":
        parts.append(tr("SDPA 自动选择内核","Automatic SDPA kernel selection"))
    return parts


def configure(opt, torch, stage):
    """One subprocess per task. Leave PyTorch's math fallback enabled for unusual shapes."""
    if opt.get("mode")=="original":
        stage("CUDA engine defaults")
        return
    backend=torch.backends.cuda
    backend.enable_flash_sdp(True)
    backend.enable_mem_efficient_sdp(True)
    backend.enable_math_sdp(True)
    if opt.get("mode")=="int8" and opt.get("tf32",True):
        torch.set_float32_matmul_precision("high")
        stage("CUDA TF32 allowed")
    stage("CUDA SDPA auto")


def model_options(opt, torch):
    if opt.get("dtype")=="FP16":return {"dtype":torch.float16}
    if opt.get("dtype")=="BF16" and torch.cuda.is_bf16_supported():
        return {"dtype":torch.bfloat16}
    return {}


@contextlib.contextmanager
def precision(model, opt, stage):
    """Honor per-layer Comfy config and LoRA compatibility on the selected checkpoint."""
    if opt.get("mode") not in ("quality","int8"):
        yield
        return
    import comfy.ops
    net=model.model.diffusion_model
    fast=opt["mode"]=="int8"
    disabled=comfy.ops.get_disabled_quant_formats(model.load_device)
    changed=[]
    try:
        for layer in net.modules():
            if getattr(layer,"quant_format",None)!="int8_tensorwise" or not hasattr(layer,"_full_precision_mm"):
                continue
            if fast and (not hasattr(layer,"can_use_quantized_matmul") or not layer.can_use_quantized_matmul(disabled)
                         or getattr(layer,"comfy_force_cast_weights",False)
                         or getattr(layer,"weight_function",()) or getattr(layer,"bias_function",())):
                continue
            changed.append((layer,layer._full_precision_mm))
            layer._full_precision_mm=not fast
        if fast:
            stage(f"CUDA INT8 eligible layers {len(changed)}" if changed else "CUDA native weights. No INT8 layers")
        else:
            stage(f"CUDA compute precision layers {len(changed)}")
        yield
    finally:
        for layer,original in changed:
            layer._full_precision_mm=original


class WindowModels:
    """Per-job objects only. Comfy can still offload the underlying model weights."""
    def __init__(self,job,torch,stage):
        self.objects={}
        self.torch=torch
        self.stage=stage
        self.enabled=False
        opt=job["parts"][0]["cuda"]
        if not opt.get("retain"):return
        free,total=torch.cuda.mem_get_info()
        # Language/vision parts are used to build a single encoder, not loaded separately.
        size=sum(item["size"] for name,item in job["weights"].items()
                 if name not in ("default_clip","text_q4","text_iq2"))
        self.reserve=max(12*1024**3,total//4)
        self.enabled=(size*1.25+self.reserve<=free)
        stage("CUDA window model cache on" if self.enabled else "CUDA staged loading for VRAM")

    def get(self,key,load,*args):
        if not self.enabled:return load(*args)
        if key not in self.objects:
            self.objects[key]=load(*args)
        else:
            self.stage("CUDA reuse "+key)
        return self.objects[key]

    def release_if_needed(self,mm):
        if self.enabled:
            free,_=self.torch.cuda.mem_get_info()
            reclaimable=max(0,self.torch.cuda.memory_reserved()-self.torch.cuda.memory_allocated())
            if free+reclaimable>=self.reserve:return
            self.stage("CUDA low VRAM. Releasing window cache")
            self.objects.clear()
            self.enabled=False
        mm.unload_all_models()
        gc.collect()
        mm.soft_empty_cache()


def quant_config(quant,dtype):
    from diffusers.quantizers import PipelineQuantizationConfig
    from diffusers import BitsAndBytesConfig as DiffConfig
    from transformers import BitsAndBytesConfig as TextConfig
    args=({"load_in_4bit":True,"bnb_4bit_quant_type":"nf4","bnb_4bit_compute_dtype":dtype}
          if quant=="NF4" else {"load_in_8bit":True})
    return PipelineQuantizationConfig(quant_mapping={
        "transformer":DiffConfig(llm_int8_skip_modules=["proj_out","img_in","norm_out"],**args),
        "text_encoder":TextConfig(llm_int8_skip_modules=["lm_head","visual"],**args)})


def load_qwen(factory, path, opt, torch, stage):
    import importlib.util
    dtype=torch.float16 if opt["dtype"]=="FP16" or not torch.cuda.is_bf16_supported() else torch.bfloat16
    args=dict(torch_dtype=dtype,local_files_only=True,use_safetensors=True,trust_remote_code=False)
    quant=opt["quant"]
    pipe=None
    if quant!="none":
        try:
            if not importlib.util.find_spec("bitsandbytes"):raise ImportError("bitsandbytes")
            config=quant_config(quant,dtype)
            pipe=factory.from_pretrained(path,quantization_config=config,**args)
            flag="is_loaded_in_4bit" if quant=="NF4" else "is_loaded_in_8bit"
            if not all(getattr(module,flag,False) for module in (pipe.transformer,pipe.text_encoder)):
                raise ValueError("missing quantization")
            stage("CUDA Qwen "+quant)
        except (ImportError,ValueError,TypeError,RuntimeError,OSError,AttributeError) as exc:
            if isinstance(exc,torch.cuda.OutOfMemoryError):raise
            pipe=None
            stage("CUDA Qwen unquantized fallback "+type(exc).__name__)
        if pipe is None:
            gc.collect()
            torch.cuda.empty_cache()
    if pipe is None:pipe=factory.from_pretrained(path,**args)
    stage("CUDA Qwen compute "+str(dtype).split(".")[-1])
    if opt["offload"] or (quant!="none" and not getattr(pipe.transformer,"is_quantized",False)
                           and torch.cuda.mem_get_info()[0]<40*1024**3):
        pipe.enable_model_cpu_offload()
        stage("CUDA Qwen CPU offload")
    else:pipe.to("cuda")
    return pipe,dtype
