"""Bounded fail-closed CUDA diagnostics. Never serialize an exception's text,
its source line, locals, arguments, filesystem path, or a raw traceback.

Only enum labels, constrained numeric/dtype details and public code identifiers
cross the worker boundary. Unknown errors remain unknown; no OOM guess.
"""
import contextlib
import json
import re
import sys

PREFIX=b"SG_DIAG "
MAX_BYTES=4096
PHASES={
    "startup":"CUDA startup", "dependencies":"CUDA dependencies", "weights":"Model weights",
    "image":"Image inference","video":"Video inference","upscale":"Upscale",
    "h3_vae_load":"H3 VAE load","h3_text_load":"H3 text encoder load",
    "h3_conditioning":"H3 text / image conditioning","h3_source_encode":"H3 source VAE encode",
    "h3_model_load":"H3 denoiser load","h3_sampler_prepare":"H3 sampler preparation",
    "h3_sampling":"H3 sampling","h3_refine":"H3 latent refinement","h3_vae_decode":"H3 VAE decode","h3_output":"H3 output encode",
    "qwen_load":"Qwen pipeline load","qwen_conditioning":"Qwen image conditioning",
    "qwen_sampling":"Qwen sampling","qwen_output":"Qwen output encode",
    "diffusers":"Diffusers inference","moss":"MOSS inference","tela":"Native CUDA inference",
    "magi_setup":"MAGI-2 setup","magi_model_load":"MAGI-2 model load","magi_conditioning":"MAGI-2 conditioning",
    "magi_sampling":"MAGI-2 sampling","magi_decode":"MAGI-2 decode",
}
CLASSES=frozenset(("Exception","RuntimeError","OutOfMemoryError","MemoryError","ValueError","TypeError",
    "AttributeError","ImportError","ModuleNotFoundError","OSError","FileNotFoundError","PermissionError",
    "AssertionError","NotImplementedError","CalledProcessError","TimeoutError","ProcessExit","XetRequired",
    "WeightDownloadError","WeightVerificationError","WeightStorageError","WeightAccessError",
    "WeightSourceError","WeightNetworkError"))
WEIGHTS=frozenset(("XetRequired","WeightDownloadError","WeightVerificationError","WeightStorageError",
                   "WeightAccessError","WeightSourceError","WeightNetworkError"))
DTYPES=frozenset(("float32","float64","float16","bfloat16","int8","uint8","int16","int32","int64",
                  "bool","float8_e4m3fn","float8_e5m2"))
ALIAS={"float":"float32","double":"float64","half":"float16","long":"int64","byte":"uint8","char":"int8"}
# Public module/entrypoint identifiers only. Never forward arbitrary dynamic
# module names, filenames or function names supplied by third-party code.
APP_MODULES=frozenset(("worker","cuda_worker","cuda_workbench","cuda_media","cuda_weights","cuda_optim",
    "cuda_reuse","cuda_diagnostics","encoder_merge","moss_cuda","video_worker","ltx25_worker","tela_worker",
    "tela_session","magi_worker","nodes","node_helpers","latent_preview"))
LIB_MODULES=frozenset(("comfy","comfy.sd","comfy.ops","comfy.model_management","comfy.model_patcher",
    "comfy.model_base","comfy.samplers","comfy.sample","comfy.utils","comfy.patcher_extension",
    "comfy.latent_formats","comfy.nested_tensor","comfy.ldm","comfy.ldm.modules.attention",
    "comfy_kitchen.sage_attention",
    "comfy.ldm.modules.diffusionmodules.openaimodel","comfy.ldm.minimax.model",
    "comfy.ldm.minimax.h3","comfy.ldm.minimax_h3.model","comfy.ldm.minimax_h3",
    "comfy.ldm.modules.diffusionmodules.util","comfy_extras","comfy_extras.nodes_custom_sampler",
    "comfy_extras.nodes_minimax_h3","comfy_extras.nodes_model_patch","torch","torch.cuda",
    "torch.nn","torch.nn.functional","torch.nn.modules.module","torch.nn.modules.linear",
    "torch._ops","torch._dynamo","torch._inductor","triton","diffusers","transformers","accelerate",
    "safetensors","bitsandbytes","numpy","PIL","sg_gguf","piflow","huggingface_hub","subprocess"))
