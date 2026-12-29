"""No GPU, credentials, downloads or external datasets needed."""
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch

import cuda_optim as opt
import cuda_reuse as reuse
import cloud_bridge

try:
    import torch
except ImportError:
    torch=None


def qwen(**kw):
    s=dict(mode="image",image_engine="generate",steps=20,quantize=4,compute_precision="default",low_ram=True)
    s.update(kw)
    return opt.plan(s,{},{"qwen":{}},1)


class CUDAPlan(unittest.TestCase):
    def test_quant_and_cache_policy(self):
        for bits,target in [(4,"NF4"),(6,"INT8"),(8,"INT8"),("none","none")]:
            policy=qwen(quantize=bits,step_cache_ratio=.25)
            self.assertEqual((policy["quant"],policy["ratio"]),(target,.25))
            self.assertTrue(policy["offload"])
        weak=qwen(image_strength=.7,step_cache_ratio=.4)
        self.assertEqual((weak["steps"],weak["ratio"]),(6,0))
        edit=qwen(image_engine="edit",use_kv_cache=True,use_step_cache=True,edit_strength=.5)
        self.assertEqual(edit["steps"],10)
        self.assertTrue(edit["similar"])
        self.assertFalse(qwen(image_engine="edit",use_kv_cache=True,use_step_cache=True,edit_strength=.4)["similar"])
        self.assertIn("6-bit → bitsandbytes INT8",opt.describe(qwen(quantize=6),20)[0])

    def test_limited_cards(self):
        cfg=dict(kind="h3",mode="int8",dtype="BF16",int8_weights=True,retain=False,reuse_blocked=False,reuse="")
        t4=opt.for_gpu(cfg,"T4")
        self.assertEqual(opt.model_options(t4,NS(float16="fp16")),{"dtype":"fp16"})
        self.assertNotIn("TF32",opt.describe(t4,4,True))
        for gpu in ("L4","T4"):
            self.assertTrue(opt.for_gpu(qwen(low_ram=False),gpu)["offload"])
        self.assertEqual(opt.for_gpu(cfg,"G4")["dtype"],"BF16")
        self.assertTrue(cloud_bridge.matches_gpu("G4","NVIDIA RTX PRO 6000 Blackwell"))
        self.assertFalse(cloud_bridge.matches_gpu("L4","NVIDIA L40S"))
        self.assertFalse(cloud_bridge.matches_gpu("T4","T40"))

    def test_video_safety(self):
        s=dict(mode="ref2v",steps=20,sampler="euler",reuse="denoise")
        weights=dict(base=dict(file="h3_int8_convrot.safetensors"))
        item=opt.plan(s,dict(metal_mode="int8"),weights,2)
        self.assertTrue(item["retain"] and item["int8_weights"])
        self.assertEqual(opt.estimate_reuse(20,2),9)
        self.assertEqual(opt.estimate_reuse(20,4),14)
        self.assertFalse(opt.plan(s,dict(metal_mode="original"),weights,4)["retain"])
        for change in [dict(steps=4),dict(sampler="lcm"),dict(pika="euler"),dict(swap={"count":50}),
                       dict(flash=True),dict(pi=4),dict(control=True),dict(cfg=2)]:
            with self.assertRaises(ValueError):opt.plan(dict(s,**change),{},weights,2)

    def test_counters(self):
        with patch.object(cloud_bridge,"REPORT",{}):
            for text in ("CUDA window 3 7.18s peak 14.23GiB","CUDA H3 denoise reused 9/20",
                         "CUDA H3 denoise reused 9/20","SG_PREVIEW example","unknown string"):
                cloud_bridge.record_compute(text)
            self.assertEqual(cloud_bridge.REPORT,{"windows":[dict(index=3,seconds=7.18,peak_allocated_gib=14.23)],
                                                 "cuda":["CUDA H3 denoise reused 9/20"]})

    def test_model_cache_memory_pressure(self):
        G=1024**3
        backend=Mock()
        backend.cuda.mem_get_info.return_value=(65*G,80*G)
        backend.cuda.memory_reserved.return_value=backend.cuda.memory_allocated.return_value=1
        job=dict(parts=[dict(cuda=dict(retain=True))],weights=dict(base=dict(size=22*G)))
        pool=opt.WindowModels(job,backend,lambda _:None)
        loader=Mock(side_effect=[object(),object()])
        first=pool.get("denoiser",loader)
        self.assertIs(first,pool.get("denoiser",loader))
        loader.assert_called_once()
        mm=Mock()
        pool.release_if_needed(mm)
        mm.unload_all_models.assert_not_called()
        backend.cuda.mem_get_info.return_value=(3*G,80*G)
        pool.release_if_needed(mm)
        mm.unload_all_models.assert_called_once()
        self.assertFalse(pool.enabled or pool.objects)
        self.assertIsNot(first,pool.get("denoiser",loader))
        self.assertFalse(opt.WindowModels(job,backend,lambda _:None).enabled)

    def test_precision_is_scoped_and_respects_layer_constraints(self):
        compatible=NS(quant_format="int8_tensorwise",_full_precision_mm=True,can_use_quantized_matmul=lambda _:True)
        full=NS(quant_format="int8_tensorwise",_full_precision_mm=True,can_use_quantized_matmul=lambda _:False)
        layers=[compatible,full,NS(quant_format=None)]
        model=NS(model=NS(diffusion_model=NS(modules=lambda:layers)),load_device="cuda")
        ops=NS(get_disabled_quant_formats=lambda device:set())
        with patch.dict(sys.modules,{"comfy":NS(ops=ops),"comfy.ops":ops}):
            with opt.precision(model,{"mode":"int8"},lambda msg:None):
                self.assertFalse(compatible._full_precision_mm)
                self.assertTrue(full._full_precision_mm)
            self.assertTrue(compatible._full_precision_mm)
            compatible._full_precision_mm=False
            with self.assertRaises(RuntimeError):
                with opt.precision(model,{"mode":"quality"},lambda msg:None):
                    self.assertTrue(compatible._full_precision_mm)
                    raise RuntimeError("cancel")
            self.assertFalse(compatible._full_precision_mm)

    def test_quant_config_components(self):
        fake={"diffusers":NS(BitsAndBytesConfig=NS),"transformers":NS(BitsAndBytesConfig=NS),
              "diffusers.quantizers":NS(PipelineQuantizationConfig=NS)}
        with patch.dict(sys.modules,fake):
            for quant in ("NF4","INT8"):
                components=opt.quant_config(quant,"dtype").quant_mapping
                self.assertEqual(set(components),{"transformer","text_encoder"})
                for cfg in components.values():
                    if quant=="NF4":
                        self.assertEqual(cfg.bnb_4bit_compute_dtype,"dtype")
                        self.assertTrue(cfg.load_in_4bit)
                    else:self.assertTrue(cfg.load_in_8bit)

    def test_quant_fallback(self):
        factory=Mock()
        fake=Mock()
        fake.cuda.is_bf16_supported.return_value=True
        fake.cuda.OutOfMemoryError=MemoryError
        fake.bfloat16="torch.bfloat16"
        events=[]
        with patch("importlib.util.find_spec",return_value=None):
            pipe,dtype=opt.load_qwen(factory,"local",qwen(),fake,events.append)
        self.assertTrue(any("fallback" in e for e in events))
        self.assertEqual(dtype,"torch.bfloat16")
        self.assertNotIn("quantization_config",factory.from_pretrained.call_args.kwargs)
        self.assertTrue(factory.from_pretrained.call_args.kwargs["local_files_only"])
        pipe.enable_model_cpu_offload.assert_called_once()

    def test_no_skip_at_endpoints(self):
        self.assertEqual(reuse.skip_steps([1,.5,0],.4),set())
        for n in range(10,81):
            steps=reuse.skip_steps([1/(i+1) for i in range(n)]+[0],.25)
            self.assertEqual(len(steps),round(n*.25))
            self.assertFalse(steps.intersection({0,n-1}))


