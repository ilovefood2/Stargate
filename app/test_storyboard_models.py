"""Exercise the normal storyboard planner, confirmation and merge with a fake render node."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cloud
import jobs
import magi_fetch
import model_paths
import pipeline as g
import ssh_node
import storyboard_queue as queue
import video_models as vm
from test_storyboard_queue import link_for
import storyboard_resources as sr


class Board(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        history=root/"history";history.mkdir()
        runtime=root/"runtime";runtime.mkdir()
        self.frame="b"*32+".png"
        self.path=runtime/self.frame
        self.path.write_bytes(b"synthetic frame")
        self.cfg=dict(provider="hyperstack",profile="workbench",gpu="H100",index=0,node_id="fixture",minutes=20,
                      rate=2.,cache=True)
        self.server=SimpleNamespace(HISTORY=history,RT=runtime,QUEUE_OWNER_ID="test",
            assets=SimpleNamespace(last_frame=lambda *args:{"path":self.frame}),
            active=lambda:[],submit=self.submit,job_status=lambda key:dict(status="done",owned=True))
        self.calls=[]
        for ctx in (patch.dict(queue.PENDING,{},clear=True),patch.dict(cloud.PENDING,{},clear=True),
                    patch.object(cloud,"status",return_value=dict(installed={"hyperstack":True})),
                    patch.object(ssh_node,"options",side_effect=lambda cfg:dict(cfg)),
                    patch.object(ssh_node,"lookup",side_effect=link_for),
                    patch.object(ssh_node,"saved",return_value={"cards":[dict(uuid=link_for(self.cfg)["uuid"],gpu="H100",total=81920)]}),
                    patch.object(ssh_node,"storage_preflight",return_value={"ready":True,"free":800<<30}),
                    patch.object(model_paths,"read",return_value={}),patch.object(model_paths,"CONFIG",root/"models.json"),
                    patch.multiple(jobs,HISTORY=history,UPLOADS=runtime),patch.object(g,"RUNTIME",runtime)):
            stack.enter_context(ctx)

    def submit(self,body,*,ticket):
        self.assertIsNone(body)
        body,_=cloud.consume(ticket)
        self.assertEqual(body["cloud"],self.cfg)
        spec=jobs.resolve(body)
        self.calls.append(body)
        key="20270101-120000-"+f"{len(self.calls):08d}"
        folder=self.server.HISTORY/key
        folder.mkdir()
        fps=spec.get("fps",24)
        frames=max(1,round(spec["seconds"]*fps))
        if getattr(self,"bad_exact",False):frames-=1
        w,h=(spec["output_width"],spec["output_height"]) if body["model"]==vm.LTX25 else (192,128)
        g.ff("-f","lavfi","-i",f"color=red:s={w}x{h}:r={fps}","-frames:v",str(frames),
             "-pix_fmt","yuv420p","-c:v","libx264",folder/"video.mp4")
        return dict(job_id=key)

    def request(self,model,durations,merge=True):
        shots=[]
        for i,length in enumerate(durations):
            p=dict(seed=61581+i,prompt="Test "+str(i),seconds=length,duration_mode="manual")
            if model in magi_fetch.VARIANTS:
                p.update(mode="magi2",magi_mode="t2v",aspect="16:9",fps=24,steps=6,resolution=352,
                         magi_lora=1.,refs=dict(images=[],videos=[],audios=[]))
            else:
                p.update(mode="diffusers_video",resolution="480",steps=30,portrait=False)
                if model==vm.VACE:p.update(vace_mode="t2v",guidance=4.5,conditioning_scale=.8)
                if model in ("ltx","hunyuan"):
                    p.update(license_use_confirmed=True,license_region_confirmed=True,license_node_region="CA",
                             license_user_region="CA",license_use="academic_research" if model=="ltx" else "license_permitted")
            shots.append(dict(index=i,title=f"shot {i}",params=p,model=model,source=None,carry="off",
                              sound="generate",slice=False,range=dict(start=0,end=length),**{"pass":False}))
        return dict(op="prepare",request="e"*32,shots=shots,cloud=self.cfg.copy(),merge=merge,relay=False)

    def finish(self,review,licenses=None):
        confirm=dict(op="confirm",ticket=review["ticket"])
        if licenses is not None:confirm["licenses"]=licenses
        queue.command(self.server,confirm)
        until=time.monotonic()+20
        while time.monotonic()<until:
            batch=queue.status(self.server)["batch"]
            if batch and batch["status"] not in queue.LIVE:break
            time.sleep(.05)
        self.assertEqual(batch["status"],"done",batch)
        return batch

    def exact_ltx_batch(self):
        from test_storyboard_bundle import fixture
        m,files=fixture();request=self.request(vm.LTX25,[65/24,4,80/24])
        self.cfg.update(gpu="A6000",minutes=120,rate=.55);request["cloud"]=self.cfg.copy()
        ids={}
        for n,(name,data) in enumerate(files.items()):
            ident=f"{n+1:032x}.png";ids[name]=ident;(self.server.RT/ident).write_bytes(data)
        for entry,shot in zip(request["shots"],m["shots"]):
            keys=shot["keyframes"];p=entry["params"];p.update(resolution="720",quality="720",steps=11,seed=42,
                ltx25_mode="flf2v",ltx25_offload="disk",ltx25_strength=.8,license_use_confirmed=True,
                license_use="license_permitted",image_path=ids[keys[0]["file"]],last_image_path=ids[keys[-1]["file"]])
            if len(keys)>2:
                p.pop("image_path");p.pop("last_image_path")
                p.update(ltx25_mode="ref2v",refs=dict(images=[ids[k["file"]] for k in keys],videos=[],audios=[]),
                         ltx25_keyframe_indices=[k["frame"] for k in keys])
            entry.update(exact=dict(frames=shot["frames"],fps=24),sound="")
        return request
    def test_ltx_exact_three_shots_one_scope_and_merge(self):
        request=self.exact_ltx_batch()
        with patch.object(ssh_node,"licensed_preflight",return_value={"ready":True}),patch.object(ssh_node,"saved",return_value={"cards":[dict(uuid=link_for(self.cfg)["uuid"],gpu="A6000",total=46068,free=46000,driver=570)]}):
            review=queue.command(self.server,request)
            self.assertEqual((review["count"],review["paid_count"],review["executions"]),(3,3,3))
            self.assertEqual(review["download_gb"],0);self.assertEqual(review["max_download_gb"],0)
            self.assertEqual([r["exact"]["frames"] for r in review["shots"]],[65,96,80])
            self.assertEqual(self.calls,[])
            self.assertEqual([len(r["assets"]) for r in review["shots"]],[2,5,3])
            request["shots"][1]["params"]["ltx25_keyframe_indices"]=[0,1,2,3,95]
            result=self.finish(review,licenses=[0,1,2])
            self.assertEqual(len(self.calls),3)
            self.assertEqual(self.calls[1]["params"]["ltx25_keyframe_indices"],[0,17,39,55,95])
            v,d,a=g.probe(jobs.video_file(result["output"]))
            self.assertEqual((v["width"],v["height"],v["nb_frames"],v["avg_frame_rate"],a),(1280,720,"241","24/1",False))
    def test_ltx_wrong_frame_count_stops_batch(self):
        request=self.exact_ltx_batch();self.bad_exact=True
        with patch.object(ssh_node,"licensed_preflight",return_value={"ready":True}),patch.object(ssh_node,"saved",return_value={"cards":[dict(uuid=link_for(self.cfg)["uuid"],gpu="A6000",total=46068,free=46000,driver=570)]}):
            review=queue.command(self.server,request);queue.command(self.server,dict(op="confirm",ticket=review["ticket"],licenses=[0,1,2]))
            until=time.monotonic()+20
            while time.monotonic()<until:
                batch=queue.status(self.server)["batch"]
                if batch and batch["status"] not in queue.LIVE:break
                time.sleep(.05)
            self.assertEqual(batch["status"],"error");self.assertEqual(len(self.calls),1)
            self.assertEqual(batch["shots"][1]["status"],"blocked")
    def test_exact_duration_not_silently_split(self):
        req=self.exact_ltx_batch();entry=req["shots"][0]
        entry["exact"]["frames"]=121;entry["params"].update(seconds=121/24)
        with self.assertRaises(ValueError):queue.command(self.server,req)
    def test_vace_four_shots_exact_timeline(self):
        durations=[4,6,2.25,2.75]
        request=self.request(vm.VACE,durations)
        review=queue.command(self.server,request)
        self.assertEqual((review["count"],review["paid_count"],review["executions"]),(4,5,5))
        self.assertEqual([r["seconds"] for r in review["shots"]],[4,3,3,2.25,2.75])
        self.assertEqual(review["timeout_minutes"],100)
        self.assertTrue(all(r["silent"] and r["requested_audio"] for r in review["shots"]))
        self.assertEqual(review["download_gb"],75.14)
        self.assertEqual(self.calls,[])
        request["shots"][0]["params"]["prompt"]="changed after review"
        batch=self.finish(review)
        self.assertEqual(len(self.calls),5)
        self.assertEqual(len(batch["shots"]),4)
        self.assertEqual(self.calls[0]["params"]["prompt"],"Test 0")
        self.assertEqual(self.calls[2]["params"]["vace_mode"],"i2v")
        self.assertEqual(self.calls[2]["params"]["image_path"],self.frame)
        for row,seconds in zip(batch["shots"],durations):
            info,d,_=g.probe(jobs.video_file(row["output"]))
            self.assertAlmostEqual(d,seconds,places=2)
            self.assertEqual(int(info["nb_frames"]),round(16*seconds))
        info,d,_=g.probe(jobs.video_file(batch["output"]))
        self.assertAlmostEqual(d,15,places=2)
        self.assertEqual(int(info["nb_frames"]),240)

    def test_all_magi_tiers_and_frozen_manifest(self):
        for i,model in enumerate(magi_fetch.VARIANTS):
            req=self.request(model,[4,6,2.25,2.75])
            req["request"]=str(i+1)*32
            r=queue.command(self.server,req)
            self.assertEqual(r["paid_count"],4)
            self.assertFalse(any(x["silent"] for x in r["shots"]))
            self.assertGreater(r["download_gb"],100)
            self.assertEqual(r["max_download_gb"],round(sum(w["size"] for w in magi_fetch.manifest(model))*4/1e9,2))
            self.assertEqual([x["seconds"] for x in r["shots"]],[4,6,2.25,2.75])
        batch=self.finish(r)
        self.assertEqual(len(self.calls),4)
        self.assertTrue(all(x["model"]==model for x in self.calls))
        self.assertAlmostEqual(g.probe(jobs.video_file(batch["output"]))[1],15,places=2)

    def test_magi_long_shot_no_global_merge(self):
        req=self.request(next(iter(magi_fetch.VARIANTS)),[18],False)
        review=queue.command(self.server,req)
        self.assertEqual([r["seconds"] for r in review["shots"]],[9,9])
        batch=self.finish(review)
        self.assertEqual(self.calls[1]["params"]["magi_mode"],"i2v")
        self.assertEqual(self.calls[1]["params"]["refs"]["images"],[self.frame])
        self.assertAlmostEqual(g.probe(jobs.video_file(batch["output"]))[1],18,places=2)

    def test_diffusers_and_per_shot_license(self):
        for i,key in enumerate(("wan21","hunyuan","ltx")):
            req=self.request(key,[6.25,2.75])
            req["request"]=str(i+1)*32
            review=queue.command(self.server,req)
            self.assertEqual(review["executions"],3)
            self.assertAlmostEqual(sum(row["seconds"] for row in review["shots"]),9)
            self.assertTrue(all(row["needs_license"]==(key!="wan21") for row in review["shots"]))
            if key!="wan21":
                with self.assertRaisesRegex(ValueError,"逐镜确认"):
                    queue.command(self.server,dict(op="confirm",ticket=review["ticket"]))
        self.assertFalse(self.calls)
        reviewed=queue.command(self.server,self.request("ltx",[1.25,2.5]))
        batch=self.finish(reviewed,[0,1])
        self.assertNotIn("license_user_region",queue.path(self.server,sr.resource(self.cfg)).read_text())
        self.assertEqual(len(batch["shots"]),2)

    def h3(self,model,times):
        request=self.request(model,times)
        for row in request["shots"]:
            p=row["params"]
            p.update(mode="t2v",width=192,height=128,sampler_name="euler",quality="native",steps=20)
            p.pop("resolution")
            p.pop("portrait")
            if model in vm.SULPHUR_MODELS:
                p.update(license_use_confirmed=True,license_use="license_permitted",
                         license_region_confirmed=True,license_user_region="CA",license_node_region="CA")
        return request

    def test_h3_and_sulphur_segment_review(self):
        for i,model in enumerate((jobs.FL,jobs.FL_INT8,vm.SULPHUR_CLOUD)):
            req=self.h3(model,[16,4])
            req["request"]=str(i+1)*32
            review=queue.command(self.server,req)
            self.assertEqual([e["seconds"] for e in review["shots"]],[8,8,4])
            self.assertEqual(review["shots"][0]["needs_license"],model==vm.SULPHUR_CLOUD)
            self.assertEqual(review["shots"][1]["result_mode"],"i2v")

    def test_one_frame_and_h3_trim(self):
        tiny=queue.command(self.server,self.h3(jobs.FL,[1/24]))
        self.assertEqual(tiny["shots"][0]["seconds"],1/24)
        self.assertAlmostEqual(tiny["shots"][0]["render_seconds"],5/24)
        out=self.finish(tiny)
        self.assertEqual(int(g.probe(jobs.video_file(out["output"]))[0]["nb_frames"]),1)

    def test_keyframes_overlap_mask_and_sound_across_segments(self):
        entry=self.h3(jobs.REF,[20])["shots"][0]
        p=entry["params"]
        p.update(mode="ref2v",guides=[dict(frame=n,path=self.frame) for n in (15,240,370)])
        parts=queue.split_entry(entry,True)
        self.assertEqual([[g["frame"] for g in q["params"]["guides"]] for q in parts],[[15],[0,130]])
        self.assertEqual(parts[1]["carry"],"off")
        p.pop("guides")
        entry["carry"]=56
        p.update(seconds=15)
        parts=queue.split_entry(entry,True)
        self.assertEqual([q["carry"] for q in parts],[56,"auto"])
        self.assertEqual(sum(q["params"]["seconds"] for q in parts),15)
        entry["carry"]="off"
        p.update(mode="viggle",swap_engine="metal",seconds=130,swap_start=3,swap_end=133,
                 swap_audio="part",audio_in=62,audio_out=67,segment_mask={"start":4,"end":134})
        a,b=[e["params"] for e in queue.split_entry(entry,True)]
        self.assertEqual((a["swap_end"],b["swap_start"],b["segment_mask"]["start"]),(68,68,69))
        self.assertEqual((a["audio_out"],b["audio_in"],b["audio_out"]),(65,0,2))

    def test_large_plan_compact_journal(self):
        raw=self.request(vm.VACE,[6000])
        raw["shots"][0]["params"]["prompt"]="Test "*780
        entry=queue.normalize_entry(raw["shots"][0],0)
        parts=queue.split_entry(entry,True)
        self.assertEqual(len(parts),1200)
        for e in parts:e["assets"]={self.frame:[]}
        parts[0]["more"]=parts[1:]
        persisted=queue.journal(dict(status="queued",plans=parts[:1]))
        self.assertEqual(persisted["plans"],[self.frame])
        entry["params"]["seconds"]=1e100
        with self.assertRaisesRegex(ValueError,"内存"):queue.split_entry(entry,True)

    def test_no_fixed_generated_shot_or_timeline_ceiling(self):
        for durations in ([601],[1]*130):
            req=self.request(vm.VACE,durations)
            req["request"]=("f" if len(durations)==1 else "d")*32
            r=queue.command(self.server,req)
            self.assertEqual(r["count"],len(durations))
            self.assertEqual(sum(x["seconds"] for x in r["shots"]),sum(durations))
        self.assertGreater(len(queue.split_entry(queue.normalize_entry(self.request("wan21",[2600])["shots"][0],0),True)),512)
        self.assertFalse(self.calls)

    def test_cancel_after_segment_stops_before_next_upload(self):
        req=self.request(vm.VACE,[11,2])
        review=queue.command(self.server,req)
        def stop_after(job):
            queue.command(self.server,dict(op="stop",id=review["request"],mode="after"))
            return dict(status="done",owned=True)
        self.server.job_status=stop_after
        _,record,_=queue.PENDING[review["ticket"]]
        record["owner_session"]=self.server.QUEUE_OWNER_ID
        queue.run(self.server,record,queue.acquire(self.server,record["resource"]))
        self.assertEqual(len(self.calls),1)
        self.assertEqual(record["status"],"stopped")
        self.assertEqual(record["shots"][0]["status"],"stopped")
        self.assertTrue(jobs.video_file(record["shots"][0]["output"]))

    def test_split_never_changes_runtime(self):
        for key in [*vm.MODELS,*magi_fetch.VARIANTS]:
            shot=self.request(key,[35.75])["shots"][0]
            for node in (True,False):
                with self.subTest(key=key,node=node):
                    if key==vm.LTX25:
                        with self.assertRaises(ValueError):queue.split_entry(queue.normalize_entry(shot,0),node)
                        continue
                    pieces=queue.split_entry(queue.normalize_entry(shot,0),node)
                    self.assertAlmostEqual(sum(e["params"]["seconds"] for e in pieces),35.75)
                    self.assertTrue(all(e["model"]==key for e in pieces))
                    self.assertTrue(all(0<e["params"]["seconds"]<=(15 if node else 5) for e in pieces))
                    self.assertEqual(shot["params"]["seconds"],35.75)