MODULES=APP_MODULES|LIB_MODULES
FUNCTIONS=frozenset(("other","<module>","main","run","still","solve","video","network","setup","install",
    "fetch","weight","diffusion","vae","text_encoder","qwen","scale","render","condition","configure","precision",
    "execute","sample","sample_custom","sampling_function","calc_cond_batch","apply_model","_apply_model",
    "forward","_forward","forward_orig","_forward_orig","__call__","_call_impl","wrapped_call","_wrapped_call_impl",
    "decode","encode","encode_from_tokens","encode_from_tokens_scheduled","load_diffusion_model",
    "load_diffusion_model_state_dict","load_clip","load_models_gpu","load_model_gpu","cast_bias_weight",
    "cast_to_device","linear","forward_comfy_cast_weights","forward_comfy_cast_weights_quantized",
    "scaled_dot_product_attention","attention_pytorch","attention_basic","optimized_attention",
    "_attention_comfy_kitchen_int8_containers","prequantize_int8_attention","int8_attention_from_prequantized",
    "common_ksampler","prepare_sampling","sampler_function","inner_sample","denoise","matmul",
    "step","get_sigmas","prepare_noise","load_state_dict","load_torch_file","_load_from_state_dict",
    "prepare_latents","_encode_vae_image","_decode_latents","_run","check_call","run_inference"))
STATUS=frozenset(("CUBLAS_STATUS_ALLOC_FAILED","CUBLAS_STATUS_EXECUTION_FAILED","CUBLAS_STATUS_NOT_SUPPORTED",
    "CUBLAS_STATUS_INVALID_VALUE","CUBLAS_STATUS_ARCH_MISMATCH","CUBLAS_STATUS_INTERNAL_ERROR",
    "CUDNN_STATUS_ALLOC_FAILED","CUDNN_STATUS_EXECUTION_FAILED","CUDNN_STATUS_NOT_SUPPORTED",
    "CUDNN_STATUS_BAD_PARAM","CUDNN_STATUS_INTERNAL_ERROR"))
MESSAGES={
    "oom":"CUDA显存不足 / CUDA out of memory",
    "ram":"系统内存不足 / Host memory exhausted",
    "cuda_alloc":"CUDA分配失败 / CUDA allocation failed (不等于已证实显存耗尽)",
    "illegal_access":"CUDA非法内存访问 / CUDA illegal memory access",
    "device_assert":"CUDA设备断言 / CUDA device-side assert",
    "kernel_image":"GPU内核架构不兼容 / CUDA kernel image unavailable",
    "cuda_launch":"CUDA内核启动或资源错误 / CUDA kernel launch failed",
    "cuda_device":"CUDA设备不可用 / CUDA device unavailable",
    "cuda_driver":"驱动版本低于 CUDA 运行时要求 / Insufficient driver for CUDA runtime",
    "sdpa":"注意力内核不可用 / No compatible SDPA/attention kernel",
    "dtype":"张量数据类型不匹配 / Tensor dtype mismatch",
    "shape":"张量形状不匹配 / Tensor shape mismatch",
    "quant":"量化算子不支持 / Quantized operator unsupported",
    "cublas":"cuBLAS执行错误 / cuBLAS error",
    "cudnn":"cuDNN执行错误 / cuDNN error",
    "dependencies":"模型/推理依赖不可用 / Missing inference dependency",
    "weights":"模型权重检查或下载失败 / Model weight error",
    "file":"文件读取或权限错误 / File access error",
    "worker_exit":"推理进程退出，未报告Python异常 / Worker exited without a Python error record",
    "runtime":"未分类的运行时异常 / RuntimeError (具体原因未识别)",
    "other":"未分类的异常 / Unclassified exception",
}
PHASE="startup"
MEM_FIELDS=frozenset(("allocated_mib","reserved_mib","peak_mib","free_mib","total_mib"))


def mark(phase):
    global PHASE
    if phase in PHASES:PHASE=phase