@unittest.skipIf(torch is None,"run with the installed PyTorch environment")
class TensorReuse(unittest.TestCase):
    def test_h3_core_and_velocities(self):
        class Model(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.evaluations=0
                self.blocks=0
            def _run_blocks(self,x):
                self.blocks+=1
                return x.add_(2)
            def _forward(self,x,timestep,context,transformer_options,**kw):
                self.evaluations+=1
                level=float(timestep)/1000
                recomputed=self._run_blocks(x[0].clone())
                return [recomputed+level,torch.ones_like(x[1])*reuse.audio_sigma(level,12,3)]
        net=Model()
        levels=torch.linspace(1,0,21)
        for kind,count,blocks in (("denoise",11,11),("core",20,6)):
            net.evaluations=net.blocks=0
            records=[]
            with reuse.h3_sampling(net,kind,levels,records.append):
                for i,sigma in enumerate(levels[:-1]):
                    data=[torch.ones(2),torch.ones(3)]
                    result=net._forward(data,1000*sigma,None,{})
                    value=levels[0] if kind=="denoise" and i==1 else sigma
                    self.assertAlmostEqual(float(result[0][0]),3+float(value),places=5)
                    self.assertAlmostEqual(float(result[1][0]),reuse.audio_sigma(float(value),12,3),places=5)
            self.assertEqual((net.evaluations,net.blocks),(count,blocks))
            self.assertNotIn("_forward",vars(net))
            self.assertNotIn("_run_blocks",vars(net))
            self.assertIn(str(20-blocks)+"/20",records[-1])

    def test_interruption_and_extra_call(self):
        net=Mock()
        net._forward=Mock(return_value=[torch.ones(1),torch.ones(1)])
        original=net._forward
        levels=torch.linspace(1,0,11)
        events=[]
        with self.assertRaisesRegex(RuntimeError,"stop"):
            with reuse.h3_sampling(net,"denoise",levels,events.append):
                for level in (1.,1.,.9):
                    net._forward([torch.ones(1),torch.ones(1)],torch.tensor(level*1000),None,{})
                raise RuntimeError("stop")
        self.assertIs(net._forward,original)
        self.assertEqual(original.call_count,3)

    def test_first_block_and_ratio_are_per_branch(self):
        class Block(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.calls=0
            def forward(self,hidden_states):
                self.calls+=1
                return hidden_states+1
        class Model(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.transformer_blocks=torch.nn.ModuleList([Block(),Block(),Block()])
            def forward(self,hidden_states,kv_cache_mode,**kw):
                if kv_cache_mode=="extract":
                    hidden_states=torch.cat([torch.zeros_like(hidden_states),hidden_states],dim=1)
                for block in self.transformer_blocks:hidden_states=block(hidden_states=hidden_states)
                return (hidden_states,)
        for edit in (False,True):
            model=Model()
            pipe=NS(transformer=model,scheduler=NS(sigmas=torch.linspace(1,0,21)))
            plan=qwen(image_engine="edit",use_kv_cache=True,use_step_cache=True) if edit else qwen(step_cache_ratio=.25)
            state=reuse.ImageSteps(pipe,plan,lambda _:None)
            keys=[object(),object()]
            with state.install():
                for i in range(20):
                    for branch in range(2):
                        x=torch.ones(1,4,3)*branch
                        y=model(hidden_states=x,kv_cache=keys[branch],kv_cache_mode="extract" if i==0 else "cached",
                                return_dict=False)[0][:,-4:]
                        self.assertTrue(torch.equal(y,x+3))
                    state.progress(pipe,i,None,{})
            self.assertEqual(state.hits,34 if edit else 10)
            self.assertEqual(model.transformer_blocks[0].calls,40 if edit else 30)
            self.assertEqual(model.transformer_blocks[-1].calls,6 if edit else 30)
            for block in [model,*model.transformer_blocks]:self.assertNotIn("forward",vars(block))

    def test_signal_change_forces_recompute(self):
        cache=reuse.Residual()
        x=torch.ones(2,4)
        cache.save(x,x+2)
        self.assertTrue(torch.equal(cache.predict(x),x+2))
        self.assertIsNone(cache.predict(2*x))
        cache.save(2*x,2*x+4)
        self.assertTrue(torch.equal(cache.predict(2*x),2*x+5))
        self.assertIsNone(cache.predict(x[0]))
