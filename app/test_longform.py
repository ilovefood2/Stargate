"""Synthetic windows only. No real model inference or user media."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pipeline as g
import longform


class LongformTests(unittest.TestCase):
    def prepare(self, count=721, mode="t2v", prompt="go", limit=243, overlap=39):
        s=dict(mode=mode,backend="metal",seed=2147483647,seconds=count/24,prompt=prompt)
        p=dict(longform=dict(window=limit,overlap=overlap),duration_mode="manual")
        longform.configure(s,p)
        return s,p

    def test_windows_and_anchors(self):
        for mode in ("t2v","flf2v","i2v","ref2v"):
            for limit in longform.WINDOWS:
                for overlap in longform.OVERLAPS:
                    for count in (361,362,363,482,720,721,14399,14400):
                        s,p=self.prepare(count,mode,limit=limit,overlap=overlap)
                        parts=s["longform"]["parts"]
                        self.assertEqual(p["length"],s["frames"])
                        self.assertLessEqual(p["seconds"],600)
                        self.assertEqual(s["frames"],sum(end-skip for _,_,end,skip in parts))
                        if mode=="flf2v":
                            self.assertEqual(parts[-1][1],parts[-1][2])
                        else:
                            self.assertEqual(p["length"],count)
                        cursor=0
                        for start,frames,end,skip in parts:
                            self.assertEqual(start+skip,cursor)
                            self.assertTrue(skip<end<=frames<=limit and frames%17==5)
                            cursor=start+end

    def test_preflight_errors(self):
        for invalid in (dict(prompt="a || b"),dict(prompt="a|| "),dict(count=14401),
                        dict(count=100),dict(limit=999),dict(overlap=66)):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                self.prepare(**invalid)
        with self.assertRaises(ValueError):
            longform.configure(dict(mode="i2v",backend="mps"), dict(longform=dict(window=141)))
        with self.assertRaises(ValueError):
            longform.configure(dict(mode="t2v",backend="metal",seconds=35,prompt="x"),
                               dict(longform=dict(window=141,overlap=5,follow=True)))

    @unittest.skipUnless(shutil.which("node"),"needs node")
    def test_ui_matches_backend(self):
        js=(Path(__file__).parent/"ui"/"longform.js").read_text()
        for mode in ("flf2v","ref2v"):
            s,p=self.prepare(721,mode)
            proc=subprocess.run(["node"], input=js+
                f'\nconsole.log(JSON.stringify(longVideo.timeline(721/24,243,39,{json.dumps(mode=="flf2v")})))',
                check=True,capture_output=True,text=True)
            out=json.loads(proc.stdout)
            self.assertEqual(out["total"],p["length"])
            self.assertEqual(out["ranges"],[dict(start=a+b,to=a+z,frames=n) for a,n,z,b in s["longform"]["parts"]])

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"needs ffmpeg")
    def test_follow_source(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root=Path(folder)
            src=root/"source.mp4"
            g.ff("-f","lavfi","-i","testsrc2=size=128x96:r=24","-f","lavfi","-i","sine=frequency=500",
                 "-t","17","-c:v","libx264","-c:a","aac",src)
            s=dict(mode="ref2v",backend="metal",seconds=16.5,seed=4,prompt="track",
                   videos=[(src,src),("style",None)],soundtrack=src)
            p=dict(longform=dict(window=243,overlap=39,follow=True))
            longform.configure(s,p)
            a,n,end,skip=s["longform"]["parts"][1]
            part=dict(s)
            longform._part(s,part,a,n,root)
            self.assertEqual(int(g.probe(part["videos"][0][0])[0]["nb_frames"]),n)
            self.assertEqual(part["videos"][1],("style",None))
            self.assertTrue(g.probe(part["videos"][0][1])[2])
            self.assertAlmostEqual(g.probe(part["soundtrack"])[1],n/24+.125,places=4)
            s["seconds"]=18
            with self.assertRaises(ValueError):
                longform.configure(s,p)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"needs ffmpeg")
    def test_fake_native_render_and_audio(self):
        calls=[]
        def stub(s,dest,work):
            if calls:
                self.assertEqual(s["continue_latent"].read_text(),"test")
            calls.append(s)
            if s.get("save_latent"):
                s["save_latent"].write_text("test")
            g.ff("-f","lavfi","-i","color=red:s=96x64:r=24","-f","lavfi","-i","sine=frequency=400",
                 "-t",str(s["frames"]/24),"-c:v","libx264","-c:a","aac",dest/"native.mp4")
        for mode in ("flf2v","t2v"):
            calls.clear()
            with tempfile.TemporaryDirectory() as folder, patch.object(g,"room"),contextlib.redirect_stdout(io.StringIO()):
                root=Path(folder)
                s,p=self.prepare(390,mode,prompt="opening || closing")
                s.update(preview_file=str(root/"preview.jpg"))
                if mode=="flf2v":
                    s.update(first="first",last="last")
                longform.render(s,root,root,stub)
                self.assertEqual(len(calls),2)
                if mode=="flf2v":
                    self.assertEqual(calls[0]["first"],"first")
                    self.assertEqual(calls[1]["last"],"last")
                self.assertNotIn("last",calls[0])
                self.assertNotIn("first",calls[1])
                self.assertEqual(calls[1]["overlap"],39)
                self.assertEqual(calls[1]["seed"],0)
                self.assertEqual(calls[1]["prompt"],"closing")
                self.assertEqual(calls[1]["preview_file"],s["preview_file"])
                self.assertFalse(list(root.glob("tail*")))
                info,duration,audio=g.probe(root/"native.mp4")
                self.assertEqual(int(info["nb_frames"]),p["length"])
                self.assertAlmostEqual(duration,p["seconds"],places=4)
                self.assertTrue(audio)