def exception_class(exc):
    name=type(exc).__name__
    if name in CLASSES:return name
    return "RuntimeError" if isinstance(exc,RuntimeError) else "Exception"


def _dtype(value):
    v=value.lower().removeprefix("torch.")
    return ALIAS.get(v,v) if ALIAS.get(v,v) in DTYPES else None


def classify(exc):
    # The raw string is used solely to recognize predefined phrases.
    # It is emphatically not a redaction-by-regex or log payload.
    typ=exception_class(exc)
    try:text=str(exc)[:8192]
    except Exception:text=""
    low=text.lower();detail={}
    status=next((s for s in sorted(STATUS) if s.lower() in low),None)
    if status:detail["status"]=status
    if typ=="OutOfMemoryError" or "cuda out of memory" in low or "cuda error: out of memory" in low:
        kind="oom"
        m=re.search(r"tried to allocate\s+(\d{1,8}(?:\.\d{1,3})?)\s*(kib|mib|gib|bytes)",low)
        if m:
            n=float(m[1])*{"kib":1/1024,"mib":1,"gib":1024,"bytes":1/1048576}[m[2]]
            if 0<n<=2**24:detail["requested_mib"]=max(1,round(n))
    elif typ=="MemoryError" or "defaultcpuallocator: can't allocate memory" in low:kind="ram"
    elif status and status.endswith("ALLOC_FAILED"):kind="cuda_alloc"
    elif "illegal memory access" in low:kind="illegal_access"
    elif "device-side assert" in low or "device side assert" in low:kind="device_assert"
    elif "no kernel image is available" in low or "invalid device function" in low:kind="kernel_image"
    elif any(x in low for x in ("unspecified launch failure","too many resources requested for launch","launch timed out","invalid configuration argument")):kind="cuda_launch"
    elif "cuda driver version is insufficient" in low:kind="cuda_driver"
    elif any(x in low for x in ("wrong gpu","cuda unavailable","cuda is not available","invalid device ordinal","bf16 is unavailable")):kind="cuda_device"
    elif any(x in low for x in ("no available kernel","no viable backend","no suitable kernel","scaled_dot_product_attention is not supported")):kind="sdpa"
    elif any(x in low for x in ("expected scalar type","same dtype","same data type","input type","dtype mismatch","expected dtype","expected object of scalar type","must have the same dtype")):
        kind="dtype"
        m=re.search(r"expected scalar type\s+([a-z0-9_.]+)\s+but found\s+([a-z0-9_.]+)",low)
        if not m:m=re.search(r"mat1 and mat2 must have the same dtype,?\s+but got\s+([a-z0-9_.]+)\s+and\s+([a-z0-9_.]+)",low)
        if m:
            pair=[_dtype(v) for v in m.groups()]
            if all(pair):detail["dtypes"]=pair
    elif any(x in low for x in ("mat1 and mat2 shapes cannot be multiplied","size of tensor a","shape mismatch","invalid for input of size","must match the size","shapes cannot be multiplied")):
        kind="shape"
        m=re.search(r"shapes cannot be multiplied\s*\((\d{1,8})x(\d{1,8}) and (\d{1,8})x(\d{1,8})\)",low)
        if m:detail["dimensions"]=[int(v) for v in m.groups()]
        else:
            m=re.search(r"size of tensor a \((\d{1,8})\) must match the size of tensor b \((\d{1,8})\)",low)
            if m:detail["dimensions"]=[int(v) for v in m.groups()]
    elif "quantized" in low and any(x in low for x in ("unsupported","not implemented","not supported")):kind="quant"
    elif status and status.startswith("CUBLAS"):kind="cublas"
    elif status and status.startswith("CUDNN"):kind="cudnn"
    elif typ in WEIGHTS:kind="weights"
    elif typ in ("ImportError","ModuleNotFoundError"):kind="dependencies"
    elif typ in ("FileNotFoundError","PermissionError"):kind="file"
    else:kind="runtime" if typ=="RuntimeError" else "other"
    return kind,typ,detail


