"""Frame-domain director controls, no model, provider or user project."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jobs
import pipeline
import storyboard as sb
import storyboard_queue as queue


class DirectorTests(unittest.TestCase):
    def test_directed_split_has_one_spoken_line_no_repeat_local_and_cloud(self):
        shot={"index":0,"title":"Scene","model":"h3","pass":False,"slice":False,
              "params":{"mode":"t2v","seconds":48,"prompt":"scene","seed":23},
              "directorWindows":["The print darkens.","She watches.","She says: <d>[Chinese] 是你。</d>"]}
        for remote in (True,False):
            parts=queue.split_entry(queue.normalize_entry(shot,0),remote)
            self.assertEqual(len(parts),4)
            line=" ".join(p["params"]["prompt"] for p in parts)
            self.assertEqual(line.count("darkens"),1)
            self.assertEqual(line.count("是你。"),1)
            self.assertTrue(parts[-1]["params"]["prompt"].endswith("是你。</d>"))
            self.assertTrue(all("directorWindows" not in p["params"] and p["model"]=="h3" for p in parts))
            self.assertEqual(sum(p["params"]["seconds"] for p in parts),48)
        explicit=dict(shot,params=dict(shot["params"],longform={"window":243,"overlap":22}))
        parts=queue.split_entry(queue.normalize_entry(explicit,0),False)
        self.assertEqual(len(parts),1)
        text=parts[0]["params"]["prompt"]
        self.assertEqual(len(text.split(" || ")),6)
        self.assertEqual((text.count("darkens"),text.count("是你。")),(1,1))
        explicit["params"]["seconds"]=1201
        parts=queue.split_entry(queue.normalize_entry(explicit,0),False)
        text=" ".join(p["params"]["prompt"] for p in parts)
        self.assertEqual((text.count("darkens"),text.count("是你。")),(1,1))
        self.assertAlmostEqual(sum(p["params"]["seconds"] for p in parts),1201)
        for bad in (None,[],["a","b",""],["a","b","c||d"],["a",{},3]):
            with self.assertRaises(ValueError):
                queue.normalize_entry(dict(shot,directorWindows=bad),0)

    def test_window_colour_applies_only_to_correlated_images(self):
        import longform
        x=bytes(range(40,200))
        source=[x,bytes([128])*len(x),bytes([128])*len(x)]
        self.assertFalse(longform.grade_filter(source,source))
        other=[x[::-1],*source[1:]]
        self.assertFalse(longform.grade_filter(source,other))
        exposed=[bytes(n+14 for n in x),*source[1:]]
        self.assertTrue(longform.grade_filter(source,exposed).startswith("lutyuv="))

    def test_return_frame_only_looks_back_inside_this_batch(self):
        e={"index":3,"title":"Return","model":jobs.FL,"pass":False,"slice":False,"carry":"auto",
           "params":{"mode":"t2v","seconds":4,"prompt":"The same woman","seed":42},"frameSource":0}
        self.assertEqual(queue.normalize_entry(e,2)["frameSource"],0)
        for bad in [True,-1,2,4,"0",None]:
            with self.assertRaises(ValueError):queue.normalize_entry(dict(e,frameSource=bad),2)
        with self.assertRaises(ValueError):queue.normalize_entry(dict(e,carry="off"),2)

    def test_path_contract(self):
        path=[100,50,50,120,70,30,10,95,1]
        shot={"index":0,"title":"Test","model":"test","pass":False,"slice":False,
              "params":{"mode":"t2v","seconds":31,"prompt":"Stay still","seed":23},"reframe":path}
        pieces=queue.split_entry(queue.normalize_entry(shot,0),False)
        self.assertGreater(len(pieces),1)
        self.assertTrue(all(p["reframe"]==path and "reframe" not in p["params"] for p in pieces))
        for bad in [None,[],path[:-1],path[:-1]+[True],path[:-1]+["0"],path[:-1]+[2],
                    path[:6]+[80,80,0],path[:6]+[95,93,1],[90]+path[1:],[250]+path[1:]]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                queue.normalize_entry(dict(shot,reframe=bad),0)
        for edit in [{"pass":True},{"exact":{}}]:
            with self.assertRaises(ValueError):queue.normalize_entry(dict(shot,**edit),0)

    @unittest.skipUnless(shutil.which("ffmpeg"),"requires ffmpeg")
    def test_coordinates_and_audio(self):
        def ff(*args):
            return subprocess.check_output(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",*args])
        with tempfile.TemporaryDirectory() as tmp,patch.object(jobs,"HISTORY",Path(tmp)):
            folder=Path(tmp)/"20270101-000000-abcddcba"
            folder.mkdir()
            name=folder.name+".mp4"
            src=folder/"video.mp4"
            # At 200% the left crop sees black, right crop sees white. Use a
            # linear greyscale ramp to check subpixel interpolation at midpoint.
            ff("-f","lavfi","-i","nullsrc=size=320x180:r=25:d=1,geq=lum='16+219*X/W':cb=128:cr=128",
               "-f","lavfi","-i","sine=f=550:r=48000:d=1","-c:a","aac","-c:v","libx264","-crf","10",src)
            path=[200,0,50,200,100,50,25,75,1]
            target=Path(jobs.video_file(sb.reframe_clip(name,path)))
            self.assertEqual(json.loads((target.parent/"job.json").read_text())["reframe"],path)
            self.assertEqual(pipeline.probe(src),pipeline.probe(target))
            def audio(f):return ff("-i",f,"-map","0:a:0","-c","copy","-f","adts","pipe:1")
            self.assertEqual(audio(src),audio(target))
            pixels=ff("-i",target,"-vf","extractplanes=y,crop=1:1:160:90","-pix_fmt","gray","-f","rawvideo","pipe:1")
            self.assertEqual(len(pixels),25)
            for i,expect in [(0,71),(6,71),(12,126),(18,180),(24,180)]:
                self.assertAlmostEqual(pixels[i],expect,delta=4)
            self.assertTrue(all(b>=a-2 for a,b in zip(pixels,pixels[1:])))
            self.assertTrue(src.is_file())
