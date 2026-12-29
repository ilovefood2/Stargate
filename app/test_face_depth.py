"""CPU-only integration using synthetic frames; no hub requests or app changes."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import face_depth
import jobs
import model_paths
import pipeline as g
import swap


class Depth(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(face_depth.dimensions(1920,1080),(518,294))
        self.assertEqual(face_depth.dimensions(128,128),(518,518))
        with self.assertRaises(ValueError):face_depth.dimensions(9000,500)
        with self.assertRaises(ValueError):face_depth.process(None,None,128,128,2881,None)

    def test_plan(self):
        base=dict(swap_engine="metal",source_video="v",ref_images=["f"],prompt="edit",
                  face_depth=True,face_blur=6,swap_end=4)
        folder=Path("/mock-depth")
        with patch.object(swap,"probe",return_value=(dict(width=640,height=480),4,False)), \
             patch.object(model_paths,"read",return_value={}),patch.object(model_paths,"path",return_value=folder), \
             patch.object(model_paths,"inspect") as inspect,patch.object(jobs,"PY",Path(sys.executable)):
            data=swap.plan(base.copy(),str)
            inspect.assert_called_once_with("depth",folder)
            self.assertEqual((data["depth"],data["blur"]),(folder,6))
            for options in (dict(face_blur=0),dict(face_blur=7),dict(face_depth="true"),dict(swap_engine="viggle")):
                with self.assertRaises(ValueError):swap.plan(dict(base,**options),str)
            self.assertNotIn("depth",swap.plan(dict(base,face_depth=False),str))
            self.assertEqual(inspect.call_count,1)

    def test_worker_launch(self):
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)
            params=dict(width=160,height=128,count=5,blur=6,depth=tmp/"model")
            w,h=face_depth.dimensions(160,128)
            with patch.object(g,"check_stop") as stop,patch.object(g,"room"),patch.object(g,"run") as run, \
                 patch("resource_guard.Budget") as budget:
                (tmp/"depth.gray").write_bytes(bytes(w*h*5))
                stream=swap.depth_pass(params,tmp,tmp/"guide.mp4")
                self.assertEqual(stream,(tmp/"depth.gray",w,h))
                command,env,guard=run.call_args.args
                self.assertEqual(command[0],jobs.PY)
                self.assertEqual(command[-1],tmp/"faces.gray")
                self.assertEqual(env["HF_HUB_OFFLINE"],"1")
                self.assertIs(guard,budget.return_value)
                stop.assert_called_once()


@unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Needs FFmpeg")
class Blend(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.src=self.tmp/"guide.mp4"
        ctx=contextlib.redirect_stdout(io.StringIO())
        ctx.__enter__();self.addCleanup(ctx.__exit__,None,None,None)
        g.ff("-f","lavfi","-i","color=black:s=160x128:r=24","-frames:v","5","-c:v","libx264",self.src)
        (self.tmp/"faces.gray").write_bytes((bytes([255])*40*32)*2+bytes(40*32)+(bytes([255])*40*32)*2)

    def test_strength_and_blank_mask(self):
        depth=self.tmp/"depth.gray"
        depth.write_bytes(bytes([198])*80*64*5)
        for strength in (1,3,6):
            out=self.tmp/f"test{strength}.mp4"
            params=dict(width=160,height=128,count=5,blur=strength,depth=self.tmp/"model",auto_mask=True)
            with patch.object(swap,"depth_pass",return_value=(depth,80,64)):
                swap.composite(params,self.tmp,self.src,None,out)
                raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-pix_fmt","gray","-f","rawvideo","-"],
                                             env=g.CLEAN)
                self.assertAlmostEqual(raw[64*160+80],198*strength/6,delta=4)
                self.assertLess(raw[(2*128+64)*160+80],5)
                self.assertAlmostEqual(raw[(4*128+64)*160+80],198*strength/6,delta=4)

    def test_ellipse_and_crop(self):
        depth=self.tmp/"depth.gray"
        depth.write_bytes(bytes([200])*80*64*5)
        params=dict(width=160,height=128,count=5,blur=4,depth=self.tmp/"model",
                    ellipse=(50,50,25,25),face_crop=True,crop_size=384,window=90,
                    source=self.src,start=0,audio="mute",prompts=["demo"])
        dest=self.tmp/"out"
        dest.mkdir()
        def renderer(part,work,tmp):
            self.assertEqual((part["width"],part["height"]),(384,384))
            # Identity pass-through makes the depth guide visible at the result.
            shutil.copyfile(part["videos"][0][0],work/"native.mp4")
        with patch.object(swap,"depth_pass",return_value=(depth,80,64)) as worker:
            swap.render({"swap":params},dest,self.tmp,renderer)
            worker.assert_called_once()
        raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(dest/"native.mp4"),"-pix_fmt","gray",
                                     "-f","rawvideo","-"],env=g.CLEAN)
        self.assertEqual(len(raw),160*128*5)
        self.assertLess(raw[64*160+10],5)
        self.assertAlmostEqual(raw[64*160+80],200*4/6,delta=8)

    @unittest.skipUnless(os.environ.get("STARGATE_TEST_DEPTH_CPU")=="1","Optional local Torch/Transformers test")
    def test_cpu_local_safetensors(self):
        # A tiny untrained network exercises the real pinned API, not visual quality.
        os.environ.update(TRANSFORMERS_OFFLINE="1",HF_HUB_OFFLINE="1",HF_HUB_DISABLE_PROGRESS_BARS="1")
        import torch
        from transformers import DepthAnythingConfig,DepthAnythingForDepthEstimation,Dinov2Config
        torch.set_num_threads(2)
        backbone=Dinov2Config(image_size=112,hidden_size=16,num_hidden_layers=4,num_attention_heads=2,
                              mlp_ratio=2,out_indices=[1,2,3,4],reshape_hidden_states=False)
        config=DepthAnythingConfig(backbone_config=backbone,reassemble_hidden_size=16,
                                    neck_hidden_sizes=[8,8,16,16],fusion_hidden_size=8,head_hidden_size=4)
        folder=self.tmp/"weights"
        DepthAnythingForDepthEstimation(config).save_pretrained(folder,safe_serialization=True)
        model_paths.inspect("depth",folder)
        gray=self.tmp/"output.gray"
        subprocess.run([sys.executable,"-IBu",face_depth.__file__,folder,self.src,gray,"160","128","5",
                        self.tmp/"faces.gray"],check=True,env={**g.CLEAN,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1"})
        data=gray.read_bytes()
        w,h=face_depth.dimensions(160,128)
        self.assertEqual(len(data),5*w*h)
        self.assertGreater(min(data[:w*h]),0)
        self.assertEqual(data[2*w*h:3*w*h],bytes(w*h))


if __name__=="__main__":unittest.main()