def trace_frames(exc):
    out=[];tb=exc.__traceback__
    while tb:
        f=tb.tb_frame;module=f.f_globals.get("__name__","")
        if module=="__main__" and f.f_code.co_filename.replace("\\","/").rsplit("/",1)[-1]=="worker.py":module="worker"
        elif module not in MODULES:
            root=module.partition(".")[0] if isinstance(module,str) else ""
            module=root if root in LIB_MODULES else ""
        if module in MODULES:
            func=f.f_code.co_name
            out.append([module,func if func in FUNCTIONS else "other",tb.tb_lineno])
        tb=tb.tb_next
    # Keep the deepest public frames; do not inspect chained private text.
    return out[-10:]


def memory():
    # Do not initialize CUDA or allocate memory just to diagnose an error.
    torch=sys.modules.get("torch")
    if torch is None:return {}
    values={}
    try:
        if not torch.cuda.is_initialized():return {}
    except Exception:return {}
    with contextlib.suppress(Exception):
        free,total=torch.cuda.mem_get_info()
        values.update(free_mib=int(free)//1048576,total_mib=int(total)//1048576)
    for name,fn in (("allocated_mib","memory_allocated"),("reserved_mib","memory_reserved"),("peak_mib","max_memory_allocated")):
        with contextlib.suppress(Exception):values[name]=int(getattr(torch.cuda,fn)())//1048576
    return {k:v for k,v in values.items() if 0<=v<=2**24}


def record(exc):
    kind,typ,detail=classify(exc)
    return dict(v=1,phase=PHASE,kind=kind,type=typ,detail=detail,frames=trace_frames(exc),memory=memory())


# Recognize only established worker labels; never preserve arbitrary output
# as a phase name, including private strings after a prefix.
STAGE_PHASES={
    "CUDA setup":"startup","CUDA dependencies":"dependencies","image":"image",
    "H3 image VAE load":"h3_vae_load","H3 image text encoder load":"h3_text_load",
    "H3 image conditioning":"h3_conditioning","H3 source VAE encode":"h3_source_encode",
    "H3 image denoiser load":"h3_model_load","H3 sampler execute":"h3_sampling",
    "H3 image VAE decode":"h3_vae_decode","H3 image output":"h3_output",
    "H3 conditioning":"h3_conditioning","H3 sampling":"h3_sampling","sampling":"h3_sampling",
    "H3 decoding":"h3_vae_decode","decoding":"h3_vae_decode","conditioning":"h3_conditioning",
    "Qwen pipeline load":"qwen_load","Qwen sampler execute":"qwen_sampling",
    "MAGI2 setup":"magi_setup","MAGI-2 conditioning":"magi_conditioning",
    "MAGI-2 sampling":"magi_sampling","MAGI-2 decoding":"magi_decode",
}

def safe_phase(line,prior="startup"):
    if not isinstance(line,bytes) or not line.startswith(b"SG_STAGE ") or len(line)>128:return prior
    try:label=line[9:].decode("ascii")
    except UnicodeError:return prior
    if label in STAGE_PHASES:return STAGE_PHASES[label]
    if re.fullmatch(r"(?:weights|cached|assembling|download) [A-Za-z0-9_.-]{1,48}",label):return "weights"
    return prior

def exit_record(status,phase):
    # A negative subprocess returncode is a signal. Do not infer OOM from
    # SIGKILL/137 or from a missing record: that would be speculation.
    if type(status) is not int or not -127<=status<=255:return None
    d={"signal":-status} if status<0 else {"exit_code":status}
    return dict(v=1,phase=phase if phase in PHASES else "startup",kind="worker_exit",
                type="ProcessExit",detail=d,frames=[],memory={})


def valid(record):
    def integer(n,lo=0,hi=2**24):return type(n) is int and lo<=n<=hi
    try:
        if (type(record) is not dict or set(record)!={"v","phase","kind","type","detail","frames","memory"}
            or type(record["v"]) is not int or record["v"]!=1 or record["phase"] not in PHASES
            or record["kind"] not in MESSAGES or record["type"] not in CLASSES):return None
        d=record["detail"];m=record["memory"];f=record["frames"]
        if type(d) is not dict or set(d)-{"status","requested_mib","dtypes","dimensions","signal","exit_code"}:return None
        if record["kind"]=="worker_exit":
            if record["type"]!="ProcessExit" or f or m or not (set(d)=={"signal"} and integer(d["signal"],1,127) or set(d)=={"exit_code"} and integer(d["exit_code"],0,255)):return None
        elif "signal" in d or "exit_code" in d or record["type"]=="ProcessExit":return None
        if "status" in d and d["status"] not in STATUS:return None
        if "requested_mib" in d and (record["kind"]!="oom" or not integer(d["requested_mib"],1)):return None
        if "dtypes" in d and (record["kind"]!="dtype" or type(d["dtypes"]) is not list or len(d["dtypes"])!=2 or any(v not in DTYPES for v in d["dtypes"])):return None
        if "dimensions" in d and (record["kind"]!="shape" or type(d["dimensions"]) is not list or len(d["dimensions"]) not in (2,4) or any(not integer(v,0,99999999) for v in d["dimensions"])):return None
        if type(m) is not dict or set(m)-MEM_FIELDS or any(not integer(v) for v in m.values()):return None
        if type(f) is not list or len(f)>10 or any(type(a) is not list or len(a)!=3 or a[0] not in MODULES or a[1] not in FUNCTIONS or not integer(a[2],1,10**7) for a in f):return None
        return record
    except (TypeError,ValueError,KeyError):return None


def wire(row):
    if valid(row) is None:return None
    body=json.dumps(row,ensure_ascii=True,separators=(",",":"),sort_keys=True).encode("ascii")
    return PREFIX+body if len(body)+len(PREFIX)<=MAX_BYTES else None


def parse(line):
    if not isinstance(line,bytes) or not line.startswith(PREFIX) or len(line)>MAX_BYTES:return None
    try:return valid(json.loads(line[len(PREFIX):]))
    except (ValueError,UnicodeError,RecursionError):return None


def emit(exc):
    try:
        event=wire(record(exc))
        if event:print(event.decode("ascii"),flush=True)
    except Exception:
        # Diagnostic collection must not replace the original failure.
        pass


def summary(r):
    text=PHASES[r["phase"]]+" · "+MESSAGES[r["kind"]]+" ("+r["type"]+")"
    d=r["detail"]
    if "status" in d:text+=" · "+d["status"]
    if "dtypes" in d:text+=" · "+" → ".join(d["dtypes"])
    if "dimensions" in d:text+=" · dims "+",".join(map(str,d["dimensions"]))
    if "requested_mib" in d:text+=" · 请求分配 "+str(d["requested_mib"])+" MiB"
    if "signal" in d:text+=" · signal "+str(d["signal"])
    if "exit_code" in d:text+=" · exit "+str(d["exit_code"])
    return text


def lines(r):
    yield "错误诊断 · "+summary(r)
    if r["memory"]:
        yield "CUDA failure memory · "+" · ".join(k.replace("_mib","")+" "+str(v)+" MiB" for k,v in sorted(r["memory"].items()))
    hints={
        "oom":"降低画幅或使用已验证的大显存设备，重新核对后再试；不会自动改卡或重跑。",
        "cuda_alloc":"检查显存、CUDA运行环境和上方调用位置；分配失败本身不能证明显存已耗尽。",
        "dtype":"核对当前模型、计算精度与失败算子；不要自动替换权重。",
        "shape":"检查模型、编码器、参考输入和上方张量尺寸；不要自动缩放或丢弃参考。",
        "kernel_image":"核对GPU架构与CUDA/PyTorch构建的兼容性。",
        "cuda_driver":"请核对节点驱动与 PyTorch 及加速扩展各自的 CUDA 版本。",
        "sdpa":"核对当前PyTorch注意力内核及张量类型/形状。",
        "runtime":"具体异常未匹配已知类别；请保留上方阶段、调用位置及显存数据，不要盲目重试。",
        "worker_exit":"只有退出状态与最后安全阶段可核实；不能由信号或退出码推断显存不足，检查节点系统日志。",
    }
    if r["kind"] in hints:yield "诊断建议 · "+hints[r["kind"]]
    for module,func,line in r["frames"]:
        yield "CUDA traceback · "+module+":"+str(line)+" · "+func
