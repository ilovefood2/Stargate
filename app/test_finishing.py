"""Synthetic local clips only. No weights or GPU jobs."""
import json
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

    def test_pair_uses_source_offset_at_original_speed(self):
        source="e"*32+".mp4"
        # Source is red for the trimmed-away second, blue for the next
        # second and green for the last. The work itself is 24 fps.
        f._run("-f","lavfi","-i","color=red:s=160x100:r=30:d=1",
               "-f","lavfi","-i","color=blue:s=160x100:r=30:d=1",
               "-f","lavfi","-i","color=lime:s=160x100:r=30:d=1",
               "-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
               "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
               "-map","[v]","-map","3:a","-t","3","-c:v","libx264","-c:a","aac",self.library.folder/source)
        self.src.with_name("job.json").write_text(json.dumps(dict(mode="viggle",source_video=source,swap_start=1)))
        result=self.op("pair")
        file=jobs.video_file(result["name"])
        v,sec,sound=g.probe(file)
        self.assertEqual((v["width"],v["height"],v["nb_frames"],v["avg_frame_rate"]),(512,160,"48","24/1"))
        self.assertAlmostEqual(sec,2,places=3)
        self.assertTrue(sound)
        self.assertEqual(result["sources"],[self.name,source])
        for t,channel in [("0.2",2),("1.2",1)]:
            pixel=subprocess.check_output(["ffmpeg","-v","error","-ss",t,"-i",file,"-frames:v","1","-vf",
                 "crop=256:160:256:0,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"],env=g.CLEAN)
            self.assertGreater(pixel[channel],220)
        self.assertTrue(self.src.exists() and (self.library.folder/source).exists())

    def test_pair_uses_only_linked_media_and_single_audio(self):
        source="f"*32+".mp4"
        original=self.library.folder/source
        f._run("-f","lavfi","-i","color=blue:s=160x100:r=30",
               "-f","lavfi","-i","sine=frequency=430:sample_rate=48000",
               "-t","2","-c:v","libx264","-c:a","aac",original)
        meta=self.src.with_name("job.json")
        with self.assertRaises(ValueError):self.op("pair",source_video=source)
        for wrong in (None,"../source.mp4",str(original)):
            meta.write_text(json.dumps(dict(source_video=wrong)))
            with self.assertRaises(ValueError):self.op("pair",source_video=source)
        meta.write_text(json.dumps(dict(refs=dict(videos=[dict(video=source)]))))
        out=jobs.video_file(self.op("pair")["name"])
        def audio_hash(file):
            return subprocess.check_output(["ffmpeg","-v","error","-i",file,"-map","0:a","-c:a","copy","-f","hash","-"],env=g.CLEAN)
        self.assertEqual(audio_hash(out),audio_hash(original))
        self.assertNotEqual(audio_hash(out),audio_hash(self.src))

    def pair_sources(self):
        source="1"*32+".mp4"
        track="2"*32+".wav"
        self.src.with_name("job.json").write_text(json.dumps(dict(mode="viggle",source_video=source,swap_start=.5)))
        f._run("-f","lavfi","-i","color=red:s=256x160:r=30:d=1",
               "-f","lavfi","-i","color=blue:s=256x160:r=30:d=1",
               "-f","lavfi","-i","color=lime:s=256x160:r=30:d=1",
               "-f","lavfi","-i","sine=frequency=400:sample_rate=48000",
               "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
               "-map","[v]","-map","3:a","-t","3","-c:v","libx264","-c:a","aac",self.library.folder/source)
        f._run("-f","lavfi","-i","sine=frequency=800:sample_rate=48000","-t","3",self.library.folder/track)
        return track

    def test_comparison_trim_and_speed_keep_both_sides_in_step(self):
        self.pair_sources()
        for speed,frames in [(1,36),(2,18),(.5,72),(1.25,29)]:
            with self.subTest(speed=speed):
                value=self.op("pair",start=.5,end=2,speed=speed)
                file=jobs.video_file(value["name"])
                v,secs,sound=g.probe(file)
                self.assertEqual((int(v["nb_frames"]),v["avg_frame_rate"],sound),(frames,"24/1",True))
                self.assertAlmostEqual(secs,frames/24,places=4)
                self.assertEqual(value["comparison"]["start_frame"],12)
                self.assertEqual(value["comparison"]["end_frame"],48)
                self.assertEqual(value["comparison"]["speed"],speed)
                raw=subprocess.check_output(["ffmpeg","-v","error","-i",file,"-an","-vf",
                     "crop=256:160:256:0,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"],env=g.CLEAN)
                self.assertGreater(raw[2],220)
                self.assertGreater(raw[-2],220)
                markers=[i for i in range(frames) if raw[i*3+1]>180]
                self.assertLessEqual(abs(markers[0]-24/speed),1)
                audio=float(subprocess.check_output(["ffprobe","-v","error","-select_streams","a:0",
                      "-show_entries","stream=duration","-of","csv=p=0",file],env=g.CLEAN))
                self.assertAlmostEqual(audio,secs,delta=.025)

    def test_pair_sound_modes(self):
        import array,math
        track=self.pair_sources()
        def tones(mode,volume=1.):
            edit=self.op("pair",audio=mode,track=track,start=.25,end=1.75,volume=volume)
            file=jobs.video_file(edit["name"])
            raw=subprocess.check_output(["ffmpeg","-v","error","-ss","0.1","-i",file,"-t","1",
                  "-map","0:a:0","-ar","8000","-ac","1","-f","s16le","-"],env=g.CLEAN)
            samples=array.array("h",raw)
            def power(freq):
                arg=2*math.pi*freq/8000
                return math.hypot(sum(x*math.cos(arg*i) for i,x in enumerate(samples)),
                                  sum(x*math.sin(arg*i) for i,x in enumerate(samples)))/len(samples)
            return power(400),power(800)
        source,noise=tones("source")
        self.assertGreater(source,100)
        self.assertLess(noise,source*.01)
        self.assertAlmostEqual(tones("source",.5)[0]/source,.5,delta=.05)
        self.assertLess(max(tones("work")),2)  # synthetic result has silence
        base,extra=tones("replace")
        self.assertGreater(extra,100)
        self.assertLess(base,extra*.01)
        mixed=tones("mix",.4)
        self.assertAlmostEqual(mixed[0]/source,1,delta=.1)
        self.assertAlmostEqual(mixed[1]/extra,.4,delta=.05)
        muted=self.op("pair",audio="mute",speed=1.5)
        self.assertFalse(g.probe(jobs.video_file(muted["name"]))[2])
        self.assertEqual(muted["comparison"]["audio"],"mute")

    def test_alignment_export_preserves_range_audio_and_rate(self):
        self.pair_sources()
        def adjusted(*args):
            n=args[2]["end_frame"]-args[2]["start_frame"]
            return [i-min(i/2,2,(n-i-1)/2) for i in range(n)]
        with patch("motion_sync.analyze",side_effect=adjusted):
            for solo in (True,False):
                for smooth in (False,True):
                    with self.subTest(solo=solo,smooth=smooth):
                        out=self.op("pair",start=.25,end=1.75,speed=1.5,align=True,smooth=smooth,solo=solo)
                        video,duration,sound=g.probe(jobs.video_file(out["name"]))
                        self.assertEqual((int(video["nb_frames"]),video["width"],video["height"],sound),
                                         (24,256 if solo else 512,160,True))
                        self.assertAlmostEqual(duration,1,places=4)
                        align=out["comparison"]["alignment"]
                        self.assertEqual(align["smooth"],smooth)
                        self.assertTrue(align["applied"])
        with patch("motion_sync.analyze",return_value=list(range(48))):
            result=self.op("pair",align=True,smooth=True)
            self.assertFalse(result["comparison"]["alignment"]["applied"])
        for bad in [dict(align=1),dict(smooth=True),dict(solo=True),dict(align=True,solo="yes")]:
            with self.assertRaises(ValueError):self.op("pair",**bad)

    def test_pair_validation(self):
        self.pair_sources()
        for bad in (dict(start=-.1),dict(start=1,end=1),dict(start=0,end=.001),dict(end=2.5),
                    dict(volume=4),dict(volume=True),dict(volume=float("nan")),dict(speed=.49),
                    dict(speed=2.1),dict(speed="1"),dict(audio="mix"),dict(audio="bad"),
                    dict(audio="replace",track="../audio.wav")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.op("pair",**bad)
        self.assertEqual(len(list(self.root.glob("*/video.mp4"))),1)

    def test_source_size_join_and_metal_limit(self):
        params=dict(finish_op="extend",finish_source=self.name,overlap=22,extend_source_size=True,
                    mode="t2v",seconds=1,steps=20,sampler_name="euler",prompt="Wind.",
                    width=1920,height=1088)
        with patch.object(jobs.mp,"read",return_value={}), \
             patch.object(jobs,"catalog",return_value=({jobs.FL:self.src},{jobs.CLIP:self.src},{},{})), \
             patch.object(jobs,"local",side_effect=str):
            with self.assertRaisesRegex(ValueError,"Metal"):
                jobs.resolve(dict(model=jobs.FL,params=params))
        spec=dict(backend="metal",mode="t2v",seconds=1,width=192,height=128)
        f.configure(spec,params)
        self.assertEqual(spec["join_size"],(256,160))
        with patch.object(f,"media_info",return_value=(self.src,dict(seconds=2,width=8192,height=4320))):
            with self.assertRaisesRegex(ValueError,"4K"):
                f.configure(dict(spec),params)

    def test_overshoot_and_overlap(self):
        spec=dict(backend="metal",mode="t2v",seconds=1,width=256,height=160)
        params=dict(finish_op="extend",finish_source=self.name,overlap=22)
        with self.assertRaises(ValueError):f.configure(dict(spec,seconds=21),params)
        extended=dict(spec,seconds=20)
        f.configure(extended,params)
        self.assertEqual(extended["extend_windows"],502)
        f.configure(spec,params)
        self.assertEqual(spec["frames"],56)
        scratch=self.root/"temp"
        scratch.mkdir()
        shutil.copyfile(self.src,self.root/"native.mp4")
        f.complete(spec,self.root,scratch)
        self.assertAlmostEqual(g.probe(self.root/"native.mp4")[1],3,delta=.04)

    def test_twenty_second_extension(self):
        spec=dict(backend="metal",mode="t2v",seconds=20,width=256,height=160,seed=42,prompt="Move")
        f.configure(spec,dict(finish_op="extend",finish_source=self.name,overlap=39))
        calls=[]
        def render(s,dest,work):
            calls.append((s.get("pin_source"),s["overlap"],s["frames"]))
            if s.get("continue_latent"):self.assertEqual(s["continue_latent"].read_bytes(),b"tail")
            if s.get("save_latent"):s["save_latent"].write_bytes(b"tail")
            f._run("-f","lavfi","-i","color=blue:s=256x160:r=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
                   "-t",str(s["seconds"]),"-pix_fmt","yuv420p","-c:v","libx264","-c:a","aac",dest/"native.mp4")
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            f.extend_windows(spec,self.root,Path(folder),render)
        self.assertEqual(calls,[(True,39,362),(None,39,209)])
        video,seconds,audio=g.probe(self.root/"native.mp4")
        self.assertEqual((int(video["nb_frames"]),audio),(528,True))
        self.assertAlmostEqual(seconds,22,delta=.04)
        with patch.object(f,"media_info",return_value=(self.src,dict(seconds=8))):
            more=dict(spec,seconds=20)
            f.configure(more,dict(finish_op="extend",finish_source=self.name,overlap=90))
            self.assertEqual(more["extend_windows"],570)

    def test_dub_keeps_original_picture(self):
        spec=dict(backend="metal",mode="ref2v",seconds=2,videos=[(str(self.src),None)])
        f.configure(spec,dict(finish_op="dub",finish_source=self.name))
        scratch=self.root/"temp"
        scratch.mkdir()
        shutil.copyfile(self.src,self.root/"native.mp4")
        f.complete(spec,self.root,scratch)
        self.assertTrue(spec["dub_copy"])
        self.assertTrue(g.probe(self.root/"native.mp4")[2])
