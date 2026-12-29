"""Preflight reference guide choices, avoiding video inference and media renders."""
import json
import shutil
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path
import jobs
import longform


class Guides(unittest.TestCase):
    def request(self, prompt="<Video 1> <Audio 1> || <Video 2> <Audio 2> <Audio 3>", **kwargs):
        p=dict(mode="ref2v",width=640,height=384,seconds=16.25,steps=20,sampler_name="euler",
               prompt=prompt,longform=dict(window=243,overlap=39,follow=False),
               refs=dict(images=[],videos=[dict(video="a",audio="aaa",max_pixels=250000,windows=[0]),
                                           dict(video="b",audio="bbb",max_pixels=500000,windows=[1])],
                         audios=["music"]))
        p.update(kwargs)
        return p

    def resolve(self,p):
        catalog=({jobs.REF:Path("model")},{jobs.CLIP:Path("clip")},{},{})
        with patch.object(jobs.mp,"read",return_value={}), patch.object(jobs,"catalog",return_value=catalog), \
             patch.object(jobs,"local",side_effect=str), patch.object(jobs,"media",side_effect=str), \
             patch.object(jobs,"_visual_frames",return_value=243), \
             patch.object(jobs.refmods,"audio_samples",side_effect={"aaa":320000,"bbb":250000,"music":100000}.get):
            return jobs.resolve(dict(model=jobs.REF,params=p))

    def test_guide_and_audio_numbering(self):
        p=self.request()
        s=self.resolve(p)
        self.assertIn("<Video 2>",p["prompt"])
        self.assertEqual(s["longform"]["prompts"],["<Video 1> <Audio 1>","<Video 1> <Audio 1> <Audio 2>"])
        part=dict(s)
        longform._select_videos(s,part,1)
        self.assertEqual(s["videos"],[("a","aaa"),("b","bbb")])
        self.assertEqual(part["videos"],[("b","bbb")])
        self.assertEqual(part["video_caps"],[500000])
        self.assertEqual(part["reference_samples"],{"SOUND0":100000,"BOUND0":250000})
        # The two bound tracks exceed 15s combined. They are never active
        # together unless the user explicitly requests this.
        p["refs"]["videos"][1]["windows"]=[0,1]
        with self.assertRaisesRegex(ValueError,"15 秒"):self.resolve(p)

    def test_bad_schedules(self):
        for value in ([],[2],[0,0],[True],["0"],[-1],"0"):
            p=self.request()
            p["refs"]["videos"][0]["windows"]=value
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,"窗口编号"):
                self.resolve(p)
        for tag in ("<Video 2>","<Video 0>","<Audio 2>","<Picture 1>","<Video abc>"):
            with self.subTest(tag=tag),self.assertRaisesRegex(ValueError,"未启用"):
                self.resolve(self.request(prompt=tag))
        with self.assertRaisesRegex(ValueError,"未闭合"):self.resolve(self.request(prompt="<Video 2"))
        p=self.request()
        p["refs"]["videos"][0]["max_pixels"]=300000
        with self.assertRaisesRegex(ValueError,"像素"):self.resolve(p)
        p=self.request(seconds=5,longform=None)
        with self.assertRaisesRegex(ValueError,"长视频"):self.resolve(p)

    def test_picture_anchor(self):
        p=self.request(prompt="go",refs=dict(videos=[dict(video="a",windows=[1])],images=[],audios=[]))
        with self.assertRaisesRegex(ValueError,"普通参考图"):self.resolve(p)
        p["refs"]["images"]=["x"]
        s=self.resolve(p)
        self.assertEqual(s["longform"]["video_slots"],[[],[0]])
        p["prompt_only_images"]=[1]
        with self.assertRaisesRegex(ValueError,"普通参考图"):self.resolve(p)

    @unittest.skipUnless(shutil.which("ffprobe",path=jobs.g.CLEAN["PATH"]),"ffprobe unavailable")
    def test_reference_filter(self):
        for (w,h),cap in [((1920,1080),250000),((1080,1920),500000),((256,128),500000),((1920,1080),0)]:
            graph=f"color=size={w}x{h},"+jobs._reference_filter(cap)
            command=["ffprobe","-v","error","-f","lavfi","-i",graph,"-show_entries","stream=width,height","-of","json"]
            info=json.loads(subprocess.check_output(command,env=jobs.g.CLEAN))["streams"][0]
            a,b=info["width"],info["height"]
            self.assertLessEqual(a*b,min(w*h,cap or 1344**2))
            self.assertLessEqual(max(a,b),1344)
            self.assertAlmostEqual(a/b,w/h,delta=.02)

    @unittest.skipUnless(shutil.which("node"),"node unavailable")
    def test_saved_guide_roundtrip(self):
        # Exercise the actual draft hooks without opening an app or a browser.
        source=(Path(__file__).parent/"ui"/"workspace.js").read_text()
        hooks=source[source.index("  function saveGuides("):source.index("  function references()")]
        hooks+=source[source.index("  function restore(p)"):source.index("  return {mode,references")]
        script=hooks+"""
        const state={refAssets:{videos:[{path:'a'}, {path:'b'}]}};
        const $=()=>({checked:true}),length=()=>{},guideOptions=()=>{},tr=(zh,en)=>en;
        let curve="";
        restore({mode:'ref2v',refs:{videos:[{video:'a',max_pixels:250000,windows:[1,3]}, {video:'b'}]}});
        state.refAssets.videos.reverse();
        const p={mode:'ref2v',refs:{videos:[{video:'b'},{video:'a'}]}};
        saveGuides(p,false);
        console.log(JSON.stringify(p.refs.videos));
        """
        output=subprocess.check_output(["node"],input=script,text=True)
        self.assertEqual(json.loads(output),[dict(video='b'),dict(video='a',max_pixels=250000,windows=[1,3])])

    def test_follow_keeps_first(self):
        p=self.request()
        p["longform"]["follow"]=True
        with patch.object(longform,"probe",return_value=({},22,True)):
            with self.assertRaisesRegex(ValueError,"全部窗口"):self.resolve(p)

    def test_short_tail_without_bound_guide(self):
        p=self.request(prompt="go",seconds=16.25,
                       longform=dict(window=362,overlap=5,follow=False),
                       refs=dict(images=["x"],videos=[dict(video="a",audio="aaa",windows=[0])],audios=[]))
        s=self.resolve(p)
        self.assertLess(s["longform"]["parts"][-1][1],56)
        p["refs"]["videos"][0]["windows"]=[0,1]
        with self.assertRaisesRegex(ValueError,"56 帧"):self.resolve(p)
