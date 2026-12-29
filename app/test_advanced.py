"""Use temporary inputs only. This suite never runs a diffusion model."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import advanced
import pipeline
import studio_server


class AdvancedTests(unittest.TestCase):
    def test_temporal_anchors(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            source=folder/"src.mp4"
            pipeline.ff("-f","lavfi","-i","color=black:size=160x128:r=24",
                        "-f","lavfi","-i","anullsrc=r=48000:cl=stereo:d=1",
                        "-vf","drawbox=color=white:t=fill:enable='eq(n,21)'",
                        "-frames:v","22","-c:v","libx264","-c:a","aac",source)
            for n in (6,20):
                path=folder/f"out{n}.mp4"
                pipeline.export(source,path,"native",n/24,keep_end=True)
                video,seconds,sound=pipeline.probe(path)
                self.assertTrue(sound)
                self.assertEqual(int(video["nb_frames"]),n)
                data=pipeline.sp.check_output(["ffmpeg","-loglevel","error","-i",path,
                    "-vf","scale=1:1","-pix_fmt","gray","-f","rawvideo","-"],env=pipeline.CLEAN)
                self.assertLess(data[0],20)
                self.assertGreater(data[-1],235)

    def test_reuse(self):
        s=dict(backend="metal",sampler="euler",steps=25)
        advanced.reuse({"reuse":"core"},s)
        self.assertEqual(s["reuse"],"core")
        for extra in (dict(steps=6),dict(flash=True),dict(sampler="heun"),dict(swap=True)):
            with self.assertRaises(ValueError):
                advanced.reuse({"reuse":"denoise"},dict(s,**extra))

    def test_guides(self):
        p=dict(cfg=1.5,negative_prompt="blur",guides=[dict(path="a"*32+".png",frame=4)])
        s=dict(mode="ref2v",seconds=1,frames=39)
        self.assertTrue(advanced.configure(p,s,{},str))
        self.assertEqual(s["guides"],p["guides"])
        self.assertEqual(s["negative_prompt"],"blur")
        for params in (p,dict(p,cfg=1),dict(p,guides=[dict(path="b"*32+".png",frame=24)]),
                       dict(p,guides=[dict(path="c"*32+".wav",frame=6)])):
            with self.assertRaises(ValueError):
                advanced.configure(params,s,{},str)

    def test_control(self):
        ctrl=dict(mode="hint",hint="b"*32+".png",strength=1,start=0,end=.6,edges=True)
        s=dict(mode="t2v",seconds=1,frames=39)
        with patch.object(advanced.mp,"path",return_value=Path("weight")),patch.object(advanced.mp,"inspect"):
            self.assertTrue(advanced.configure({"control":ctrl},s,{},str))
            self.assertTrue(s["control"]["edges"])
            with self.assertRaises(ValueError):
                advanced.configure({"control":dict(ctrl,mode="mask")},s,{},str)

    def test_refiner(self):
        p=dict(refine=dict(ratio=2,strength=.4))
        s=dict(backend="metal",sampler="euler",width=512,height=288)
        with patch.object(advanced.mp,"path",return_value=Path("weight")),patch.object(advanced.mp,"inspect"):
            advanced.refine(p,s,{})
            self.assertEqual(s["refine"]["width"],1024)
            for attrs in (dict(width=2048),dict(swap=True),dict(lora="any")):
                with self.assertRaises(ValueError):advanced.refine(p,dict(s,**attrs),{})

    def test_template_storage(self):
        with tempfile.TemporaryDirectory() as d, patch.object(studio_server,"RT",Path(d)):
            row={"name":"镜头","prompt":"take 1"}
            self.assertEqual(studio_server.templates(),{"items":[]})
            studio_server.templates(dict(items=[row]))
            for rows in ([row,row],[dict(row,name=" ")],[dict(row,model="../file")]):
                with self.assertRaises(ValueError):studio_server.templates(dict(items=rows))
            self.assertEqual(studio_server.templates(),{"items":[row]})
