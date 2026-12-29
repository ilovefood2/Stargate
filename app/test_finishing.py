"""Synthetic local clips only. No weights or GPU jobs."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

import finishing as f
import jobs
import materials
import pipeline as g

@unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]), "Requires ffmpeg")
class Edits(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.name="20261201-011111-12345678.mp4"
        folder=self.root/self.name[:-4]
        folder.mkdir()
        self.library=materials.Library(self.root/"assets")
        self.library.folder.mkdir(exist_ok=True)
        for k,v in (("HISTORY",self.root), ("UPLOADS",self.library.folder)):
            change=patch.object(jobs,k,v)
            change.start()
            self.addCleanup(change.stop)
        self.src=folder/"video.mp4"
        f._run("-f","lavfi","-i","testsrc2=s=256x160:r=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
               "-t","2","-pix_fmt","yuv420p","-c:v","libx264","-c:a","aac",self.src)

    def op(self, op, **data):
        return f.handle({"name":self.name,"op":op,**data},self.library)

    def test_frame_scene_and_reject_bad_ids(self):
        self.assertEqual(self.op("info")["fps"],24)
        self.assertEqual(self.op("scenes")["cuts"],[0,2])
        self.assertEqual(self.op("frame",time=2)["path"].split(".")[-1],"png")
        with self.assertRaises(ValueError):self.op("frame",time=-1)
        with self.assertRaises(ValueError):self.op("info",name="../x.mp4")
        with self.assertRaises(ValueError):self.op("speed",speed=9)

    def test_sound_stream_copy_and_new_works(self):
        def digest(path):
            return subprocess.check_output(["ffmpeg","-nostdin","-loglevel","error","-i",str(path),
                "-map","0:v:0","-c:v","copy","-f","hash","-"],env=g.CLEAN)
        track=self.op("audio")["path"]
        for op in ("mute","mix","replace"):
            path=jobs.video_file(self.op(op,track=track,volume=.8)["name"])
            self.assertEqual(digest(self.src),digest(path))
            self.assertEqual(g.probe(path)[2],op!="mute")
        self.assertAlmostEqual(self.op("speed",speed=1.5)["seconds"],2/1.5,delta=.05)
        self.assertTrue(self.op("material")["path"].endswith(".mp4"))

    def test_overshoot_and_overlap(self):
        spec=dict(backend="metal",mode="t2v",seconds=1,width=256,height=160)
        params=dict(finish_op="extend",finish_source=self.name,overlap=22)
        with self.assertRaises(ValueError):f.configure(dict(spec,seconds=15),params)
        f.configure(spec,params)
        self.assertEqual(spec["frames"],56)
        scratch=self.root/"temp"
        scratch.mkdir()
        shutil.copyfile(self.src,self.root/"native.mp4")
        f.complete(spec,self.root,scratch)
        self.assertAlmostEqual(g.probe(self.root/"native.mp4")[1],3,delta=.04)

    def test_dub_keeps_original_picture(self):
        spec=dict(backend="metal",mode="ref2v",seconds=2,videos=[(str(self.src),None)])
        f.configure(spec,dict(finish_op="dub",finish_source=self.name))
        scratch=self.root/"temp"
        scratch.mkdir()
        shutil.copyfile(self.src,self.root/"native.mp4")
        f.complete(spec,self.root,scratch)
        self.assertTrue(spec["dub_copy"])
        self.assertTrue(g.probe(self.root/"native.mp4")[2])
