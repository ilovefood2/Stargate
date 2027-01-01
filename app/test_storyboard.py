"""No model, active application, local media or network needed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jobs
import materials
import pipeline
import storyboard


class StoryboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.uploads = self.root / "uploads"
        self.history = self.root / "gallery"
        self.uploads.mkdir()
        self.history.mkdir()
        self.assets = materials.Library(self.uploads)
        for key, folder in (("UPLOADS", self.uploads), ("HISTORY", self.history)):
            context = patch.object(jobs, key, folder)
            context.start()
            self.addCleanup(context.stop)

    def act(self, op, **attrs):
        return storyboard.handle(dict(op=op, **attrs), self.assets)

    def sample(self):
        key = "20261227-000000-0123abcd"
        folder = self.history / key
        folder.mkdir()
        (folder / "video.mp4").write_bytes(b"fake")
        return key + ".mp4"

    def test_presets_and_stars_are_project_local(self):
        name = self.sample()
        data = dict(model="local", mode="t2v", prompt="光", seed=-1)
        self.act("star", name=name, on=True)
        self.act("save", data=data, title="Favorite")
        self.assets = materials.Library(self.uploads)
        self.assertEqual(self.act("list"), {"presets": [{"title":"Favorite", "data":data}], "stars":[name]})
        self.act("save", data=dict(data, seed=45), title="Favorite")
        self.assertEqual(self.act("list")["presets"][0]["data"]["seed"], 45)
        self.act("star", name=name, on=False)
        self.assertEqual(self.act("remove", title="Favorite"), {"presets":[], "stars":[]})
        self.assertTrue(Path(jobs.video_file(name)).exists())

    def test_folders_and_board_projects(self):
        name = self.sample()
        self.assertEqual(self.act("folders")["folders"], {})
        self.act("assign", names=[name], folder="Cliff")
        self.assertEqual(self.act("folders")["folders"], {name:"Cliff"})
        with self.assertRaises(ValueError):
            self.act("assign", names=[name,"../bad"], folder="Other")
        with self.assertRaises(ValueError):
            self.act("assign", names=[name], folder="../Other")
        self.assertEqual(self.act("assign", names=[name], folder="")["folders"], {})
        data = dict(model="test", mode="ref2v", prompt="Look up", board=dict(
            prompts=["Look up"], rows=[dict(prompt=0,checked=True,source="a"*32+".mp4",start=i) for i in range(100)]))
        self.act("save", title="One hundred shots", data=data)
        self.assertEqual(self.act("list")["presets"][0]["data"], data)
        for invalid in (dict(prompt=-1),dict(prompt=1),dict(source="../secret.mov"),dict(checked=0)):
            with self.assertRaises(ValueError):
                data["board"]["rows"][0] = dict(dict(prompt=0,checked=True),**invalid)
                self.act("save", title="Bad project", data=data)
        self.assertEqual(len(self.act("list")["presets"]),1)

    def test_video_model_presets_keep_settings_not_permissions(self):
        for mode,model in (("diffusers_video","ltx"),("magi2","magi2_w4a8"),("t2v","sulphur3_bf16.safetensors")):
            data=dict(mode=mode,model=model,prompt="Test",seconds=6,license_use_confirmed=True,
                      license_user_region="CA",cloud_render={"provider":"hyperstack"})
            self.act("save",title=model,data=data)
        for row in self.act("list")["presets"]:
            self.assertEqual(set(row["data"]),{"model","mode","seconds","prompt"})

    def test_timings(self):
        name = self.sample()
        video = Path(jobs.video_file(name))
        self.assertEqual(self.act("timings"), {"timings":{}})
        log = video.with_name("render.log")
        log.touch()
        birth = getattr(log.stat(), "st_birthtime", None)
        if birth:
            os.utime(video, (birth + 42,) * 2)
            self.assertEqual(self.act("timings")["timings"][name], 42)

    def test_invalid_operations(self):
        for payload in (dict(op="star", name="../movie", on=False), dict(op="probe", path="x.mp4"),
                        dict(op="save", title="X", data={}), dict(op="remove", title="../secret"),
                        dict(op="merge", names=["one"]), dict(op="merge", names=["a","b"]),
                        dict(op="probe", name="../video.mp4"), dict(op="slice", path="file.mp4"),
                        dict(op="probe", path="a"*32+".png"), dict(op="noop")):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.act(**payload)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_md_and_standalone_shots(self):
        js = (Path(__file__).parent / "ui" / "storyboard.js").read_text()
        checks = r"""
