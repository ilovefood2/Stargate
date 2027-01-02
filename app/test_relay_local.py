"""Use disposable videos, isolated upload folders and the real FFmpeg muxer."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import batch_jobs
import materials
import pipeline as g
import relay_files as files
import relay_local as local
import resource_guard as guard
import studio_server as s
import work_hold

try:import numpy as np
except ImportError:np=None


class LocalRelayTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.old=self.root/"20270101-121212-12345678"
        self.new=self.root/"20270102-121212-12345678"
        self.old.mkdir()
        self.new.mkdir()
        self.clip=self.root/"假期 第1天.mp4"
        self.clip.write_bytes(b"untouched")
        folder=self.root/"uploads"
        folder.mkdir()
        self.lib=materials.Library(folder)
        self.spec=dict(source=str(self.clip),relay=str(__file__),decoder=str(__file__),seed=42)

    def token(self):
        grant=files.register(self.clip,self.lib)
        return dict(params=dict(mode="viggle_2x",source_video=grant["path"]),relay_ticket=grant["ticket"])

    def test_same_folder_never_overwrites(self):
        body=self.token()
        other=body.copy()
        grant=files.claim(body)
        with self.assertRaises(ValueError):files.claim(other)
        video=self.new/"video.mp4"
        video.write_bytes(b"upscaled")
        first=files.save(grant,video,"4K")
        video.write_bytes(b"second")
        second=files.save(grant,video,"4K")
        self.assertEqual(first,"假期 第1天-Stargate-4K.mp4")
        self.assertEqual(second,"假期 第1天-Stargate-4K-2.mp4")
        self.assertEqual((self.root/first).read_bytes(),b"upscaled")
        self.assertEqual((self.root/second).read_bytes(),b"second")
        self.assertEqual(self.clip.read_bytes(),b"untouched")
        self.assertNotIn("relay_ticket",body)
        bad=self.token()
        bad["params"]["source_video"]="a"*32+".mp4"
        with self.assertRaises(ValueError):files.claim(bad)
        with self.assertRaises(ValueError):files.claim(dict(relay_ticket=str(self.clip),params=body["params"]))

    def test_replaced_folder(self):
        directory=self.root/"external"
        directory.mkdir()
        self.clip=self.clip.rename(directory/self.clip.name)
        grant=files.claim(self.token())
        directory.rename(self.root/"old")
        directory.mkdir()
        with self.assertRaises(ValueError):files.save(grant,Path(__file__),"2x")
        self.assertEqual(list(directory.iterdir()),[])

    def test_retry_preserves_source_seed_and_lock(self):
        body=self.token()
        meta=dict(body["params"],backend="mps",seed=42)
        (self.old/"job.json").write_text(json.dumps(meta))
        files.record(self.old,dict(original=self.clip.name))
        (self.old/local.PARTS).mkdir()
        local.save_index(self.old/local.PARTS,dict(frames=0,total=30,segments=[],tiles={"a":"hash"}))
        with patch.object(s,"HISTORY",self.root):
            row,_=batch_jobs.read(s,self.old.name)
            self.assertEqual(row["saved_tiles"],1)
            self.assertEqual(row["relay_file"]["original"],self.clip.name)
            data=batch_jobs.retry_recipe(s,self.old.name)["body"]
        self.assertEqual(data["params"]["seed"],42)
        self.assertEqual(data["params"]["relay_resume"],self.old.name)
        self.assertIn(self.old.name+".mp4",work_hold.sources(data))
        self.assertNotIn("relay_ticket",data)

    def test_segment_boundaries(self):
        for n in (1,2,14,15,16,17,30,31,32,1047):
            windows=list(local.windows(range(n)))
            self.assertEqual([f for batch,count in windows for f in batch[:count]],list(range(n)))
            self.assertTrue(all(len(batch)<=16 for batch,_ in windows))
            for a,b in zip(windows,windows[1:]):self.assertEqual(a[0][-1],b[0][0])

    def test_restart_after_failure_and_audio(self):
        self.clip.unlink()
        g.ff("-f","lavfi","-i","testsrc2=size=96x64:rate=24","-f","lavfi","-i","anullsrc",
             "-t","1.375","-c:v","libx264","-c:a","aac",self.clip)
        calls=[]
        def render(batch,count,offset,tmp,cache):
            if offset==30 and not calls.count(30):
                calls.append(30)
                raise RuntimeError("interrupted")
            calls.append(offset)
            g.ff("-f","lavfi","-i","color=c=blue:s=192x128:r=24","-frames:v",str(count),"-c:v","libx264",tmp/"native.mp4")
        with self.assertRaisesRegex(RuntimeError,"interrupted"):
            local.run(self.spec,self.old,range(33),33,[192,128],True,render)
        self.assertEqual(local.read_index(self.old)["frames"],30)
        (self.old/local.PARTS/"00001.mp4").write_bytes(b"corrupt")
        spec=dict(self.spec,relay_resume=self.old.name)
        with self.assertRaises(ValueError):local.recover(spec,self.new,local.identity(dict(spec,seed=41)))
        local.run(spec,self.new,range(33),33,[192,128],True,render)
        self.assertEqual(calls,[0,15,30,15,30])
        v,t,a=g.probe(self.new/"native.mp4")
        self.assertEqual((int(v["nb_frames"]),t,a),(33,1.375,True))

    @unittest.skipIf(np is None,"requires the worker's NumPy")
    def test_overlaps_and_intra_window_resume(self):
        frames=np.random.default_rng(2).integers(0,256,(3,340,511,3),dtype=np.uint8)
        expected=frames.repeat(2,axis=1).repeat(2,axis=2)
        calls=[]
        def infer(batch,x,y,x1,y1,n):
            calls.append((x,y))
            return expected[:,y*2:y1*2,x*2:x1*2].copy()
        def report(i,total):
            if i==2:raise RuntimeError("interrupted")
        parts=self.old/local.PARTS
        parts.mkdir()
        index=dict(frames=0,total=3,tiles={},segments=[])
        cache=local.Tiles(parts,index,None)
        with self.assertRaises(RuntimeError):local.render_tiles(frames,3,infer,report,288,cache)
        self.assertEqual(len(index["tiles"]),2)
        cache=local.Tiles(self.new,dict(index,tiles={}),parts)
        result=local.render_tiles(frames,3,infer,lambda *_:None,288,cache)
        self.assertEqual(len(calls),4)
        np.testing.assert_array_equal(result,expected)

    def test_import_and_commit(self):
        from test_refine_relay import Done,StepQueue
        body=self.token()
        body["params"]["relay_output"]="4K"
        with patch.multiple(s,HISTORY=self.root,tasks={},running={},source_of={},waiting=StepQueue()), \
             patch.object(s.sp,"Popen",Done),patch.object(s.j,"PY",Path(__file__)), \
             patch.object(s.j,"resolve",return_value=dict(mode="viggle_2x",backend="mps")):
            job=s.submit(body)["job_id"]
            self.assertNotIn("_relay_grant",s.job_status(job))
            self.assertNotIn("relay_ticket",body)
            self.assertNotIn(str(self.root),(self.root/job/"job.json").read_text())
            with self.assertRaises(StopIteration):s.worker()
            item=batch_jobs.read(s,job)[0]
            self.assertEqual(item["status"],"done")
            saved=self.root/item["relay_file"]["saved"]
            self.assertEqual(saved.read_bytes(),b"original")
            self.assertTrue(item["can_reveal_relay"])
            self.assertNotIn("_relay_output",s.job_status(job))
            with patch.object(s.sp,"run") as launch:
                batch_jobs.command(s,dict(action="reveal-relay",id=job))
                self.assertEqual(launch.call_args.args[0],["/usr/bin/open","-R",str(saved)])
            self.assertEqual(self.clip.read_bytes(),b"untouched")
            self.assertEqual((self.root/job/"video.mp4").read_bytes(),b"original")

    def test_export_fallback(self):
        from test_refine_relay import Done,StepQueue
        body=self.token()
        with patch.multiple(s,HISTORY=self.root,tasks={},running={},source_of={},waiting=StepQueue()), \
             patch.object(s.sp,"Popen",Done),patch.object(s.j,"PY",Path(__file__)), \
             patch.object(s.j,"resolve",return_value=dict(mode="viggle_2x",backend="mps")), \
             patch.object(files,"save",side_effect=PermissionError()):
            job=s.submit(body)["job_id"]
            with self.assertRaises(StopIteration):s.worker()
            item=batch_jobs.read(s,job)[0]
            self.assertEqual(item["status"],"done")
            self.assertIn("warning",item["relay_file"])
            self.assertTrue((self.root/job/"video.mp4").is_file())

    def test_import_requires_native_selection(self):
        from types import SimpleNamespace
        from io import BytesIO
        data=json.dumps(dict(source=str(self.clip))).encode()
        def post(key):
            request=SimpleNamespace(command="POST",headers={"Content-Length":str(len(data)),"X-Stargate-Picker":key},rfile=BytesIO(data))
            return s.Handler.api(request,"relay-import",{})
        with patch.multiple(s,assets=self.lib,PICKER_KEY="secret"):
            with self.assertRaises(ValueError):post("wrong")
            self.assertEqual(set(post("secret")),{"path","ticket"})

    def test_resource_health(self):
        unit=g.GIB
        baseline=(0,0,0,16*unit)
        def check(compressed=7,free=12,swap=0,relay=True):
            return guard.decision(6*unit,20*unit,baseline,(compressed*unit,swap,0,free*unit),20*unit,relay=relay)
        with patch.object(guard,"pressure_level",return_value=guard.NORMAL):
            self.assertFalse(check())
            self.assertTrue(check(free=9))
            self.assertTrue(check(swap=1))
            self.assertTrue(check(compressed=10))
            self.assertTrue(check(relay=False))
        for level in [None,guard.WARN,guard.CRITICAL]:
            with patch.object(guard,"pressure_level",return_value=level):self.assertTrue(check())
