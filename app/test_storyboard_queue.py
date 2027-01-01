"""No provider/network/GPU: test queue persistence and exact one-scope admission."""
import copy
import hashlib
import json
import sqlite3
import shutil
import os
import secrets
import subprocess
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import asset_trash, cloud, colab_workbench, jobs, model_paths, ssh_node, storyboard_queue as q
import storyboard_resources as sr

def link_for(cfg):
    name=cfg["node_id"]
    if name not in ("fixture","other","alias","gpu-alias"):raise ValueError("profile not present")
    host,fingerprint,gpu={"fixture":("first","A","1"),"other":("second","B","2"),"alias":("alias","A","3"),"gpu-alias":("other-alias","C","1")}[name]
    return {"target":{"address":"ubuntu@"+host+".invalid","port":22,"fingerprint":"SHA256:"+fingerprint*43},"uuid":"GPU-"+gpu*8+"-"+gpu*4+"-"+gpu*4+"-"+gpu*4+"-"+gpu*12}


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
             active=lambda:[],submit=self.submit,job_status=self.job_status,cancel=self.cancel,QUEUE_OWNER_ID="fixture-owner")
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        for obj,name,replacement in [
            (jobs,"media",lambda name:str(self.files[name])),(jobs,"video_file",self.movie),
            (q.g,"probe",lambda path:({"width":960,"height":544,"avg_frame_rate":"25/1","nb_frames":"75"},3,False)),
            (q.subprocess,"run",lambda *a,**kw:SimpleNamespace(returncode=0,stdout='{"streams":[{"nb_read_frames":"75"}]}')),
            (jobs,"resolve",lambda b:self.resolve(b,None)),
            (model_paths,"CONFIG",rt/"model-paths.json"),(ssh_node,"options",lambda x:dict(x)),
            (ssh_node,"lookup",link_for),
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
        return dict(mode=p["mode"],backend="cloud" if cfg else "metal",workbench=bool(cfg),cloud=cfg,
                    weights=self.weights,seconds=p["seconds"],width=p["width"],height=p["height"],windows=1,
                    prompt=p["prompt"],seed=p["seed"],steps=p["steps"])
    def review(self,s):
        return dict(model="fixture model",seconds=s["seconds"],download=1,uploads=["picture"])
    def prepare_cloud(self,b,media):
        s=self.resolve(b,b["cloud"])
        ticket=secrets.token_hex(16)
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
        if self.cancelled:return {"status":"cancelled","error":"cancelled","owned":True}
        if self.running:return {"status":"running","progress":42,"note":"sampling","owned":True}
        if self.fail_first and len(self.jobs)==1:return {"status":"error","error":"synthetic rejection","owned":True}
        return {"status":"done","progress":100,"owned":True}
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
            r=q.status(self.server,self.cfg)["batch"]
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
        self.assertEqual(q.read(self.server,sr.resource(self.cfg))["status"],"done")

    def test_two_physical_nodes_independent_and_foreign_cancel_blocked(self):
        self.running=True
        review=self.prepare(n=2,relay=False);first=self.confirm(review)["batch"]
        self.wait_for(lambda r:r["shots"][0]["status"]=="running")
        other_cfg=dict(self.cfg,node_id="other",gpu="A6000")
        other=SimpleNamespace(**vars(self.server));other.QUEUE_OWNER_ID="fixture-other"
        other_jobs=[];hold=[True];cancelled=[False]
        def submit(body,*,ticket=None):
            if ticket:body,_=cloud.consume(ticket)
            n=len(other_jobs);k="20261231-120001-"+f"{n:08x}"
            folder=self.server.HISTORY/k;folder.mkdir();(folder/"video.mp4").write_bytes(b"other synthetic video")
            other_jobs.append(copy.deepcopy(body));return {"job_id":k}
        other.submit=submit
        other.job_status=lambda k:{"status":"cancelled" if cancelled[0] else "running" if hold[0] else "done","owned":k.startswith("20261231-120001"),"progress":37}
        other.cancel=lambda k:cancelled.__setitem__(0,True)
        # The H100/A100 batch is visible but not the second window's own batch.
        observed=q.status(other,other_cfg)
        self.assertIsNone(observed["batch"]);self.assertEqual(observed["conflict"],"")
        self.assertEqual(observed["other_batches"][0]["id"],first["id"])
        for same in (self.cfg,dict(self.cfg,node_id="alias"),dict(self.cfg,node_id="gpu-alias")):
            req=self.req(n=1,relay=False);req.update(request=secrets.token_hex(16),cloud=same)
            with self.assertRaisesRegex(ValueError,"同一物理节点"):q.command(other,req)
        req=self.req(n=2,relay=False);req.update(request="f"*32,cloud=other_cfg)
        approved=q.command(other,req)
        # One approval per exact node; scope change after review is rejected.
        fake=q.command(other,dict(req,request="c"*32))
        with self.assertRaisesRegex(ValueError,"节点已改变"):
            q.command(other,dict(op="confirm",ticket=fake["ticket"],scope=self.cfg))
        submitted=q.command(other,dict(op="confirm",ticket=approved["ticket"],scope={k:other_cfg[k] for k in ("provider","node_id","gpu","index")}))["batch"]
        # Lost response reconciles exact receipt, never another job.
        self.assertEqual(q.command(other,dict(op="receipt",id=req["request"],ticket=approved["ticket"]))["batch"]["id"],submitted["id"])
        until=time.monotonic()+4
        while not other_jobs and time.monotonic()<until:time.sleep(.025)
        self.assertEqual(len(other_jobs),1)
        self.assertEqual(q.status(other,other_cfg)["batch"]["id"],submitted["id"])
        self.assertEqual(q.status(self.server,self.cfg)["batch"]["id"],first["id"])
        with self.assertRaisesRegex(ValueError,"仅原工作台"):
            q.command(other,dict(op="stop",id=first["id"],mode="now"))
        self.assertFalse(self.cancelled)
        # The first batch completes while the second is still running.
        self.running=False
        self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(q.status(other,other_cfg,submitted["id"])["batch"]["id"],submitted["id"])
        self.assertIn(q.status(other,other_cfg)["batch"]["status"],q.LIVE)
        q.command(other,dict(op="stop",id=submitted["id"],mode="after"))
        hold[0]=False
        until=time.monotonic()+4
        while q.status(other,other_cfg)["batch"]["status"] in q.LIVE and time.monotonic()<until:time.sleep(.025)
        self.assertEqual(q.status(other,other_cfg)["batch"]["status"],"stopped")
        self.assertEqual(len(other_jobs),1)
        self.assertEqual(len(self.jobs),2)
        self.assertEqual(q.status(self.server,self.cfg,first["id"])["batch"]["status"],"done")

    def legacy_fixture(self,link=None):
        cfg=dict(self.cfg,node_id="9"*64,gpu="H100")
        key="20261231-110000-aaaaaaaa";folder=self.server.HISTORY/key;folder.mkdir()
        (folder/"job.json").write_text(json.dumps({"cloud_render":cfg}))
        if link:
            packet=folder/".video-fixture";packet.mkdir()
            (packet/"options.json").write_text(json.dumps(dict(cfg,link=link)))
        record=dict(schema=1,id="1"*32,status="running",cloud=cfg,created=1,merge=False,relay=False,
                    owner_session="legacy-owner",plans=[self.asset],shots=[dict(index=0,title="Old fixture",status="running",job=key)])
        fd=q.acquire(self.server);q.atomic(q.path(self.server),record)
        return record,fd

    def test_legacy_verified_distinct_node_continues_and_shared_guard(self):
        legacy,fd=self.legacy_fixture(link_for({"node_id":"other"}))
        try:
            prior=q.path(self.server).read_bytes()
            self.running=True
            status=q.status(self.server,self.cfg)
            self.assertIsNone(status["batch"]);self.assertEqual(status["conflict"],"")
            self.assertEqual(status["other_batches"][0]["gpu"],"H100")
            review=self.prepare(n=2);active=self.confirm(review)["batch"]
            self.wait_for(lambda r:r["id"]==active["id"] and r["shots"][0]["status"]=="running")
            self.assertEqual(q.path(self.server).read_bytes(),prior)
            legacy["status"]="done";legacy["shots"][0]["status"]="done";q.atomic(q.path(self.server),legacy)
        finally:os.close(fd)
        # The new service acquires the old-version shared gate as soon as
        # the old owner releases it. A legacy client cannot start another.
        until=time.monotonic()+3
        while time.monotonic()<until:
            check=q.acquire(self.server)
            if check is None:break
            os.close(check);time.sleep(.05)
        self.assertIsNone(check)
        self.assertEqual(q.status(self.server,self.cfg,active["id"])["batch"]["id"],active["id"])
        self.running=False;self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(len(self.jobs),2)
        self.assertEqual(q.read(self.server)["status"],"done")

    def test_legacy_unknown_or_same_node_fails_closed(self):
        for link in (None,link_for({"node_id":"alias"})):
            if link is None:
                legacy,fd=self.legacy_fixture()
            else:
                fd=q.acquire(self.server)
                folder=self.server.HISTORY/legacy["shots"][0]["job"]/".video-fixture";folder.mkdir()
                (folder/"options.json").write_text(json.dumps(dict(legacy["cloud"],link=link)))
            try:
                status=q.status(self.server,self.cfg)
                self.assertIsNone(status["batch"])
                self.assertEqual(status["conflict"],"legacy_unknown" if link is None else "same_node")
                with self.assertRaises(ValueError):self.prepare(n=1)
                self.assertEqual(self.jobs,[])
            finally:os.close(fd)

    def test_receipt_abandons_unsubmitted_ticket_without_replay(self):
        req=self.req(n=1,relay=False);review=q.command(self.server,req)
        self.assertEqual(q.command(self.server,dict(op="receipt",id=req["request"],ticket=review["ticket"])),{"not_submitted":True})
        with self.assertRaises(ValueError):self.confirm(review)
        self.assertEqual(self.jobs,[])
        self.assertEqual(q.command(self.server,dict(op="receipt",id=req["request"],ticket=review["ticket"])),{"not_submitted":True})

    def test_prior_scope_terminal_receipt_and_exact_status_survive_replacement(self):
        first=self.confirm(self.prepare(n=1))["batch"]
        self.wait_for(lambda r:r["status"]=="done")
        req=self.req(n=1);req["request"]="c"*32
        second=self.confirm(q.command(self.server,req))["batch"]
        self.wait_for(lambda r:r["id"]==second["id"] and r["status"]=="done")
        # Exact old pointer still returns its own archived record, not the new node/shot.
        restarted=SimpleNamespace(**vars(self.server));restarted.QUEUE_OWNER_ID="new-session"
        old=q.status(restarted,self.cfg,first["id"])["batch"]
        self.assertEqual(old["id"],first["id"])
        self.assertEqual(old["status"],"done")
        self.assertFalse(old["owner_local"])
        self.assertEqual(q.status(restarted,self.cfg)["history_batch"]["id"],second["id"])
        self.assertIsNone(q.status(restarted,self.cfg)["batch"])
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
    def test_cross_window_active_batch_does_not_claim_foreign_leaf(self):
        self.running=True
        review=self.prepare(n=2);self.confirm(review)
        own=self.wait_for(lambda r:r["shots"][0]["status"]=="running")
        self.assertTrue(own["owner_local"]);self.assertTrue(own["shots"][0]["job_local"])
        stranger=SimpleNamespace(**vars(self.server))
        stranger.QUEUE_OWNER_ID="other-window"
        stranger.job_status=lambda k:{"status":"unavailable","owned":False}
        before=q.read(self.server,sr.resource(self.cfg))
        foreign=q.status(stranger)["batch"]
        self.assertEqual(foreign["status"],"running")
        self.assertFalse(foreign["owner_local"])
        self.assertEqual(foreign["shots"][0]["job"],own["shots"][0]["job"])
        self.assertFalse(foreign["shots"][0]["job_local"])
        self.assertIsNone(foreign["shots"][0]["progress"])
        self.assertEqual(before,q.read(self.server,sr.resource(self.cfg)))
        self.assertEqual(len(self.jobs),1)
        # Old version records lack an owner marker, but the explicit local
        # job status still proves that the observer must not poll the leaf.
        old=copy.deepcopy(before);old.pop("owner_session")
        legacy=q.public(stranger,old)
        self.assertFalse(legacy["owner_local"]);self.assertFalse(legacy["shots"][0]["job_local"])
        self.running=False
        self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(q.status(stranger)["batch"]["status"],"done")
        self.assertEqual(len(self.jobs),2)

    def test_terminal_race_does_not_mark_success_interrupted(self):
        review=self.prepare();_,r,_=q.PENDING[review["ticket"]]
        r["status"]="running";q.save(self.server,r)
        original=q.acquire
        def complete_before_lock(server,resource=None):
            latest=q.read(server,sr.resource(self.cfg));latest["status"]="done"
            for s in latest["shots"]:s["status"]="done"
            q.save(server,latest)
            return original(server,resource)
        with patch.object(q,"acquire",side_effect=complete_before_lock):
            self.assertEqual(q.status(self.server)["batch"]["status"],"done")
        self.assertEqual(q.read(self.server,sr.resource(self.cfg))["status"],"done")
        self.assertEqual(self.jobs,[])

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


    def test_explicit_auto_uses_selected_previous_at_reported_fps(self):
        req=self.req(relay=False,n=3)
        req["shots"][0]["index"]=1
        req["shots"][1]["index"]=4
        req["shots"][2]["index"]=7
        req["shots"][1]["carry"]="auto"
        req["shots"][2]["carry"]="off"
        review=q.command(self.server,req)
        self.assertEqual(review["shots"][1]["predecessor_index"],1)
        self.assertEqual(review["shots"][1]["continuation"],"auto_frame")
        self.assertEqual(review["shots"][2]["continuation"],"")
        self.confirm(review)
        final=self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(len(self.jobs),3)
        self.assertEqual(self.jobs[1]["params"]["refs"]["images"],[self.asset,self.frame])
        self.assertEqual(self.jobs[2]["params"]["refs"]["images"],[self.asset])
        info=final["shots"][1]["continuation_info"]
        self.assertEqual((info["frame_index"],info["fps"],info["frames"]),(74,"25",75))
        self.assertEqual(info["source"],final["shots"][0]["output"])

    def test_auto_t2v_converts_to_i2v_with_one_review(self):
        req=self.req(relay=False)
        for shot in req["shots"]:
            shot["params"]["mode"]="t2v"
            shot["params"].pop("refs")
        req["shots"][1]["carry"]="auto"
        review=q.command(self.server,req)
        self.assertEqual(review["shots"][1]["result_mode"],"i2v")
        self.assertFalse(self.jobs)
        self.confirm(review)
        final=self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual([j["params"]["mode"] for j in self.jobs],["t2v","i2v"])
        self.assertEqual(self.jobs[1]["params"]["image_path"],self.frame)
        self.assertEqual(final["shots"][1]["continuation_info"]["frame_index"],74)

    def test_off_overrides_global_relay(self):
        req=self.req(relay=True)
        req["shots"][1]["carry"]="off"
        review=q.command(self.server,req)
        self.assertFalse(review["continuation"])
        self.confirm(review)
        self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual(self.jobs[1]["params"]["refs"]["images"],[self.asset])

    def test_duplicate_indices_and_first_auto_rejected(self):
        req=self.req(relay=False)
        req["shots"][0]["carry"]="auto"
        with self.assertRaises(ValueError):q.command(self.server,req)
        req["shots"][0]["carry"]=0
        req["shots"][1]["index"]=0
        with self.assertRaises(ValueError):q.command(self.server,req)
        self.assertFalse(self.jobs)

    def test_failed_previous_prevents_auto_and_no_reference_processing(self):
        req=self.req(relay=False)
        req["shots"][1]["carry"]="auto"
        self.fail_first=True
        review=q.command(self.server,req)
        self.confirm(review)
        final=self.wait_for(lambda r:r["status"]=="error")
        self.assertEqual(len(self.jobs),1)
        self.assertEqual(final["shots"][1]["status"],"blocked")
        self.assertIsNone(final["shots"][1]["continuation_info"])

    def test_cancel_current_prevents_auto_successor(self):
        req=self.req(relay=False);req["shots"][1]["carry"]="auto"
        self.running=True
        review=q.command(self.server,req)
        self.confirm(review)
        active=self.wait_for(lambda r:r["shots"][0]["status"]=="running")
        q.command(self.server,{"op":"stop","id":active["id"],"mode":"now"})
        final=self.wait_for(lambda r:r["status"]=="stopped")
        self.assertTrue(self.cancelled)
        self.assertEqual(len(self.jobs),1)
        self.assertEqual([s["status"] for s in final["shots"]],["stopped","stopped"])

    def test_cancel_waits_for_cleanup_before_releasing_batch(self):
        self.running=True
        cleanup=[False]
        old=self.server.job_status
        def check(k):
            if self.cancelled and not cleanup[0]:return {"status":"cancelling","owned":True}
            return old(k)
        self.server.job_status=check
        review=self.prepare(n=2);self.confirm(review)
        active=self.wait_for(lambda r:r["shots"][0]["status"]=="running")
        q.command(self.server,{"op":"stop","id":active["id"],"mode":"now"})
        stopping=self.wait_for(lambda r:r["status"]=="stopping" and self.cancelled)
        self.assertEqual(len(self.jobs),1)
        self.assertEqual(stopping["shots"][0]["status"],"running")
        self.assertIsNone(q.acquire(self.server,sr.resource(self.cfg)))
        cleanup[0]=True
        final=self.wait_for(lambda r:r["status"]=="stopped")
        self.assertEqual([x["status"] for x in final["shots"]],["stopped","stopped"])
        self.assertEqual(len(self.jobs),1)

    def test_restart_auto_batch_never_replays(self):
        req=self.req(relay=False);req["shots"][1]["carry"]="auto"
        review=q.command(self.server,req)
        _,record,_=q.PENDING[review["ticket"]]
        q.save(self.server,record)
        self.assertEqual(q.status(self.server)["batch"]["status"],"interrupted")
        self.assertFalse(self.jobs)

    def test_auto_conflicts_with_explicit_frame_zero(self):
        req=self.req(relay=False)
        req["shots"][1]["carry"]="auto"
        req["shots"][1]["params"]["guides"]=[{"frame":0,"path":self.asset}]
        with self.assertRaises(ValueError):q.command(self.server,req)
        self.assertFalse(self.jobs)

    def test_random_seed_frozen_before_confirmation(self):
        req=self.req(relay=False)
        review=q.command(self.server,req)
        seeds=[s["seed"] for s in review["shots"]]
        self.assertTrue(all(0<=s<2**31 for s in seeds))
        self.confirm(review)
        self.wait_for(lambda r:r["status"]=="done")
        self.assertEqual([j["params"]["seed"] for j in self.jobs],seeds)


class ActualLastFrameTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs ffmpeg and ffprobe")
    def test_actual_tail_frame_uses_real_25fps_clip(self):
        import materials
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);hist=root/"history";hist.mkdir()
            name="20261231-120000-00000000.mp4";folder=hist/name[:-4];folder.mkdir()
            movie=folder/"video.mp4"
            subprocess.run(["ffmpeg","-v","error","-nostdin","-f","lavfi","-i","color=red:s=64x64:r=25:d=0.6",
                            "-f","lavfi","-i","color=blue:s=64x64:r=25:d=0.4","-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(movie)],check=True)
            uploads=root/"uploads";uploads.mkdir()
            server=SimpleNamespace(HISTORY=hist,assets=materials.Library(uploads))
            with patch.object(jobs,"video_file",return_value=str(movie)),patch.object(jobs,"media",side_effect=lambda x:str(uploads/x)):
                frame,detail=q.last_usable_frame(server,name)
            self.assertEqual((detail["frames"],detail["frame_index"],detail["fps"]),(25,24,"25"))
            self.assertEqual(detail["count_basis"],"decoded")
            rgb=subprocess.check_output(["ffmpeg","-v","error","-i",str(uploads/frame),"-vf","scale=1:1","-pix_fmt","rgb24","-frames:v","1","-f","rawvideo","-"])
            r,g,b=rgb[:3]
            self.assertGreater(b,r+120)
