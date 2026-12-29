"""Preview-only queue path with generated test patterns and no user inputs."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jobs
import pipeline as g
import swap


@unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"No FFmpeg")
class Preview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.dest=self.root/"job"
        self.dest.mkdir()
        self.key="a"*32+".mp4"
        output=contextlib.redirect_stdout(io.StringIO())
        output.__enter__();self.addCleanup(output.__exit__,None,None,None)
        g.ff("-f","lavfi","-i","color=black:s=320x240:r=24:d=1","-f","lavfi","-i","sine=f=200:d=1",
             "-c:v","libx264","-c:a","aac",self.root/self.key)
        self.base=dict(mode="face_preview",source_video=self.key,swap_start=.25,swap_end=.75,short_edge=480)

    def execute(self,**options):
        data=dict(params=dict(self.base,**options))
        record=self.dest/"job.json"
        with patch.object(jobs,"UPLOADS",self.root),patch.object(jobs,"catalog",side_effect=AssertionError), \
             patch.object(jobs,"metal",side_effect=AssertionError):
            self.assertEqual(jobs.resolve(data)["backend"],"face_preview")
            record.write_text(json.dumps(data["params"]))
            jobs.work(data,self.dest)
        row=json.loads(record.read_text())
        output=self.dest/"video.mp4"
        info,dur,audio=g.probe(output)
        self.assertTrue(audio)
        self.assertEqual((int(info["nb_frames"]),info["width"],info["height"]),(12,row["width"],row["height"]))
        self.assertAlmostEqual(dur,.5)
        self.assertFalse(list(self.dest.glob(".scratch-*")))
        return row

    def test_ellipse(self):
        row=self.execute(swap_mask="ellipse",mask_ellipse=[50,50,25,25],prompt="ignore",finish_op="ignore")
        self.assertNotIn("prompt",row)
        self.assertNotIn("finish_op",row)
        self.assertFalse(row["face_tracked"])
        self.assertTrue(row["face_overlay"])
        rgb=subprocess.check_output(["ffmpeg","-v","error","-i",str(self.dest/"video.mp4"),"-frames:v","1",
                                     "-pix_fmt","rgb24","-f","rawvideo","-"],env=g.CLEAN)
        offset=3*(240*640+320)
        self.assertGreater(rgb[offset+1],90)
        self.assertLess(rgb[1],10)

    def test_crop(self):
        row=self.execute(swap_mask="ellipse",mask_ellipse=[50,50,20,30],face_crop=True,crop_size=512,face_blur=2)
        self.assertFalse(row["face_overlay"])
        self.assertEqual((row["width"],row["height"]),(512,512))

    def test_gaps(self):
        real=g.run
        def run(args,*rest,**kw):
            if Path(args[0]).name!="StargateFaces":return real(args,*rest,**kw)
            full=bytes([255])*160*120
            args[2].write_bytes(full*2+bytes(len(full)*3)+full*6+bytes(len(full)))
        with patch.object(g,"run",run):
            row=self.execute()
        self.assertEqual(row["swap_mask"],"faces")
        self.assertEqual(row["face_gaps"],[[2,5],[11,12]])
        self.assertTrue(row["face_tracked"])

    def test_paths(self):
        with patch.object(jobs,"UPLOADS",self.root):
            for override in (dict(source_video="../file.mp4"),dict(swap_mask="file",mask_file="/etc/hosts"),
                             dict(source_video=None),dict(swap_start=2)):
                with self.subTest(override=override),self.assertRaises(ValueError):
                    jobs.resolve(dict(params=dict(self.base,**override)))


if __name__=="__main__":unittest.main()
