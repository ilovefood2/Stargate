"""Synthetic H3 steering-vector tests. No checkpoint or GPU required."""
import json
import math
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import advanced
import jobs
import model_paths as mp
import model_scan as scan


def save(path,mode,values,kind="BF16",family="MiniMax H3",width=5376):
    path.parent.mkdir(parents=True,exist_ok=True)
    key=next(k for k,v in mp.DIAL_NAMES.items() if v==mode)
    vec=values+[0.]*(width-len(values))
    if kind=="BF16":
        body=b"".join(struct.pack("<f",v)[2:] for v in vec)
    else:
        body=struct.pack("<"+str(width)+("e" if kind=="F16" else "f"),*vec)
    row={"shape":[width],"dtype":kind,"data_offsets":[0,len(body)]}
    raw=json.dumps({key:row,"__metadata__":{"model_family":family}}).encode()
    path.write_bytes(struct.pack("<Q",len(raw))+raw+body)
    return path


class DialTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        for key,value in (("CONFIG",self.root/"config"),("RT",self.root),("ROOT",self.root),
                          ("WEIGHTS",self.root/"weights"),("MODELS",self.root/"models")):
            setting=patch.object(mp,key,value)
            self.addCleanup(setting.stop)
            setting.start()
        self.folder=self.root/"ComfyUI"/"models"
        base=self.folder/"loras"/"dials"
        self.a=save(base/"side.safetensors","pre",[2,-1])
        self.b=save(base/"warm.safetensors","pre",[3,1],"F16")
        self.c=save(base/"film.safetensors","post",[2,1],"F32")
        cfg=dict(models=scan.snapshot(str(self.folder)))
        self.cfg=cfg
        self.ids={item["label"]:id for id,item in mp.dial_options(cfg).items()}
        self.raw=[dict(id=self.ids["side"],strength=0,hold=True),
                  dict(id=self.ids["warm"],strength=1),dict(id=self.ids["film"],strength=-.5)]
        self.plan=advanced.dial_plan(self.raw,cfg)

    def test_roles_and_isolation(self):
        self.assertEqual(len(self.ids),3)
        self.assertEqual({q["slot"] for q in scan.discover(self.a.parent)["items"]},{"dials"})
        self.assertEqual(list(scan.entries(self.cfg)),[])
        self.assertEqual(len(list(scan.entries(self.cfg,dials=True))),3)
        self.assertEqual(len(mp.describe(self.cfg)["models"]["dials"]),3)
        self.assertEqual(mp.dial_vector(self.a)[1][:2],(2,-1))
        self.assertFalse(mp.dial_options({}))
        self.assertEqual(advanced.dial_plan(self.raw,self.cfg),self.plan)

    def test_hold_and_signed_shifts(self):
        result=dict(advanced.dial_shifts(self.plan))
        for x,y in zip(result["pre"][:2],[1,2]):self.assertAlmostEqual(x,y)
        self.assertEqual(result["post"][:2],[-1,-.5])
        self.assertTrue(all(x==0 for x in result["post"][2:]))
        self.plan[0]["hold"]=False
        self.assertEqual(dict(advanced.dial_shifts(self.plan))["pre"][:2],[3,1])

    def test_validation(self):
        invalid=dict(self.raw[0],strength=float("nan"))
        for entries in ([invalid],[dict(self.raw[0],hold=1)],[dict(id="unknown")],self.raw*2,
                        [dict(self.raw[0],path=str(self.a))],[dict(self.raw[0],strength=6)]):
            with self.assertRaises(ValueError):advanced.dial_plan(entries,self.cfg)
        for params in (dict(family="Other"),dict(width=12),dict(kind="U16")):
            with self.assertRaises(ValueError):mp.dial_vector(save(self.a,"pre",[1.],**params))
        with self.assertRaises(ValueError):mp.dial_vector(save(self.a,"pre",[math.nan]))
        save(self.a,"post",[1])
        with self.assertRaises(ValueError):list(advanced.dial_shifts(self.plan))

    def test_model_route(self):
        data=dict(mode="t2v",steps=20,seconds=1,seed=1,width=640,height=384,sampler_name="euler",
                  prompt="Waves",dials=self.raw)
        model=self.root/"model.gguf"
        model.write_bytes(b"synthetic")
        defaults={k:model for k in ("fl2va","clip","video","audio")}
        with patch.dict(mp.DEFAULTS,defaults),patch.object(mp,"read",return_value=self.cfg):
            out=jobs.resolve(dict(params=data,model=jobs.FL))
            self.assertEqual(out["backend"],"mps")
            self.assertEqual(out["dials"],self.plan)
            for adapter in (jobs.PI4,jobs.PIKA):
                with self.assertRaisesRegex(ValueError,"Dial"):
                    jobs.resolve(dict(params=dict(data,lora_name=adapter),model=jobs.FL))
            self.assertEqual(jobs.resolve(dict(params=dict(data,dials=[]),model=jobs.FL))["backend"],"metal")

    def test_real_tensor_hooks(self):
        try:import torch
        except ImportError:self.skipTest("requires the optional local PyTorch environment")
        layers=NS(condition_proj=torch.nn.Identity(),token_refiner=torch.nn.Identity())
        model=NS(model=NS(diffusion_model=layers))
        x=torch.zeros(1,4,5376)
        def run():
            return layers.token_refiner(layers.condition_proj(x)*2)
        actual=advanced.with_dials(model,self.plan,torch,run)
        self.assertTrue(torch.allclose(actual[:,:,:2],torch.tensor([1.,3.5])))
        self.assertEqual(torch.count_nonzero(run()).item(),0)
        with self.assertRaises(ValueError):advanced.with_dials(model,self.plan,torch,lambda:None)
        self.assertEqual(torch.count_nonzero(run()).item(),0)
        with self.assertRaises(RuntimeError):
            advanced.with_dials(model,self.plan,torch,lambda:(_ for _ in ()).throw(RuntimeError()))
        self.assertEqual(torch.count_nonzero(run()).item(),0)


if __name__=="__main__":unittest.main()
