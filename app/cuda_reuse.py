"""Scoped CUDA inference caches. One sampling pass owns all retained predictions."""
import contextlib
import functools
import math


@contextlib.contextmanager
def override(obj, name, wrapper):
    """Restore the exact instance hook (including Accelerate wrappers) on every exit."""
    had_instance = name in vars(obj)
    original = getattr(obj,name)
    setattr(obj,name,functools.wraps(original)(wrapper(original)))
    try:
        yield
    finally:
        if had_instance:setattr(obj,name,original)
        else:delattr(obj,name)


def same_tensor(a,b):
    return a.shape==b.shape and a.dtype==b.dtype and a.device==b.device


def ratio(now,last,prior):
    if last==prior:return 0.
    return min(2.,max(-2.,(now-last)/(last-prior)))


def audio_sigma(sigma,video_shift,audio_shift):
    return audio_shift*sigma/(video_shift+(audio_shift-video_shift)*sigma)


class H3Reuse:
    """Skip the DiT body, or extrapolate its two raw velocities before H3's mask and audio conversion."""
    def __init__(self,kind,sigmas):
        self.kind=kind
        self.sigmas=sigmas.detach().float().cpu().tolist()
        self.last=self.previous=self.residual=None
        self.index=-1
        self.hits=0
        self.disabled=False

    def wrap_forward(self,forward):
        def run(x,timestep,context,transformer_options,**kw):
            self.index+=1
            i=self.index
            # A different schedule or extra call (e.g. a CFG branch) must not consume stale state.
            if (self.disabled or i>=len(self.sigmas)-1 or len(x)!=2 or
                    not math.isclose(float(timestep.flatten()[0])/1000.,self.sigmas[i],abs_tol=2e-5)):
                self.disabled=True
                return forward(x,timestep,context,transformer_options,**kw)
            if self.kind=="core":return forward(x,timestep,context,transformer_options,**kw)
            sigma=self.sigmas[i]
            audio=audio_sigma(sigma,transformer_options.get("minimax_h3_sigma_shift_video",12.),
                              transformer_options.get("minimax_h3_sigma_shift_audio",3.))
            levels=(sigma,audio)
            if self.last is not None and not all(same_tensor(t,v) for t,v in zip(x,self.last[1])):
                self.previous=self.last=None
            if i%2 and i<len(self.sigmas)-2 and self.last is not None:
                old,velocity=self.last
                self.hits+=1
                if self.previous is None:return list(velocity)
                prior,prev=self.previous
                return [v+(v-p)*ratio(t,a,b) for v,p,t,a,b in zip(velocity,prev,levels,old,prior)]
            result=forward(x,timestep,context,transformer_options,**kw)
            self.previous=self.last
            self.last=levels,tuple(result)
            return result
        return run

    def wrap_blocks(self,blocks):
        def run(h,*args,**kwargs):
            if self.disabled:return blocks(h,*args,**kwargs)
            if self.index%4 and self.index<len(self.sigmas)-2 and self.residual is not None and same_tensor(h,self.residual):
                self.hits+=1
                return h+self.residual
            # Comfy blocks may update h in place. Keep an independent snapshot.
            before=h.clone()
            result=blocks(h,*args,**kwargs)
            self.residual=result-before
            return result
        return run


@contextlib.contextmanager
def h3_sampling(net,kind,sigmas,stage):
    if not kind:
        yield
        return
    reuse=H3Reuse(kind,sigmas)
    with contextlib.ExitStack() as stack:
        if kind=="core":stack.enter_context(override(net,"_run_blocks",reuse.wrap_blocks))
        stack.enter_context(override(net,"_forward",reuse.wrap_forward))
        yield
    if reuse.disabled:stage("CUDA H3 reuse disabled for changed schedule")
    stage(f"CUDA H3 {kind} reused {reuse.hits}/{len(reuse.sigmas)-1}")


