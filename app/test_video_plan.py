"""Local routing, plan and progress contracts. No hardware or user project required."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import jobs as j
import studio_server as server


class RenderPlan(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base=Path(folder.name)
        model=base/"model.safetensors"
        model.touch()
        refs=["%032x.png"%n for n in range(6)]
        for name in refs:(base/name).touch()
        self.guide=dict(frame=0,path=refs[5])
        self.p=dict(mode="ref2v",refs=dict(images=refs[:5],videos=[],audios=[]),
                    width=1920,height=1088,steps=4,quality="1080",sampler_name="euler",seconds=3,
                    seed=42,prompt="Test",guides=[self.guide])
        for m in (patch.object(j.mp,"read",return_value={}),
                  patch.object(j.mp,"path",return_value=model),
                  patch.object(j,"catalog",return_value=({j.REF:model,j.FL:model},{j.CLIP:model},{},{})),
                  patch.object(j,"UPLOADS",base),patch.object(j,"local",side_effect=lambda p:str(p))):
            m.start()
            self.addCleanup(m.stop)

    def spec(self,**opts):
        return j.resolve(dict(model=j.REF,params=dict(copy.deepcopy(self.p),**opts)))

    def test_guides_with_references(self):
        s=self.spec(ref_pixels=500000,guides=[self.guide,dict(self.guide,frame=61)])
        self.assertEqual((s["width"],s["height"],s["frames"],s["quality"]),(1344,768,73,"1080"))
        self.assertEqual(s["backend"],"metal")
        self.assertEqual(len(s["images"]),5)
        self.assertEqual(s["requested_canvas"],[1920,1088])
        env=j.metal_env(s,Path.cwd())
        self.assertEqual(env["STARGATE_RENDER_GUIDE_FRAME0"],"0")
        self.assertEqual(env["STARGATE_RENDER_GUIDE_FRAME1"],"61")
        self.assertEqual(env["STARGATE_RENDER_GUIDES"],"2")
        self.assertEqual(env["STARGATE_RENDER_REF_PIXELS"],"500000")
        self.assertTrue(env["STARGATE_RENDER_GUIDE_PATH0"].endswith(self.guide["path"]))
        self.assertEqual(self.spec(seconds=5/24)["frames"],22)

    def test_gates(self):
        for opt in [dict(local_render="mps"),dict(sampler_name="res_multistep"),dict(cfg=2),dict(quality="native")]:
            s=self.spec(**opt)
            self.assertEqual((s["backend"],s["width"],s["height"]),("mps",1920,1088))
        for bad in [dict(guides=[self.guide,self.guide]),dict(guides=[dict(self.guide,frame=72)]),
                    dict(ref_pixels=1),dict(ref_pixels=250000,ref_size="max"),dict(ref_pixels=250000,cfg=2)]:
            with self.assertRaises(ValueError):self.spec(**bad)
        for name in (j.FL,"missing"):
            with self.assertRaisesRegex(ValueError,"Ref2VA"):
                j.resolve(dict(model=name,params=self.p.copy()))
        with self.assertRaises(ValueError):j.video_plan(dict(cloud={},params=self.p,model=j.REF))

    def test_canvas(self):
        for w,h in [(1088,1920),(1920,1088),(1440,1440),(2048,1024),(672,384)]:
            x,y=j.fit_canvas(w,h)
            self.assertTrue(x<=w and y<=h and x*y<=1344*768 and x%32==y%32==0)
            self.assertLess(abs(x/y*h/w-1),.04)
        self.assertEqual(j.fit_canvas(672,384),(672,384))

    def test_progress(self):
        t={}
        self.assertTrue(server.stage(t,"INPUT 视觉编码 3/5"))
        server.stage(t,"PROGRESS Qwen vision 12/27")
        self.assertEqual((t["input_stage"],t["step"],t["total"]),("视觉编码 3/5",12,27))
        server.stage(t,"INPUT 关键帧 1/1")
        server.stage(t,"PROGRESS video VAE encoder 4/7")
        self.assertEqual(t["input_stage"],"关键帧 1/1")
        server.stage(t,"PROGRESS denoise 1/4")
        self.assertNotIn("input_stage",t)
