"""Offline VACE tests. Only metadata, synthetic frames, and a simulated node."""
from pathlib import Path
import importlib.util
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud, colab_workbench as wb, jobs, model_paths as mp, pipeline as g
import ssh_node, ssh_runner, video_models as v, video_worker as worker

HAVE_MEDIA=all(importlib.util.find_spec(m) is not None for m in ("imageio_ffmpeg","PIL"))


class Vace(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir=Path(d.name).resolve()
        self.media=lambda name:str(self.dir/name)
        self.cfg=dict(provider="hyperstack",profile="workbench",gpu="H100",index=0,
                      node_id="fixture",cache=True,minutes=60,rate=0)
        self.link=dict(uuid="fixture",target=dict(address="fixture",port=22))
        for ctx in (patch.object(ssh_node,"saved",return_value=dict(cards=[dict(uuid="fixture",gpu="H100",total=81920)])),
                    patch.object(ssh_node,"lookup",return_value=self.link),
                    patch.object(ssh_node,"key_ready",return_value=True),
                    patch.object(ssh_node,"storage_preflight",return_value=dict(ready=True,free=300<<30)),
                    patch.object(cloud,"status",return_value=dict(installed={"hyperstack":True})),
                    patch.dict(cloud.PENDING,{},clear=True),
                    patch.dict(mp.OPTIONAL,{v.VACE:self.dir/"missing"}),
                    patch.object(mp,"read",return_value={})):
            ctx.start();self.addCleanup(ctx.stop)

    def body(self,mode="t2v",**opts):
        return dict(model=v.VACE,cloud=self.cfg.copy(),params=dict(
            dict(mode="diffusers_video",vace_mode=mode,resolution="preview",steps=50,seconds=1,seed=42,
                 prompt="test",negative_prompt="flicker",guidance=4.5,conditioning_scale=.85),**opts))

    def test_cloud_review_independent_of_missing_local_weights(self):
        local=v.local_status()[v.VACE]
        self.assertTrue(local["local"])
        self.assertFalse(local["ready"])
        body=self.body(resolution="720",seconds=5)
        with self.assertRaisesRegex(ValueError,"缺少权重") as failure:v.resolve(self.body(),self.media)
        self.assertEqual(str(failure.exception),local["reason"])
        self.assertIn(str(self.dir/"missing"),local["reason"])
        with patch.object(v,"local_status",side_effect=AssertionError("cloud checked Mac")):
            review=cloud.prepare(body,self.media)
            self.assertEqual(review["download"],75.14)
            self.assertEqual(review["negative"],"flicker")
            self.assertEqual(review["cloud"]["provider"],"hyperstack")
            self.assertIn("VACE",review["model"])
            approved,_=cloud.consume(review["ticket"])
            s=jobs.resolve(approved)
        self.assertEqual(s["model"],v.VACE)
        self.assertEqual((s["frames"],s["width"],s["height"]),(81,1280,720))
        manifest=ssh_runner.capacity_manifest(s["weights"])[0]
        self.assertEqual(manifest["size"],75143348273)
        self.assertEqual(len(manifest["members"]),28)
        self.assertTrue(s["cloud"]["cache"])
        self.assertEqual(s["local_files"],{})
        with self.assertRaises(ValueError):cloud.consume(review["ticket"])

    def test_reject_wrong_inputs_and_platform(self):
        for mode,opts in [("flf2v",dict(image_path="a.png")),("i2v",{}),("t2v",dict(image_path="a.png")),
                          ("ref2v",dict(refs={})),("ref2v",dict(refs=dict(images=["a.png"]*4))),
                          ("ref2v",dict(refs=dict(videos=[dict(video="a.mov",audio="x.wav")]))),
                          ("ref2v",dict(refs=dict(videos=[{}]*3))),("ref2v",dict(refs=dict(audios=["x.wav"]))),
                          ("viggle",{}),("t2v",dict(guidance=float("nan"))),("t2v",dict(conditioning_scale=3))]:
            with self.subTest(mode=mode,opts=opts),self.assertRaises(ValueError):
                v.resolve(self.body(mode,**opts),self.media,self.cfg)
        for cfg in [dict(self.cfg,tela={"model":"h3"}),dict(provider="deepinfra")]:
            with self.assertRaises(ValueError):cloud.prepare(dict(self.body(),cloud=cfg),self.media)
        s=v.resolve(self.body(),self.media,self.cfg)
        data=v.part(s,None)
        self.assertEqual(worker.validate(data),v.VACE)
        with self.assertRaises(ValueError):worker.validate(dict(data,vace_mode="i2v",pictures=["../input0.png"]))
        with self.assertRaises(ValueError):worker.validate_license_packet({"weights":v.weights("wan21")},v.VACE)

    def media_files(self):
        for name,color in [("a","red"),("b","blue")]:
            g.ff("-f","lavfi","-i",f"color={color}:s=96x160","-frames:v","1",self.dir/(name+".png"))
        for name,color in [("guide","green"),("mask","white")]:
            g.ff("-f","lavfi","-i",f"color={color}:s=96x160:r=24","-f","lavfi","-i","anullsrc",
                 "-t","1.5","-c:v","libx264","-c:a","aac",self.dir/(name+".mp4"))

    def test_guide_packet_and_change_detection(self):
        self.media_files()
        refs=dict(images=["a.png","b.png"],videos=[dict(video="guide.mp4"),dict(video="mask.mp4")])
        body=self.body("ref2v",refs=refs)
        s=v.resolve(body,self.media,self.cfg)
        review=v.review(s)
        self.assertIn("Mask"," ".join(review["uploads"]))
        self.assertEqual(len(review["photos"]),2)
        stamp=wb.stamp(s)
        batch=wb.Packet(s,self.dir,stamp)
        part=v.part(s,batch)
        self.assertEqual(worker.validate(part),v.VACE)
        for entry in part["clips"]:
            info,duration,audio=g.probe(self.dir/entry)
            self.assertEqual((info["width"],info["height"],int(info["nb_frames"])),(320,192,17))
            self.assertFalse(audio)
        if HAVE_MEDIA:
            args=worker.vace_conditions(part,self.dir)
            self.assertEqual(len(args["reference_images"]),2)
            self.assertEqual(len(args["video"]),len(args["mask"]))
            self.assertEqual(args["mask"][0].getpixel((0,0)),(255,255,255))
        batch.parts=[part];batch.write()
        with zipfile.ZipFile(self.dir/"input.zip") as z:
            self.assertIn("video_worker.py",z.namelist())
            packet=json.loads(z.read("job.json"))
            worker.validate_license_packet(packet,v.VACE)
            self.assertNotIn(str(self.dir),str(packet))
            self.assertNotIn("guide.mp4",str(packet))
            self.assertFalse(any(path.endswith(".safetensors") for path in z.namelist()))
        (self.dir/"mask.mp4").write_bytes(b"changed")
        self.assertNotEqual(stamp,wb.stamp(s))
        with self.assertRaises(ValueError):batch.write()

    @unittest.skipUnless(HAVE_MEDIA,"run with video-mps for Pillow and imageio-ffmpeg")
    def test_keyframe_masks(self):
        self.media_files()
        for mode in ("i2v","flf2v"):
            args=dict(image_path="a.png")
            if mode=="flf2v":args["last_image_path"]="b.png"
            s=v.resolve(self.body(mode,**args),self.media,self.cfg)
            work=self.dir/mode
            work.mkdir()
            part=v.part(s,wb.Packet(s,work,wb.stamp(s)))
            worker.validate(part)
            hints=worker.vace_conditions(part,work)
            self.assertEqual(hints["conditioning_scale"],.85)
            self.assertEqual(len(hints["video"]),17)
            for index in (0,1,16):
                anchored=index==0 or (index==16 and mode=="flf2v")
                self.assertEqual(hints["mask"][index].getpixel((0,0)),(0,0,0) if anchored else (255,255,255))

    def test_mock_cloud_export_preserves_last_frame(self):
        self.media_files()
        s=v.resolve(self.body("flf2v",image_path="a.png",last_image_path="b.png"),self.media,self.cfg)
        def fake(args):
            tmp=args[-1]
            g.ff("-f","lavfi","-i","color=black:s=320x192:r=16",
                 "-vf","drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='eq(n,16)'",
                 "-frames:v","17","-c:v","libx264",tmp/"result0.mp4")
            with zipfile.ZipFile(tmp/"result.zip","x") as z:z.write(tmp/"result0.mp4","result0.mp4")
        original_run=g.run
        with patch.object(g,"run",side_effect=lambda args,*a,**kw:fake(args) if "cloud_bridge.py" in str(args) else original_run(args,*a,**kw)):
            v.render(s,self.dir,wb.stamp(s))
        out=self.dir/"video.mp4"
        info,duration,audio=g.probe(out)
        self.assertEqual(int(info["nb_frames"]),16)
        self.assertFalse(audio)
        pixels=subprocess.check_output(["ffmpeg","-loglevel","error","-i",str(out),"-vf","scale=1:1","-pix_fmt","gray","-f","rawvideo","-"])
        self.assertLess(pixels[0],20)
        self.assertGreater(pixels[-1],230)
