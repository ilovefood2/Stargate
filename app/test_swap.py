"""End-to-end FFmpeg checks with a stand-in renderer. No models or GPU needed."""
import contextlib
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import jobs
import pipeline as g
import swap


class Geometry(unittest.TestCase):
    def test_orientation_and_pixel_aspect(self):
        video=dict(width=720,height=576,sample_aspect_ratio="16:15",side_data_list=[{"rotation":-90}])
        self.assertEqual(swap.canvas(video,480),(480,640))
        w,h=swap.canvas(dict(width=3840,height=1600),736)
        self.assertLessEqual(w*h,1344*768)
        self.assertAlmostEqual(w/h,2.4,delta=.04)

    def test_window_boundaries(self):
        for limit in swap.WINDOWS:
            for n in (5, limit-1,limit,limit+1,2*limit,2880):
                received=0
                for start,rendered,used,skip in swap.windows(n,limit):
                    self.assertEqual(start+skip,received)
                    self.assertEqual((rendered-5)%17,0)
                    self.assertLessEqual(used,rendered)
                    self.assertLessEqual(rendered,limit)
                    received+=used-skip
                self.assertEqual(received,n)

    def test_small_windows_preserve_full_guide(self):
        self.assertIn(73,swap.WINDOWS)
        windows=list(swap.windows(331,73))
        self.assertEqual([start for start,*_ in windows],[0,68,136,204,272])
        self.assertEqual(sum(used-skip for _,_,used,skip in windows),331)
        self.assertEqual(max(render for _,render,_,_ in windows),73)

    def test_preset_curves(self):
        for name,steps,tail in (("25",25,.111),("turbo8",8,.461538)):
            levels=list(map(float,swap.preset_curve(name,steps).split(",")))
            self.assertEqual(len(levels),steps+1)
            self.assertTrue(all(a>b for a,b in zip(levels,levels[1:])))
            self.assertEqual((levels[0],levels[-2],levels[-1]),(1,tail,0))
        self.assertIsNone(swap.preset_curve("pika",6))
        self.assertIsNone(swap.preset_curve("20",20))
        with self.assertRaises(ValueError):swap.preset_curve("25",20)

    def test_renderer_arguments(self):
        s=dict(mode="ref2v",prompt="demo",images=[],videos=[],sounds=[],full_ref=True,
               save_latent="save",continue_latent="old",overlap=5,
               extra_loras=[("first",.5),("second",-.12)])
        with tempfile.TemporaryDirectory() as tmp, patch.object(g,"model_view"), patch.object(g,"run") as run:
            jobs.metal(s,Path(tmp),Path(tmp))
            env=run.call_args[0][1]
            for key,value in dict(SAVE_LATENT="save",CONTINUE_LATENT="old",OVERLAP="5",FULL_REF="1",
                                  EXTRA_LORA0="first",EXTRA_LORA1="second",EXTRA_STRENGTH1="-0.12").items():
                self.assertEqual(env["STARGATE_RENDER_"+key],value)


@unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN['PATH']),"FFmpeg unavailable")
class Guide(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.out=self.tmp/"result"
        self.out.mkdir()
        self.src=self.tmp/"source.mp4"
        self.mute_stdout=contextlib.redirect_stdout(io.StringIO())
        self.mute_stdout.__enter__()
        self.addCleanup(self.mute_stdout.__exit__,None,None,None)
        g.ff("-f","lavfi","-i","testsrc2=s=320x240:r=30:d=5","-f","lavfi","-i","sine=f=220:d=5",
             "-c:v","libx264","-c:a","aac",self.src)
        self.params=dict(swap_engine="metal",ref_images=["image"],source_video=str(self.src),short_edge=480,
                         swap_end=4.5,swap_start=.25,swap_audio="source",swap_window=90,prompt="one || two")
        self.parts=[]

    def fake(self,part,work,tmp):
        self.parts.append(part)
        source=part["videos"][0][0]
        self.assertEqual(int(g.probe(source)[0]["nb_frames"]),part["frames"])
        if "save_latent" in part:Path(part["save_latent"]).touch()
        if part["continue_latent"]:self.assertTrue(part["continue_latent"].is_file())
        g.ff("-i",source,"-f","lavfi","-i","sine=f=400:d=5","-c:v","copy","-c:a","aac",
             "-t",str(part["frames"]/24),work/"native.mp4")

    def render(self):
        plan=swap.plan(self.params,str)
        videos=[(self.src,None)]+[(src,None) for src in self.params.get("swap_videos",[])]
        swap.render({"swap":plan,"videos":videos,"sounds":self.params.get("swap_sounds",[])},self.out,self.tmp,self.fake)
        native=self.out/"native.mp4"
        info,length,sound=g.probe(native)
        self.assertEqual(int(info["nb_frames"]),plan["count"])
        self.assertEqual((info["width"],info["height"]),(640,480))
        self.assertEqual(sound,plan["audio"]!="mute")
        g.export(native,self.out/"video.mp4","native",plan["count"]/24)
        self.assertEqual(native.read_bytes(),(self.out/"video.mp4").read_bytes())

    def test_source_audio_and_overlap(self):
        self.params.update(steps=25,swap_preset="25",swap_videos=[str(self.src)]*3,swap_sounds=[str(self.src)])
        self.render()
        for p in self.parts:
            self.assertEqual(len(p["sigmas"].split(",")),26)
            self.assertEqual(len(p["videos"]),4)
            self.assertEqual(p["sounds"],[str(self.src)])
        self.assertEqual([(p["prompt"],p["overlap"],p["frames"]) for p in self.parts],
                         [("one",0,90),("two",5,22)])
        self.assertTrue(all(p["soundtrack"].is_file() for p in self.parts))

    def test_mask_and_partial_audio(self):
        mask=self.tmp/"alpha.pgm"
        mask.write_bytes(b"P5\n8 8\n255\n"+(b"\xff"*4+b"\0"*4)*8)
        self.params.update(swap_audio="part",audio_in=.1,audio_out=.4,swap_mask="file",mask_file=str(mask))
        self.render()

    def test_ellipse_with_new_audio(self):
        self.params.update(swap_audio="generate",swap_end=1,prompt="test",swap_mask="ellipse",mask_ellipse=[50,50,25,42])
        self.render()
        pixels=(self.tmp/"ellipse.pgm").read_bytes().split(b"\n",3)[-1]
        self.assertEqual((pixels[0],pixels[120*320+160]),(0,255))

    def test_board_pads_short_selected_source_without_extending_range(self):
        self.params.update(swap_engine="viggle",swap_start=4.75,swap_end=5,pad_short_source=True,prompt="Move")
        plan=swap.plan(self.params,str)
        self.assertEqual((plan["count"],plan["source_span"]),(90,.25))
        guide=swap.prepare_source(plan,self.tmp)
        info,length,audio=g.probe(guide)
        self.assertEqual(int(info["nb_frames"]),90)
        self.assertTrue(audio)
        self.assertAlmostEqual(length,3.75,places=2)

    def test_silent_short_clip(self):
        self.params.update(swap_audio="mute",swap_end=.50,prompt="test")
        self.render()

    def test_fit_exports(self):
        clip=self.tmp/"vertical.mp4"
        g.ff("-i",self.src,"-t","0.5","-vf","transpose=clock,fps=24","-c:v","libx264",clip)
        for quality,expected in (("fit24",12),("fit60",30)):
            dest=self.out/(quality+".mp4")
            g.export(clip,dest,quality,.5)
            info,_,has_audio=g.probe(dest)
            self.assertEqual((info["width"],info["height"]),(1080,1440))
            self.assertTrue(has_audio)
            self.assertEqual(int(info["nb_frames"]),expected)

    def test_invalid_options(self):
        for override in [dict(swap_videos=["x"]*4),dict(swap_start=5),dict(swap_end=.26),dict(prompt="a||b||c"),
                         dict(swap_audio="part",audio_out=7),dict(ref_images=[]),dict(face_blur=7),
                         dict(swap_engine="viggle",swap_pins=[104])]:
            with self.subTest(override=override), self.assertRaises(ValueError):
                swap.plan(dict(self.params,**override),str)


if __name__=="__main__":unittest.main()