def skip_steps(sigmas,ratio):
    """Protect both ends. Reuse on the smallest consecutive changes in the actual noise schedule."""
    n=len(sigmas)-1
    if not ratio or n<10:return frozenset()
    keep=max(1,n//10)
    eligible=range(keep,n-keep)
    return frozenset(sorted(eligible,key=lambda i:abs(sigmas[i]-sigmas[i-1]))[:round(n*ratio)])


class Residual:
    """First-block relative-L1 signal with independent state for each guidance branch."""
    def __init__(self):
        self.signal=self.delta=self.slope=None
        self.age=0
        self.change=0.

    def predict(self,x):
        if self.signal is None or not same_tensor(self.signal,x):return None
        self.age+=1
        self.change+=float((x-self.signal).abs().mean()/(x.abs().mean()+1e-6))
        if not self.change<.12:return None
        prediction=self.delta
        if self.slope is not None:prediction=prediction+self.age*self.slope
        return (x+prediction).to(x.dtype)

    def save(self,x,output):
        delta=output.float()-x
        self.slope=(delta-self.delta)/self.age if self.age and same_tensor(delta,self.delta) else None
        self.signal,self.delta=x,delta
        self.age=0
        self.change=0.


class ImageSteps:
    """A Qwen pipeline invokes the same transformer once or twice per scheduler step."""
    def __init__(self,pipe,opt,stage):
        self.pipe,self.opt,self.stage=pipe,opt,stage
        self.step=0
        self.skips=None
        self.branches={}
        self.active=None
        self.hits=self.calls=0

    def progress(self,_pipe,index,_t,_values):
        self.step=index+1
        self.stage(f"image step {index+1}")
        return {}

    def forward(self,original):
        def run(*args,**kwargs):
            # The pinned Qwen 2.1 pipeline calls with named inputs and a tuple result.
            if args or kwargs.get("return_dict",True) or self.step>=self.opt["steps"]:
                return original(*args,**kwargs)
            mode=kwargs.get("kv_cache_mode")
            kv=kwargs.get("kv_cache")
            if mode=="extract" and self.opt["similar"]:return original(**kwargs)
            key=id(kv) if kv is not None else id(kwargs["encoder_hidden_states"])
            x=kwargs["hidden_states"]
            self.calls+=1
            if self.opt["similar"]:
                if mode!="cached" or kv is None:return original(**kwargs)
                self.active=self.branches.setdefault(key,Residual())
                self.bypass=False
                self.signal=None
                try:return original(**kwargs)
                finally:
                    self.active=None
                    self.signal=None
            if self.skips is None:
                sigmas=self.pipe.scheduler.sigmas.detach().float().cpu().tolist()
                self.skips=skip_steps(sigmas,self.opt["ratio"]) if len(sigmas)==self.opt["steps"]+1 else frozenset()
            previous=self.branches.get(key)
            if mode!="extract" and self.step in self.skips and previous is not None and same_tensor(x,previous[0]):
                self.hits+=1
                return previous
            output=original(**kwargs)
            # Prefill includes the text prefix. Later passes consume just
            # the target tokens, even when the second step is a cache hit.
            self.branches[key]=(output[0][:,-x.shape[1]:],) if mode=="extract" else output
            return output
        return run

    def block(self,index,last):
        def wrap(original):
            def run(*args,**kwargs):
                if self.active is None:return original(*args,**kwargs)
                if self.bypass:
                    return args[0] if args else kwargs["hidden_states"]
                out=original(*args,**kwargs)
                if index==0:
                    self.signal=out.float().clone()
                    if self.step<self.opt["steps"]-1:
                        prediction=self.active.predict(self.signal)
                        if prediction is not None:
                            self.bypass=True
                            self.hits+=1
                            return prediction.to(out.dtype)
                elif index==last and self.signal is not None:
                    self.active.save(self.signal,out)
                return out
            return run
        return wrap

    @contextlib.contextmanager
    def install(self):
        if not self.opt["ratio"] and not self.opt["similar"]:
            yield
            return
        transformer=self.pipe.transformer
        with contextlib.ExitStack() as stack:
            stack.enter_context(override(transformer,"forward",self.forward))
            if self.opt["similar"]:
                blocks=transformer.transformer_blocks
                for i,block in enumerate(blocks):
                    stack.enter_context(override(block,"forward",self.block(i,len(blocks)-1)))
            yield
        self.stage(f"CUDA Qwen reused {self.hits}/{self.calls} passes")
