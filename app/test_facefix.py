"""Synthetic masks, source videos and replacement renderer. No models required."""
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import facefix
import pipeline as g
import swap


class Coordinates(unittest.TestCase):
    def test_track(self):
        self.assertEqual(facefix.bounds(bytes([0,0,1,0,0,255,0,0]),4,2),(4,0,12,8))
        self.assertIsNone(facefix.bounds(bytes(8),4,2))
        boxes=[None,(0,0,80,80),None,(320,160,400,240),None]
        side,x,y=facefix.track(boxes,400,240)
        self.assertEqual(side,128)
        self.assertEqual((x[1],y[1],x[3],y[3]),(0,0,272,112))
        self.assertTrue(all(v%2==0 for v in x+y))
        with self.assertRaises(ValueError):facefix.track([None],400,240)
        with self.assertRaises(ValueError):facefix.track([(0,0,260,80)],400,240)
        self.assertLess(len(facefix.expression(list(range(360)))),11000)

    def test_validation(self):
        p=dict(swap_engine="metal",source_video="video",ref_images=["id"],prompt="demo",swap_mask="faces")
        with patch.object(swap,"probe",return_value=(dict(width=640,height=480),20,False)):
            for options in (dict(source_video=None),dict(swap_mask="file"),dict(face_crop="false"),
                            dict(mask_feather=41),dict(mask_grow=17),dict(mask_invert=1),dict(crf=99),
                            dict(face_crop=True,swap_end=15.2),dict(face_crop=True,crop_size=480,swap_end=1),
                            dict(face_crop=True,swap_mask="off",swap_end=1)):
                with self.subTest(options=options),self.assertRaises(ValueError):
                    swap.plan(dict(p,**options),str)
            muted=dict(p,swap_end=20.03,swap_audio="source")
            result=swap.plan(muted,str)
            self.assertEqual(muted["swap_end"],20)
            self.assertEqual(muted["swap_audio"],result["audio"])
            self.assertEqual(result["audio"],"mute")


@unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"No FFmpeg")
class Paste(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.source=self.tmp/"src.mp4"
        self.out=self.tmp/"out"
        self.out.mkdir()
        ctx=contextlib.redirect_stdout(io.StringIO())
        ctx.__enter__()
        self.addCleanup(ctx.__exit__,None,None,None)
        g.ff("-f","lavfi","-i","color=black:s=640x480:r=24:d=1","-f","lavfi","-i","sine=f=230:d=1",
             "-c:v","libx264","-c:a","aac",self.source)

    def run_swap(self,**extras):
        params=dict(swap_engine="metal",source_video=str(self.source),ref_images=["identity"],
                    prompt="demo",swap_audio="source",crf=12,**extras)
        plan=swap.plan(params,str)
        def fake(part,work,tmp):
            w,h=part["width"],part["height"]
            self.assertEqual((w,h),(384,384) if plan.get("face_crop") else (640,480))
            guide=g.probe(part["videos"][0][0])[0]
            self.assertEqual((guide["width"],guide["height"]),(w,h))
            self.assertEqual(part["images"],["identity"])
            g.ff("-f","lavfi","-i",f"color=white:s={w}x{h}:r=24","-frames:v",str(part["frames"]),
                 "-c:v","libx264",work/"native.mp4")
        def run(args,*a,**k):
            if Path(args[0]).name!="StargateFaces":return real(args,*a,**k)
            with (self.tmp/"faces.gray").open("wb") as file:
                for i in range(24):
                    row=bytes(160)
                    if i!=12:
                        x=10+5*i
                        row=bytes(x)+bytes([255])*16+bytes(144-x)
                    file.write(bytes(160*50)+row*20+bytes(160*50))
        real=g.run
        with patch.object(g,"run",run):
            swap.render(dict(swap=plan,images=["identity"],width=640,height=480),self.out,self.tmp,fake)
        movie=self.out/"native.mp4"
        info,_,audio=g.probe(movie)
        self.assertEqual((info["width"],info["height"],int(info["nb_frames"]),audio),(640,480,24,True))
        data=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-i",str(movie),"-an",
                                      "-pix_fmt","gray","-f","rawvideo","-"],env=g.CLEAN)
        return lambda i,x,y=240:data[(i*480+y)*640+x]

    def test_moving_mask(self):
        value=self.run_swap(swap_mask="faces",face_crop=True,crop_size=384,face_target="largest")
        for i in range(24):
            x=72+20*i
            self.assertLess(value(i,8),10)
            if i==12:self.assertLess(value(i,x),10)
            else:
                self.assertGreater(value(i,x),240)
                self.assertLess(value(i,x+44),10)
                self.assertGreater(value(i,x-20),240)

    def test_static_ellipse(self):
        value=self.run_swap(swap_mask="ellipse",mask_ellipse=[50,50,25,26],face_crop=True,crop_size=384,face_blur=2)
        self.assertLess(value(11,100),10)
        self.assertGreater(value(11,320),240)

    def test_reverse_matte(self):
        value=self.run_swap(swap_mask="faces",mask_grow=16,mask_feather=4,mask_invert=True)
        self.assertGreater(value(0,6),240)
        self.assertLess(value(0,76),10)
        self.assertLess(value(0,30),10)
        self.assertGreater(value(12,300),240)


if __name__=="__main__":unittest.main()
