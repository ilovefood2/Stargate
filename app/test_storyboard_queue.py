"""No provider/network/GPU: test queue persistence and exact one-scope admission."""
import copy
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import asset_trash, cloud, colab_workbench, jobs, model_paths, ssh_node, storyboard_queue as q

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);rt=root/"rt";hist=root/"history";rt.mkdir();hist.mkdir()
        self.asset="a"*32+".png";self.frame="b"*32+".png";self.files={}
        for name in (self.asset,self.frame):
            p=rt/name;p.write_bytes(b"isolated fixture "+name.encode());self.files[name]=p
        self.cfg=dict(provider="hyperstack",profile="workbench",gpu="A100",node_id="fixture",index=0,rate=1.41,minutes=12,cache=True)
        self.weights={"base":{"repo":"fixture/model","size":100,"sha256":"0"*64}}
        self.jobs=[];self.running=False;self.fail_first=False;self.change_after=False;self.cancelled=False
        self.server=SimpleNamespace(RT=rt,HISTORY=hist,assets=SimpleNamespace(last_frame=lambda video,title:{"path":self.frame}),
             active=lambda:[],submit=self.submit,job_status=self.job_status,cancel=self.cancel)
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        for obj,name,replacement in [
            (jobs,"media",lambda name:str(self.files[name])),(jobs,"video_file",self.movie),
            (jobs,"resolve",lambda b:self.resolve(b,None)),
            (model_paths,"CONFIG",rt/"model-paths.json"),(ssh_node,"options",lambda x:dict(x)),
            (ssh_node,"lookup",lambda c:{"target":{"address":"127.0.0.1","port":22}}),
            (ssh_node,"storage_preflight",lambda *a:{"ready":True,"free":10000}),
            (cloud,"resolve",lambda b,m:self.resolve(b,b["cloud"])),
            (cloud,"prepare",self.prepare_cloud),(colab_workbench,"review",self.review)]:
            self.stack.enter_context(patch.object(obj,name,replacement))
        q.PENDING.clear()
        self.addCleanup(q.PENDING.clear)
        self.addCleanup(cloud.PENDING.clear)

    def movie(self,name):
        p=self.server.HISTORY/name[:-4]/"video.mp4"
        if not p.is_file():raise ValueError("missing synthetic clip")
        return str(p)
    def resolve(self,b,cfg):
        p=b["params"]
        if cfg:
            cfg=dict(cfg)
            if self.change_after and self.jobs:cfg["node_id"]="other-node"
        return dict(backend="cloud" if cfg else "metal",workbench=bool(cfg),cloud=cfg,
                    weights=self.weights,seconds=p["seconds"],width=p["width"],height=p["height"],windows=1,
                    prompt=p["prompt"],seed=p["seed"],steps=p["steps"])
    def review(self,s):
        return dict(model="fixture model",seconds=s["seconds"],download=1,uploads=["picture"])
    def prepare_cloud(self,b,media):
        s=self.resolve(b,b["cloud"])
        ticket="ticket"+str(len(self.jobs))
        b["_photos"]={"weights":s["weights"]}
        cloud.PENDING[ticket]=(time.monotonic()+30,b,None)
        return {"ticket":ticket,"cloud":s["cloud"],"windows":1}
    def submit(self,b,*,ticket=None):
        if ticket:b,_=cloud.consume(ticket)
        n=len(self.jobs);ident="20261231-120000-"+f"{n:08x}"
        folder=self.server.HISTORY/ident;folder.mkdir();(folder/"video.mp4").write_bytes(b"synthetic video")
        self.jobs.append(copy.deepcopy(b))
        return {"job_id":ident}
    def job_status(self,k):
        if self.cancelled:return {"status":"cancelled","error":"cancelled"}
        if self.running:return {"status":"running","progress":42,"note":"sampling"}
        if self.fail_first and len(self.jobs)==1:return {"status":"error","error":"synthetic rejection"}
        return {"status":"done","progress":100}
    def cancel(self,k):self.cancelled=True
    def req(self,local=False,n=2,relay=True):
        entries=[]
        for i in range(n):
            entries.append(dict(index=i,title=f"Shot {i+1}",model="fixture",params=dict(mode="ref2v",prompt=f"synthetic {i}",steps=4,
                width=960,height=544,seconds=3,seed=-1,duration_mode="manual",refs={"images":[self.asset],"videos":[],"audios":[]}),
                source=None,carry=0,slice=False,range={"start":None,"end":None},sound="",**{"pass":False}))
        return dict(op="prepare",request="e"*32,shots=entries,merge=False,relay=relay,cloud={"provider":"local"} if local else dict(self.cfg))
    def wait_for(self,predicate,timeout=4):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            r=q.status(self.server)["batch"]
            if r and predicate(r):return r
            time.sleep(.025)
        self.fail("queue did not reach expected state")
    def prepare(self,**kw):
        return q.command(self.server,self.req(**kw))
    def confirm(self,review):
        return q.command(self.server,{"op":"confirm","ticket":review["ticket"]})
    def test_one_review_frozen_references_and_idempotency(self):
        request=self.req()
        review=q.command(self.server,request)
        self.assertEqual(len(review["shots"]),2)
        self.assertEqual(review["paid_count"],2)
        self.assertEqual(review["timeout_minutes"],24)
        self.assertEqual(review["estimate"],.56)
        self.assertEqual(self.jobs,[])
        request["shots"][1]["params"]["prompt"]="changed after review"
        self.confirm(review)
        final=self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(len(self.jobs),2)
        self.assertEqual(self.jobs[0]["params"]["refs"]["images"],[self.asset])
        self.assertEqual(self.jobs[1]["params"]["refs"]["images"],[self.asset,self.frame])
        self.assertIn("synthetic 1",self.jobs[1]["params"]["prompt"])
        self.assertNotIn("changed after review",self.jobs[1]["params"]["prompt"])
        self.assertEqual(final["shots"][1]["status"],"done")
        self.assertEqual(self.confirm(review)["batch"]["id"],review["request"])
        self.assertEqual(len(self.jobs),2)
        self.assertEqual(q.read(self.server)["status"],"done")

    def test_failure_blocks_all_later_shots(self):
        self.fail_first=True
        self.confirm(self.prepare(n=3))
        final=self.wait_for(lambda r:r["status"]=="error")
        self.assertEqual([s["status"] for s in final["shots"]],["error","blocked","blocked"])
        self.assertEqual(len(self.jobs),1)
    def test_material_scope_changes_block_next_submission(self):
        self.change_after=True
        self.confirm(self.prepare())
        final=self.wait_for(lambda r:r["status"]=="error")
        self.assertEqual(len(self.jobs),1)
        self.assertEqual(final["shots"][0]["status"],"done")
    def test_stop_after_current_and_readback(self):
        self.running=True
        review=self.prepare(n=3)
        self.confirm(review)
        active=self.wait_for(lambda r:r["shots"][0]["status"]=="running")
        self.assertEqual(active["shots"][0]["progress"],42)
        self.assertEqual(active["shots"][2]["status"],"queued")
        q.command(self.server,{"op":"stop","id":active["id"],"mode":"after"})
        self.running=False
        final=self.wait_for(lambda r:r["status"]=="stopped")
        self.assertEqual(len(self.jobs),1)
        self.assertEqual([s["status"] for s in final["shots"]],["done","stopped","stopped"])
    def test_changed_reference_rejected_before_confirm(self):
        review=self.prepare()
        self.files[self.asset].write_bytes(b"different")
        with self.assertRaises(ValueError):self.confirm(review)
        self.assertEqual(self.jobs,[])
    def test_local_batch_does_not_call_cloud(self):
        review=self.prepare(local=True,relay=False)
        self.assertEqual(review["paid_count"],0)
        with patch.object(cloud,"prepare",side_effect=AssertionError("no paid request")):
            self.confirm(review)
            self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(len(self.jobs),2)
        self.assertNotIn("cloud",self.jobs[0])
    def test_stale_persisted_record_does_not_replay(self):
        review=self.prepare()
        _,record,_=q.PENDING[review["ticket"]]
        q.save(self.server,record)
        final=q.status(self.server)["batch"]
        self.assertEqual(final["status"],"interrupted")
        self.assertEqual(self.jobs,[])
    def test_dynamic_gpu_requires_separate_review(self):
        req=self.req();req["cloud"]={"provider":"colab","gpu":"auto"}
        with self.assertRaises(ValueError):q.command(self.server,req)
        self.assertEqual(self.jobs,[])