const assert = require("node:assert/strict");
const {parse,plan,shot,exportMd,estimate,segments,splitPrompt,sourceShots}=stargateBoard;
const base = {model:"test",params:{mode:"ref2v",seed:10, duration_mode:"auto",
   refs:{images:["a","b","c"],videos:[{video:"guide"},{video:"other"},{video:"3"},{video:"4"}],audios:[]}}};
const {rows,warnings}=parse(`@hold 0.5
===== FEIHOU_SHOT 1 =====
@range 0 – 3
@pictures 1,3
@sound source
@unsupported on
Use @Picture1 with @图片2
===== FEIHOU_SHOT 2 =====
@range 3 – 4.25
@video off
@seed 123
<图片 1> 抬手
===== FEIHOU_SHOT 3 =====
@range 01:01-01:05
@passthrough on`);
assert.equal(rows.length,3);
assert.deepEqual(warnings,["@unsupported"]);
const a=plan(rows[0],base,1);
assert.equal(a.params.prompt,"Use <Picture 1> with <Picture 2>");
assert.equal(a.params.duration_mode,"manual");
assert.equal(a.params.seed,11);
assert.equal(a.params.seconds,2.5);
assert.equal(a.params.refs.videos.length,4);
assert.deepEqual(a.range,{start:0,end:2.5});
assert.deepEqual(a.params.refs.images,["a","c"]);
assert.equal(base.params.refs.images.length,3);
assert.equal(a.sound,"source");
const b=plan(rows[1],base,2);
assert.equal(b.params.seed,123);
assert.equal(b.params.prompt,"<Picture 1> 抬手");
assert.equal(b.params.refs.videos.length,0);
assert.equal(b.params.seconds,1.25);
assert.equal(plan(rows[2],base).pass,true);
const text=parse("Intro\n01 落地 ｜ 00:00 – 00:03 ｜ 3 秒\nDetail\n检查点 右手\n02 迎击 ｜ 00:03 – 00:11 ｜ 8 秒\nSecond");
assert.equal(text.rows[0].prompt,"Detail");
assert.equal(text.rows.length,2);
assert.equal(text.rows[1].duration,8);
assert.equal(parse("A\n---\nB").rows.length,2);
assert.equal(parse("=== FEIHOU_SHOT 1 ===\nprompt").rows[0].duration,"");
assert.throws(()=>parse("=== FEIHOU_SHOT 1 ===\n@range 05-01\nprompt"));
assert.equal(plan({...rows[0],duration:16},base).params.seconds,16);
assert.throws(()=>plan({...rows[0],duration:-1},base));
assert.throws(()=>plan({...rows[1],prompt:"<Video 1>"},base));
assert.throws(()=>plan({...rows[1],pics:[4]},base));
assert.throws(()=>plan(shot(),base));
const guide=parse("=== FEIHOU_SHOT 1 ===\n@range 0-1\n@first 2\n@pictures 1\nWalk").rows[0];
assert.deepEqual(plan(guide,base).params.guides,[{frame:0,path:"b"}]);
assert.throws(()=>plan(guide,{...base,params:{...base.params,lora_name:"pika_h3.safetensors"}}));
const roundTrip=parse(exportMd(rows,base.params));
assert.equal(roundTrip.warnings.length,0);
for (let i=0;i<rows.length;i++) assert.deepEqual(plan(rows[i],base),plan(roundTrip.rows[i],base));
assert.throws(()=>exportMd([shot("A")]));
assert.equal(parse(exportMd([shot("A")],{seconds:3})).rows[0].video,false);
const settings={...base.params,width:960,height:544,model:"test",seconds:2,steps:6};
const history=[{name:"a.mp4",settings},{name:"b.mp4",settings:{...settings,model:"other"}}];
const timings={"a.mp4":120,"b.mp4":5000};
assert.equal(estimate(rows,{...base,params:settings},history,timings),4);
assert.equal(estimate(rows,{...base,params:settings},history,{}),0);
assert.equal(estimate([shot("A")],base,history,timings),0);
const clips=segments(0,271,[0,.2,5,5.1,12.25,25.831,270.73,271],15);
assert.deepEqual(clips[0],{start:0,duration:5});
assert.deepEqual(clips[1],{start:5,duration:7.25});
assert.equal(clips.reduce((sum,item)=>sum+Math.round(item.duration*24),0),271*24);
assert.ok(clips.every((r,i)=>r.duration<=15 && (!i || Math.abs(clips[i-1].start+clips[i-1].duration-r.start)<.00002)));
assert.equal(segments(0,601,[]).length,41);
assert.equal(segments(0,600,[],2).length,300);
assert.equal(segments(1,9,[2,4,5],15,90).length,2);
const promptParts=splitPrompt("subject_definitions:\nRed\ndetailed_description:\n[Shot 1] A\n[Shot 2] B\noverall_soundscape:\nWind");
assert.equal(promptParts.length,2);
assert.ok(promptParts[1].includes("Wind")&&promptParts[1].includes("Red")&&!promptParts[1].includes("Shot 1"));
const shots=sourceShots(clips.slice(0,2),"Run || Stop","guide");
assert.throws(()=>sourceShots(clips,"Run || Stop","guide"));
assert.equal(shots[1].prompt,"Stop");
assert.equal(plan(shots[1],base).range.start,5);
assert.throws(()=>plan({...shots[1],source:"changed"},base));
const swap={model:"native",params:{mode:"viggle",source_video:"guide",ref_images:["a"],swap_engine:"metal",seed:7,
   swap_audio:"part",audio_in:1,audio_out:6,swap_start:0,swap_end:10,swap_window:141}};
