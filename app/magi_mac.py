"""Adapt the isolated FeiHou process to Apple unified memory. No global ComfyUI edits."""
import importlib

def enable(n,torch,model_id=None):
    import psutil
    from comfy import model_management as mm
    if not torch.backends.mps.is_available() or mm.get_torch_device().type!="mps":
        raise RuntimeError("MAGI-2 需要 Apple Silicon MPS")
    store=importlib.import_module("stargate_feihou.engine.store")
    native=importlib.import_module("stargate_feihou.engine.native")
    one=1<<30
    physical=psutil.virtual_memory().total
    limit=min(int(.60*physical),torch.mps.recommended_max_memory()*.86)
    torch.mps.set_per_process_memory_fraction(float(limit/torch.mps.recommended_max_memory()))
    streaming=model_id in ("magi2_int8","magi2_w4a8")
    def hardware(*args,**kwargs):
        vm=psutil.virtual_memory()
        # Two host staging buffers are allocated before the first layer. Do not
        # promise their bytes a second time to the GPU.
        # The sparse planner subtracts its measured host slots separately.
        reserve=(6 if streaming else 10)*one
        free=max(0,int(min(vm.available-reserve,limit-torch.mps.driver_allocated_memory())))
        return n.tiering.Hardware(gpu="Apple MPS",vram_free=free,vram_total=int(limit),
                                  ram_free=vm.available,ram_total=vm.total)
    n.read_hardware=hardware
    n.tiering.BUDGETS=((1,8,4096),(1,4,2048),(1,2,1024))
    import magi_stream
    store.disk.Reader._read=magi_stream.read_into
    if streaming:
        magi_stream.install(n,store,native.model,torch,mm.throw_exception_if_processing_interrupted)
        if magi_stream.metal_decode(store.codec,torch):print("SG_STAGE MAGI-2 Metal packed decode",flush=True)
    # View packed bytes on CPU before transfer, including unaligned columns.
    # e4m3fn is a scale tensor, and fp16 exactly represents its finite values.
    def upload(self,pieces,dtype,shape):
        data=pieces[0] if len(pieces)==1 else torch.cat(pieces)
        if data.storage_offset()%dtype.itemsize:data=data.clone()
        data=data.view(dtype).view(shape)
        if data.dtype==torch.float8_e4m3fn:data=data.to(torch.float16)
        return data.to(self.device)
    def resident(self,group,host):
        return {name:self.upload(*group.locate(host,name)) for name in group.tensors}
    store.Store.upload=upload
    store.Store._to_device=resident
    # The general MPS SDPA kernel crashes with the grouped BF16 sink mask
    # on this macOS build. Use bounded FP32 tiles for the same softmax.
    def attention(q,k,v,heads,scale,options,bias=None):
        keys=k.float().transpose(-1,-2).contiguous()
        values=v.float()
        result=torch.empty_like(q)
        for start in range(0,q.size(-2),128):
            mm.throw_exception_if_processing_interrupted()
            sl=slice(start,start+128)
            scores=(q[...,sl,:].float()@keys)*scale
            if bias is not None:scores+=bias[...,sl,:]
            result[...,sl,:]=scores.softmax(-1)@values
        return result
    attention.takes_bias=lambda options:True
    native.attend=attention
    original_forward=native.model.Attention.forward
    def progress(self,*args,**kwargs):
        options=kwargs.get("transformer_options") or (args[-1] if args and isinstance(args[-1],dict) else {})
        index=options.get("block_index",-1)+1
        if streaming and index%4==0:
            # Drop only reclaimable Metal allocations between layers.
            cached=torch.mps.driver_allocated_memory()-torch.mps.current_allocated_memory()
            if cached>one and (cached>3*one or psutil.virtual_memory().available<10*one):
                torch.mps.empty_cache()
        if index==1 or index>0 and index%5==0:
            print(f"STAGE MAGI-2 · MPS 层 {index}/{n.tiering.LAYERS}",flush=True)
        return original_forward(self,*args,**kwargs)
    native.model.Attention.forward=progress
    # Leave the W4A8 encoder on CPU. MPS cannot store its fp8 group scales.
    # The video network and attention still execute on MPS.
    mm.text_encoder_device=lambda:torch.device("cpu")
    mm.text_encoder_offload_device=lambda:torch.device("cpu")
    print("SG_STAGE MAGI-2 Apple MPS streaming",flush=True)
    return hardware()