const sp=plan(shots[1],swap);
assert.equal(sp.params.swap_start,5);
assert.equal(sp.params.swap_end,12.25);
assert.equal(sp.params.audio_in,0);assert.equal(sp.params.audio_out,1);
assert.throws(()=>plan({...shots[0],prompt:"Run || Stop"},swap));
assert.equal(plan({...shots[0],pass:true},swap).pass,true);
"""
        proc = subprocess.run(["node"], input=js+"\n"+checks, capture_output=True, text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)

    @unittest.skipUnless(shutil.which("ffmpeg", path=pipeline.CLEAN["PATH"]), "needs ffmpeg")
    def test_source_slicing_and_mixed_audio_montage(self):
        def ff(*args):
            subprocess.run(["ffmpeg","-v","error","-nostdin",*args], check=True,env=pipeline.CLEAN)
        a, b = "a"*32+".mp4", "b"*32+".mp4"
        ff("-f","lavfi","-i","color=red:s=128x96:r=24:d=2","-f","lavfi","-i","sine=d=2",
           "-c:v","libx264","-c:a","aac",self.uploads/a)
        ff("-f","lavfi","-i","color=blue:s=96x128:r=30:d=1","-c:v","libx264",self.uploads/b)
        x = self.act("excerpt", path=a, start=.25, end=1.5)["name"]
        y = self.act("excerpt", path=b, start=.25, end=.75)["name"]
        with self.assertRaises(ValueError):
            self.act("slice", path=a, start=0, end=3)
        path = self.act("slice", name=x, start=.25, end=1.0)["path"]
        self.assertAlmostEqual(self.act("probe", path=path)["seconds"],.75,places=2)
        self.assertFalse(self.act("probe",name=y)["audio"])
        self.assertTrue(self.act("probe",name=x)["audio"])
        montage=self.act("merge", names=[y,x,y])
        self.assertEqual(self.act("detect",path=b)["cuts"],[0.,1.])
        cuts=self.act("detect",name=montage["name"],threshold=.1)["cuts"]
        self.assertEqual(len(cuts),4)
        self.assertAlmostEqual(cuts[1],.5,places=2)
        self.assertAlmostEqual(cuts[2],1.75,places=2)
        self.assertAlmostEqual(montage["seconds"],2.25,places=2)
        self.assertTrue(self.act("probe",name=montage["name"])["audio"])
        self.assertEqual([montage["width"],montage["height"]],[96,128])
        video=Path(jobs.video_file(montage["name"]))
        meta=json.loads((video.parent/"job.json").read_text())
        self.assertEqual(meta["sources"],[y,x,y])
        self.assertEqual(pipeline.probe(video)[0]["nb_frames"], "54")
        silent=self.act("merge",names=[y,y])
        self.assertFalse(self.act("probe",name=silent["name"])["audio"])
        self.assertEqual(len(list(self.history.glob(".edit-*"))),0)
