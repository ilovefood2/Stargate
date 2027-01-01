"""Synthetic jobs. No test touches credentials, a real GPU or the network."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud,cloud_bridge,colab_transfer,colab_workbench as wb
import cuda_workbench,deepinfra_client as di
import jobs,pipeline as g,studio_server as server,model_paths as mp


def request(mode="t2v",provider="colab",**kwargs):
    model=jobs.REF if mode in ("ref2v","viggle") else jobs.FL
    p=dict(mode=mode,quality="native",width=192,height=128,prompt="Wind.",steps=20,
           sampler_name="euler",seconds=3,duration_mode="manual",seed=7)
    p.update(kwargs)
    return dict(model=model,params=p,cloud=dict(provider=provider,minutes=45))


class Workbench(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.name="20261229-110223-1234abcd.mp4"
        self.img="1"*32+".png"
        self.movie="2"*32+".mp4"
        self.track="3"*32+".wav"
        for p in (patch.multiple(server,HISTORY=self.root,tasks={},running={},source_of={},waiting=queue.Queue()),
                  patch.object(g,"RUNTIME",self.root),
                  patch.multiple(jobs,UPLOADS=self.root,HISTORY=self.root,MODELS=self.root,WEIGHTS=self.root),
                  patch.dict(mp.DEFAULTS,{k:self.root/k for k in mp.DEFAULTS if k!="image"}),
                  patch.object(mp,"read",return_value={}),patch.object(cloud,"PENDING",{}),
                  patch.object(cloud,"status",return_value={"installed":{"colab":True,"deepinfra":True}})):
            p.start()
            self.addCleanup(p.stop)
        if self._testMethodName!="test_login_probe_never_starts_a_session":
            probe=patch.object(cloud,"balance",return_value=dict(connected=True,eligible=["A100"],denied=["H100"]))
            probe.start()
            self.addCleanup(probe.stop)
        self.received=[]

    def test_bf16_profile(self):
        self.samples()
        cfg=dict(provider="hyperstack",gpu="H100",minutes=60,index=0,cache=True,rate=0,profile="workbench")
        self.assertNotIn(jobs.REF_BF16,jobs.catalog()[0])
        self.assertIn(jobs.CLIP_BF16,jobs.catalog_ui(remote=True)["text_encoders"])
        for mode,steps in [("viggle",20),("ref2v",25)]:
            q=request(mode,provider="hyperstack",clip_name=jobs.CLIP_BF16,steps=steps,
                      refs=dict(images=[self.img],videos=[],audios=[]),width=1920,height=1088)
            q["model"]=jobs.REF_BF16
            if mode=="viggle":
                q["params"].update(swap_engine="metal",source_video=self.movie,ref_images=[self.img],
                                  swap_start=0,swap_end=4,short_edge=736,swap_window=73,swap_preset="20")
            s=wb.resolve(q,cfg)
            self.assertEqual(s["steps"],steps)
            self.assertEqual(set(s["weights"]),{"base","clip","video","audio"})
            for slot,filename in (("base",jobs.REF_BF16),("clip",jobs.CLIP_BF16),("video",jobs.VIDEO),("audio",jobs.AUDIO)):
                self.assertEqual(s["weights"][slot],wb.CATALOG[filename])
            self.assertEqual(s["cuda"]["dtype"],"BF16")
            self.assertFalse(s["cuda"]["int8_weights"] or s["cuda"]["retain"])
            self.assertEqual(wb.review(s)["download"],97.55)
            for change in (dict(clip_name=jobs.CLIP),dict(lora_name=jobs.PIKA),dict(steps=6)):
                with self.assertRaises(ValueError):wb.resolve(dict(q,params=dict(q["params"],**change)),cfg)
            with self.assertRaises(ValueError):cloud.resolve(dict(q,cloud=dict(cfg,tela={})),jobs.media)
            with self.assertRaises(ValueError):jobs.resolve(dict(model=q["model"],params=q["params"]))

    def test_sulphur_series_uses_pinned_variant_per_mode(self):
        import video_models as vm
        self.samples()
        for remote in (False,True):
            entries={m["name"]:m for m in jobs.catalog_ui(remote)["models"] if m.get("sulphur_bf16")}
            self.assertEqual(set(entries),set(vm.SULPHUR_BF16))
            for name,row in entries.items():
                self.assertEqual(row["available"],remote)
                self.assertEqual(row["variant"],"ref2va" if name==vm.SULPHUR_REF else "fl2va")
                self.assertTrue(row["sulphur"])
        cfg=dict(provider="hyperstack",gpu="H100",minutes=60,index=0,cache=True,rate=0,profile="workbench")
        for mode in ("t2v","i2v","flf2v","ref2v","viggle"):
            ref=mode in ("ref2v","viggle")
            q=request(mode,provider="hyperstack",license_use="license_permitted",license_use_confirmed=True,
                      license_region_confirmed=True,license_user_region="CA",license_node_region="CA")
            q["model"]=vm.SULPHUR_REF if ref else vm.SULPHUR_CLOUD
            p=q["params"]
            if mode in ("i2v","flf2v"):p["image_path"]=self.img
            if mode=="flf2v":p["last_image_path"]=self.img
            if mode=="ref2v":p["refs"]=dict(images=[self.img],videos=[],audios=[])
            if mode=="viggle":
                p.update(swap_engine="metal",source_video=self.movie,ref_images=[self.img],
                         swap_start=0,swap_end=4,short_edge=736,swap_window=73,swap_preset="20")
            s=wb.resolve(q,cfg)
            self.assertEqual(s["weights"]["base"],vm.SULPHUR_BF16[q["model"]])
            self.assertEqual(s["weight_names"]["base"],"s3_ref2va.safetensors" if ref else "s3.safetensors")
            self.assertIn("Ref2VA" if ref else "FL2VA"," ".join(wb.review(s)["notes"]))
            self.assertEqual(s["model_license"],vm.LICENSE_SCOPE["sulphur"])
            self.assertFalse(s["cuda"]["int8_weights"] or s["cuda"]["retain"])
            self.assertEqual(s["mode"],"ref2v" if ref else mode)
            with self.assertRaises(ValueError):wb.resolve(dict(q,model=vm.SULPHUR_CLOUD if ref else vm.SULPHUR_REF),cfg)
            with self.assertRaises(ValueError):wb.resolve(dict(q,params=dict(p,license_use_confirmed=False)),cfg)
            with self.assertRaises(ValueError):wb.resolve(q,dict(cfg,provider="deepinfra"))
            with self.assertRaises(ValueError):wb.resolve(q,dict(cfg,tela={"enabled":True}))
            with self.assertRaises(ValueError):jobs.resolve(dict(model=q["model"],params=p))
        with self.assertRaisesRegex(ValueError,"H3"):wb.resolve(dict(q,params=dict(p,swap_engine="viggle")),cfg)
        self.assertNotEqual(vm.SULPHUR_REMOTE["sha256"],vm.SULPHUR_BF16[vm.SULPHUR_REF]["sha256"])

    def test_bf16_scratch_budget(self):
        import ssh_runner as ssh
        from types import SimpleNamespace
        folder=self.root/"fresh"
        folder.mkdir()
        item=dict(revision="rev",file="diffusion_models/base.safetensors",size=128)
        with patch.object(ssh,"magi_storage",side_effect=ssh.Stop("ephemeral_mount")):
            with self.assertRaisesRegex(ssh.Stop,"ephemeral_mount"):ssh.bf16_storage({},True)
        with patch.object(ssh,"magi_storage",return_value=folder),patch.object(ssh,"private_dir",return_value=folder), \
                patch.object(ssh.shutil,"disk_usage",return_value=SimpleNamespace(free=6<<30)):
            with self.assertRaisesRegex(ssh.Stop,"bf16_disk"):ssh.bf16_storage(dict(base=item),True)
            p=folder/item["revision"]/item["file"]
            p.parent.mkdir(parents=True)
            p.write_bytes(bytes(128))
            self.assertEqual(ssh.bf16_storage(dict(base=item),True),folder)
            with self.assertRaisesRegex(ssh.Stop,"bf16_disk"):ssh.bf16_storage(dict(base=item),False)

    def samples(self):
        g.ff("-f","lavfi","-i","testsrc2=size=192x128:rate=24","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
             "-t","4.5","-c:v","libx264","-c:a","aac",self.root/self.movie)
        g.ff("-i",self.root/self.movie,"-frames:v","1",self.root/self.img)
        g.ff("-i",self.root/self.movie,"-vn",self.root/self.track)
        folder=self.root/self.name[:-4]
        folder.mkdir()
        shutil.copy(self.root/self.movie,folder/"video.mp4")

    def render(self,req):
        plan=cloud.prepare(req,jobs.media)
        key=server.submit(None,ticket=plan["ticket"])["job_id"]
        _,body=server.waiting.get_nowait()
        real=g.run
        def standin(args,*a,**kw):
            if not any(str(x).endswith("cloud_bridge.py") for x in args):return real(args,*a,**kw)
            tmp=Path(args[-1])
            with zipfile.ZipFile(tmp/"input.zip") as z:
                self.assertFalse(any(x.endswith((".safetensors",".gguf")) for x in z.namelist()))
                self.assertTrue({"cuda_optim.py","cuda_reuse.py"}.issubset(z.namelist()))
                self.assertNotIn(str(self.root).encode(),z.read("job.json"))
                self.assertNotIn(self.movie.encode(),z.read("job.json"))
                job=json.loads(z.read("job.json"))
                self.assertEqual("tela_sm80.py" in z.namelist(),job.get("gpu") in ("A100","H100","H200") and "tela" in job)
                self.received.append(job)
            with zipfile.ZipFile(tmp/"result.zip","w") as z:
                for i,p in enumerate(job["parts"]):
                    dims=p.get("refine",p)
                    source=f"color=c=blue:s={dims['width']}x{dims['height']}:r=24"
                    if p["mode"]=="image":
                        path=tmp/f"result{i}.png"
                        g.ff("-f","lavfi","-i",source,"-frames:v","1",path)
                    else:
                        path=tmp/f"result{i}.mp4"
                        g.ff("-f","lavfi","-i",source,"-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
                             "-t",str(p["frames"]/24),"-c:v","libx264","-c:a","aac",path)
                    z.write(path,path.name)
        with patch.object(g,"run",side_effect=standin):
            jobs.work(json.loads(json.dumps(body)),self.root/key)
        server.tasks[key]["status"]="done"
        server.release_holds(server.tasks[key])
        return self.root/key

    def test_short_colab_jobs_keep_every_step(self):
        req=request(steps=4,lora_name=jobs.PI4,reuse="core")
        spec=jobs.resolve(req)
        self.assertEqual(spec["steps"],4)
        self.assertEqual(spec["cuda"]["reuse"],"")
        self.assertTrue(spec["cuda"]["reuse_blocked"])
        self.assertIn("所有步骤完整计算","".join(wb.review(spec)["acceleration"]["zh"]))

    def test_review_and_transmitted_policy_match(self):
        req=request(metal_mode="quality",reuse="core",steps=20)
        plan=cloud.prepare(req,jobs.media)
        self.assertIn("14/20"," ".join(plan["acceleration"]["zh"]))
        cloud.consume(plan["ticket"])
        out=self.render(req)
        s=self.received[-1]["parts"][0]
        self.assertEqual(s["cuda"]["reuse"],"core")
        self.assertEqual(s["cuda"]["mode"],"quality")
        self.assertEqual((s["seed"],s["steps"],s["sampler"]),(7,20,"euler"))
        self.assertEqual(s["cuda"],json.loads((out/"job.json").read_text())["cloud_render"]["cuda"])
        img=request("image",width=512,height=512,quantize=6,steps=40,step_cache_ratio=.25)
        self.render(img)
        opt=self.received[-1]["parts"][0]["cuda"]
        self.assertEqual((opt["quant"],opt["requested"],opt["ratio"]),("INT8",6,.25))
        self.assertNotIn("cuda",jobs.resolve(request(provider="deepinfra",width=960,height=544)))

    def test_remote_catalog_without_mac_weights(self):
        info=jobs.catalog_ui(remote=True)
        self.assertTrue(any(m["remix"] for m in info["models"]))
        self.assertIn(jobs.CLIP,info["text_encoders"])
        for m in info["models"]:self.assertTrue(m["available"])
        self.assertNotIn(jobs.REMIX_REF,jobs.catalog()[0])

    def test_fusion_eight_is_distinct_from_turbo_and_pika(self):
        self.assertNotIn(jobs.FUSION8,jobs.catalog()[3])
        info=jobs.catalog_ui(remote=True)
        self.assertEqual([m["name"] for m in info["models"] if m.get("fusion_base")],[jobs.REF])
        self.assertEqual([l["name"] for l in info["loras"] if l.get("fusion")],[jobs.FUSION8])
        (self.root/self.img).write_bytes(b"reference")
        body=request("ref2v",steps=8,lora_name=jobs.FUSION8,
                     refs=dict(images=[self.img],videos=[],audios=[]))
        spec=jobs.resolve(body)
        self.assertEqual(spec["weights"]["adapter"],wb.CATALOG[jobs.FUSION8])
        self.assertEqual(spec["steps"],8)
        self.assertNotIn("pika",spec)
        self.assertAlmostEqual(cuda_workbench.schedule(spec)[-2],12/19)
        for bad in (dict(steps=4),dict(sampler_name="heun"),dict(tela_curve="turbo8")):
            with self.assertRaises(ValueError):
                jobs.resolve(dict(body,params=dict(body["params"],**bad)))
        with self.assertRaises(ValueError):
            jobs.resolve(dict(body,model=jobs.REMIX_REF))

    def test_custom_schedule_no_override(self):
        raw=request(steps=3,sigmas=[1,.72,.12,0],audio_shift=7)
        spec=jobs.resolve(raw)
        self.assertEqual(spec["steps"],3)
        self.assertEqual(cuda_workbench.schedule(spec),[1,.72,.12,0])
        self.assertEqual(spec["audio_shift"],7)
        self.assertEqual(spec["weights"]["base"]["repo"],"unsloth/MiniMax-H3-GGUF")
        self.assertNotIn("adapter",spec["weights"])
        body=request(steps=4,lora_name=jobs.PI4)
        s=jobs.resolve(body)
        self.assertEqual(s["pi"],4)
        self.assertIn("pi_h3_1_5_4step",s["weights"]["adapter"]["file"])
        self.assertEqual(jobs.resolve(request(sampler_name="heun"))["sampler"],"heun")

    def test_ref_and_swap_windows(self):
        self.samples()
        name="minimax_h3_character_swap_v1.1_ref2va_fro.safetensors"
        body=request("viggle",swap_engine="metal",source_video=self.movie,ref_images=[self.img],
             short_edge=480,swap_start=.25,swap_end=4.25,swap_audio="source",swap_window=90,swap_goal="face",
             steps=6,swap_preset="lcm",lora_name=mp.PIKA,sampler_name="lcm",extra_loras=[dict(name=name,strength=.65)],
             prompt="One || Two",swap_mask="ellipse",mask_ellipse=[50,50,65,60],face_crop=True,crop_size=384)
        body["model"]=jobs.REMIX_REF
        out=self.render(body)
        self.assertEqual(len(self.received),1)
        job=self.received[0]
        self.assertEqual(job["weights"]["base"]["sha256"],wb.CATALOG[jobs.REMIX_REF]["sha256"])
        a,b=job["parts"]
        self.assertEqual((a["width"],b["overlap"],b["prompt"],b["steps"],a["pika"]),(384,5,"Two",6,"lcm"))
        self.assertEqual(a["extras"],[.65])
        self.assertTrue(a["cuda"]["retain"])
        self.assertTrue(a["cuda"]["int8_weights"])
        self.assertEqual(a["cuda"],b["cuda"])
        self.assertFalse(a["cuda"]["reuse"])
        self.assertEqual(cuda_workbench.schedule(a)[1],.972973)
        self.assertIn("forced",a)
        self.assertIsNone(a["videos"][0][1])
        stream,length,track=g.probe(out/"video.mp4")
        self.assertEqual((int(stream["nb_frames"]),length,track),(96,4.,True))
        self.assertEqual(json.loads((out/"job.json").read_text())["cloud_render"]["steps"],6)

    def test_ssh_remix_workflow(self):
        import ssh_node
        from test_deepinfra_ssh import config,node
        self.samples()
        params=request("viggle",swap_engine="metal",source_video=self.movie,ref_images=[self.img],
             short_edge=480,swap_start=.25,swap_end=4.25,swap_audio="source",swap_window=90,swap_goal="face",
             steps=6,swap_preset="pika",lora_name=mp.PIKA,sampler_name="euler",metal_mode="int8",
             prompt="One || Two",swap_mask="ellipse",mask_ellipse=[50,50,65,60],face_crop=True,crop_size=384)
        params.update(model=jobs.REMIX_REF,cloud=config())
        with patch.object(ssh_node,"saved",return_value=node()),patch.object(ssh_node,"key_ready",return_value=True), \
             patch.object(cloud,"status",return_value={"installed":{"deepinfra_ssh":True}}):
            out=self.render(params)
        job=self.received[0]
        self.assertEqual(job["gpu"],"H200")
        self.assertNotIn("render.example",json.dumps(job))
        self.assertEqual(job["weights"]["base"]["sha256"],wb.CATALOG[jobs.REMIX_REF]["sha256"])
        a,b=job["parts"]
        self.assertEqual((a["width"],b["overlap"],b["prompt"],b["steps"],a["pika"]),(384,5,"Two",6,"euler"))
        self.assertEqual(a["cuda"]["mode"],"int8")
        self.assertEqual(a["cuda"],b["cuda"])
        video,duration,sound=g.probe(out/"video.mp4")
        self.assertEqual((int(video["nb_frames"]),duration,sound),(96,4.,True))
        data=json.loads((out/"job.json").read_text())["cloud_render"]
        self.assertEqual((data["provider"],data["rate"],data["index"]),("deepinfra_ssh",27.92,1))

    def test_legacy_swap(self):
        self.samples()
        out=self.render(request("viggle",swap_engine="viggle",source_video=self.movie,
            ref_images=[self.img],swap_pins=[9],swap_audio="mute",short_edge=480,swap_start=0,swap_end=4))
        part=self.received[0]["parts"][0]
        self.assertEqual((part["pins"],part["steps"]),("9",6))
        self.assertNotIn("forced",part)
        self.assertFalse(g.probe(out/"video.mp4")[2])

    def test_audio_video_references(self):
        self.samples()
        body=request("ref2v",refs=dict(images=[self.img],videos=[dict(video=self.movie,audio=self.track,max_pixels=250000)],audios=[self.track]),
                     steps=4,lora_name=jobs.REF_TURBO,ref_size="max",prompt_only_images=[1])
        out=self.render(body)
        part=self.received[0]["parts"][0]
        self.assertTrue(part["full_ref"])
        self.assertEqual(part["prompt_only_images"],[1])
        self.assertTrue(part["videos"][0][1].endswith(".wav"))
        self.assertTrue(part["sounds"][0].endswith(".wav"))
        self.assertEqual(g.probe(out/"video.mp4")[1],3.)

    def test_longform_and_extension(self):
        self.samples()
        out=self.render(request(seconds=17,longform=dict(window=243,overlap=39),prompt="A || B"))
        a,b=self.received[0]["parts"]
        self.assertEqual((a["seed"],b["seed"],b["prompt"],b["overlap"]),(7,8,"B",39))
        self.assertEqual(round(g.probe(out/"video.mp4")[1]*24),408)
        out=self.render(request(finish_op="extend",finish_source=self.name,overlap=22,seconds=1))
        self.assertTrue(self.received[1]["parts"][0]["tail"].endswith(".mp4"))
        self.assertAlmostEqual(g.probe(out/"video.mp4")[1],5.5,places=2)

    def test_hd_extension_preserves_source_dimensions(self):
        self.samples()
        src=self.root/self.name[:-4]/"video.mp4"
        for width,height,w,h in [(2560,1440,1920,1088),(1080,1920,1088,1920)]:
            with self.subTest(source=(width,height)):
                clip=self.root/"fixture.mp4"
                g.ff("-f","lavfi","-i",f"color=c=red:s={width}x{height}:r=24",
                     "-t","1.25","-c:v","libx264","-preset","ultrafast",clip)
                clip.replace(src)
                data=request(finish_op="extend",finish_source=self.name,overlap=22,seconds=.5,
                             width=w,height=h,extend_source_size=True)
                spec=jobs.resolve(data)
                self.assertEqual(spec["join_size"],(width,height))
                self.assertIn(f"{width} × {height}",str(wb.review(spec)["notes"]))
                out=self.render(data)
                part=self.received[-1]["parts"][0]
                self.assertEqual((part["width"],part["height"]),(w,h))
                v,secs,a=g.probe(out/"video.mp4")
                self.assertEqual((v["width"],v["height"],int(v["nb_frames"]),a),(width,height,42,True))
                self.assertAlmostEqual(secs,1.75,places=2)
        ref=request("ref2v",finish_op="extend",finish_source=self.name,overlap=22,
                    width=1088,height=1920,refs=dict(images=[self.img],videos=[],audios=[]))
        self.assertEqual(jobs.resolve(ref)["backend"],"cloud")
        with self.assertRaises(ValueError):
            jobs.resolve(request(width=2048,height=1088,finish_op="extend",finish_source=self.name))

    def test_image_and_mask(self):
        self.samples()
        for engine in ("edit","h3"):
            obj=request("image",image_engine=engine,width=512,height=512,steps=6 if engine=="h3" else 24,
                        sources=[self.img],manual_mask=self.img)
            out=self.render(obj)
            self.assertTrue((out/"image.png").is_file())
            self.assertEqual(self.received[-1]["parts"][0]["image_engine"],engine)

    def test_relay_output_review_and_import(self):
        self.samples()
        body=request("viggle_2x",source_video=self.movie,relay_output="1080p")
        review=cloud.prepare(body,jobs.media)
        self.assertIn("1620 × 1080"," ".join(review["notes"]))
        cloud.consume(review["ticket"])
        out=self.render(body)
        self.assertEqual(self.received[-1]["parts"][0]["width"],384)
        v,d,a=g.probe(out/"video.mp4")
        self.assertEqual((v["width"],v["height"],d,a),(1620,1080,4.5,True))

    def test_external_relay_import(self):
        self.samples()
        original=(self.root/self.movie).read_bytes()
        out=self.render(request("viggle_2x",source_video=self.movie))
        v,d,a=g.probe(out/"video.mp4")
        self.assertEqual((v["width"],v["height"],d,a),(384,256,4.5,True))
        self.assertEqual(self.received[-1]["parts"][0]["slot"],"relay")
        self.assertEqual((self.root/self.movie).read_bytes(),original)

    def test_scaling_and_refinement(self):
        self.samples()
        for mode,slot in [("metal_scale","swiftvr"),("metal_scale","seedvr2"),("viggle_2x","relay")]:
            out=self.render(request(mode,source_video=self.name,scale_model=slot,factor=2))
            v,d,a=g.probe(out/"video.mp4")
            self.assertEqual((v["width"],d,a),(384,4.5,True))
            self.assertEqual(self.received[-1]["parts"][0]["slot"],slot)
        body=request(refine=dict(ratio=2,strength=.4))
        body["auto_relay"]=True
        out=self.render(body)
        self.assertEqual(g.probe(out/"video.mp4")[0]["width"],384)
        server.queue_relay(out.name)
        _,child=server.waiting.get_nowait()
        self.assertEqual(child["cloud"]["provider"],"colab")

    def test_api_choices(self):
        for mode,model in (("t2v","Wan-AI/Wan3.0-Video"),("image","Qwen/Qwen-Image-3.0-Pro")):
            plan=cloud.prepare(request(mode,"deepinfra",width=960,height=544),jobs.media)
            self.assertEqual(plan["model"],model)
            self.assertTrue(plan["deepinfra"])
        with self.assertRaises(ValueError):jobs.resolve(request("t2v","deepinfra",width=960,height=544,control=dict(mode="hint",hint="../bad",strength=.8,start=0,end=1)))
        with self.assertRaises(ValueError):jobs.resolve(request("t2v","deepinfra",width=960,height=544,
                                                             longform=dict(window=243,overlap=39),seconds=17))
        with self.assertRaises(ValueError):jobs.resolve(request("t2v","deepinfra",width=960,height=544)|
                                                             {"cloud":{"provider":"deepinfra","minutes":45,"key":"xxx"}})

    def test_api_auth_and_no_redirects(self):
        with patch.object(di.http.client,"HTTPSConnection") as factory:
            c=factory.return_value
            c.getresponse.return_value.status=401
            with self.assertRaises(di.APIError) as error:di.request("private-test-value")
            self.assertNotIn("private-test-value",str(error.exception))
            self.assertEqual(c.request.call_args.args[:2],("GET","/v1/me"))
            with self.assertRaises(di.APIError):di.write_output("http://localhost/secret",self.root/"bad")
            with self.assertRaises(di.APIError):di.write_output("https://example.org/result",self.root/"bad")
            self.assertEqual(factory.call_count,1)

    def test_fallback_uses_ordered_eligible_gpus_above_floor(self):
        cloud.balance.return_value=dict(connected=True,eligible=["T4","L4","A100","G4"],denied=["H100"])
        body=request()
        body["cloud"].update(gpu="A100",fallback=True)
        plan=cloud.prepare(body,jobs.media)
        self.assertEqual(plan["cloud"]["backups"],["G4","L4"])
        server.submit(None,ticket=plan["ticket"])
        _,queued=server.waiting.get_nowait()
        self.assertEqual(queued["cloud"]["backups"],["G4","L4"])
        for cfg in [dict(gpu="T4"),dict(gpu="L4",fallback=True,backups=["T4"]),
                    dict(gpu="L4",fallback=True,web="a"*64,keep=True)]:
            with self.assertRaises(ValueError):
                cloud.options(dict(provider="colab",**cfg),"t2v")

    def test_card_specific_review_matches_queue(self):
        for gpu in ("G4","L4"):
            with self.subTest(gpu=gpu):
                cloud.balance.return_value=dict(connected=True,eligible=[gpu])
                body=request()
                body["cloud"].update(gpu="auto")
                review=cloud.prepare(body,jobs.media)
                self.assertEqual(review["cloud"]["gpu"],gpu)
                self.assertFalse(review["cloud"]["high_ram"])
                self.assertIn("BF16",review["acceleration"]["en"])
                server.submit(None,ticket=review["ticket"])
                _,queued=server.waiting.get_nowait()
                self.assertEqual(queued["cloud"],review["cloud"])

    def test_public_review_is_single_card_and_independent_of_tunnel(self):
        info=dict(connected=True,eligible=["A100","T4"],assignments=0,active=[])
        body=request()
        body["cloud"].update(gpu="A100",public_project="test-project")
        with patch.object(cloud,"public_query",return_value=info) as check:
            for changes in (dict(gpu="auto"),dict(gpu="T4"),dict(cache=True),dict(keep=True),
                            dict(fallback=True),dict(web="a"*64),dict(public_project="malformed ID")):
                with self.assertRaises(ValueError):cloud.options(dict(body["cloud"],**changes),"t2v")
            with self.assertRaises(ValueError):cloud.prepare(dict(body,auto_relay=True),jobs.media)
            check.assert_not_called()
            info["assignments"]=1
            with self.assertRaisesRegex(ValueError,"已有活动会话"):cloud.prepare(body,jobs.media)
            info["assignments"]=0
            plan=cloud.prepare(body,jobs.media)
            check.assert_called_with("check","test-project")
            cloud.balance.assert_not_called()
            self.assertIsNone(plan["account"])
            self.assertTrue(plan["cloud"]["high_ram"])
            self.assertNotIn("backups",plan["cloud"])
            job=server.submit(None,ticket=plan["ticket"])["job_id"]
            self.assertNotIn("test-project",(self.root/job/"job.json").read_text())
            _,queued=server.waiting.get_nowait()
            self.assertEqual(queued["cloud"]["public_project"],"test-project")

    def test_web_review_pins_actual_gpu_without_new_allocation(self):
        cloud.balance.return_value=dict(connected=True,eligible=[],assignments=1)
        ref="a"*64
        body=request()
        body["cloud"].update(gpu="L4",web=ref,keep=True)
        target=dict(ref=ref,gpu="L4",shape="STANDARD")
        with patch.object(cloud,"web_query",return_value=dict(runtime=target)) as probe:
            review=cloud.prepare(body,jobs.media)
            probe.assert_called_once_with("probe",ref,"L4")
            self.assertEqual(review["cloud"]["web"],ref)
            self.assertNotIn("reuse",review["cloud"])
            server.submit(None,ticket=review["ticket"])
            _,queued=server.waiting.get_nowait()
            self.assertEqual(queued["cloud"]["web"],ref)
            target["gpu"]="G4"
            with self.assertRaisesRegex(ValueError,"网页环境或内存规格已变化"):
                cloud.prepare(body,jobs.media)

    def test_browser_a100_standard_needs_manual_high_ram_confirmation(self):
        ref="b"*64
        target=dict(ref=ref,gpu="A100",shape="STANDARD")
        body=request()
        body["cloud"].update(gpu="A100",web=ref,keep=True)
        with patch.object(cloud,"web_query",return_value=dict(runtime=target)):
            with self.assertRaisesRegex(ValueError,"重新确认"):cloud.prepare(body,jobs.media)
            self.assertFalse(cloud.PENDING)
            body["cloud"]["web_ram_confirmed"]=True
            plan=cloud.prepare(body,jobs.media)
            server.submit(None,ticket=plan["ticket"])
            _,queued=server.waiting.get_nowait()
            self.assertTrue(queued["cloud"]["web_ram_confirmed"])
            self.assertEqual(queued["cloud"]["web"],ref)
            target["shape"]="UNKNOWN"
            with self.assertRaises(ValueError):cloud.prepare(body,jobs.media)

    def test_retained_review_pins_session_despite_full_account(self):
        import colab_lease
        item=dict(name="sg"+"4"*12,identity="a"*64,gpu="A100",cache=False)
        colab_lease.save(item,"ready")
        cloud.balance.return_value={"connected":True,"eligible":[]}
        saved=dict(connected=True,identity=item["identity"],gpu="A100",shape="HIGH_RAM")
        def plan(**kwargs):
            body=request()
            body["cloud"].update(kwargs)
            return cloud.prepare(body,jobs.media)
        with patch.object(cloud,"colab_query",return_value=saved) as probe:
            for bad in [{},{"keep":True,"cache":True},{"keep":True,"gpu":"H100"}]:
                with self.assertRaisesRegex(ValueError,"手动释放"):plan(**bad)
            probe.assert_not_called()
            self.assertEqual(cloud.check_colab()["retained"],dict(name=item["name"],verified=True))
            ok=plan(keep=True,gpu="auto")
            self.assertEqual(ok["cloud"]["reuse"],item["name"])
            self.assertEqual(ok["cloud"]["gpu"],"A100")
            probe.return_value=dict(saved,identity=None)
            self.assertFalse(cloud.check_colab()["retained"]["verified"])
            with self.assertRaisesRegex(ValueError,"无法核实"):plan(keep=True)
            colab_lease.clear(item)
            with self.assertRaisesRegex(ValueError,"重新提交"):server.submit(None,ticket=ok["ticket"])
            self.assertTrue(server.waiting.empty())

    def test_retained_transfer_reuses_weights_without_leaving_media(self):
        import contextlib,io
        remote=self.root/"remote"
        remote.mkdir()
        cache=remote/"models"
        names=[]
        async def mock(action,*args,**kwargs):
            if action=="upload":
                names.append(args[1])
                shutil.copyfile(args[0],remote/args[1])
            elif action=="download":shutil.copyfile(remote/args[0],args[1])
            else:
                old=Path.cwd()
                try:
                    os.chdir(remote)
                    out=io.StringIO()
                    code=kwargs["code"].replace("/content/sg-models",str(cache))
                    with contextlib.redirect_stdout(out):exec(code,{})
                    if kwargs.get("stream"):
                        self.assertIn("SG_STAGE download base",out.getvalue())
                        self.assertNotIn("not-a-stage",out.getvalue())
                    return out.getvalue()
                finally:os.chdir(old)
        worker="""import os,pathlib
print("not-a-stage")
print("SG_STAGE download base")
cache=pathlib.Path(os.environ["SG_MODEL_DIR"])
cache.mkdir(exist_ok=True)
p=cache/'weights'
pathlib.Path('result.zip').write_bytes(pathlib.Path('source').read_bytes()+(b'warm' if p.exists() else b'cold'))
p.write_bytes(b'weights')
"""
        before=Path.cwd()
        try:
            os.chdir(self.root)
            for i in range(2):
                with zipfile.ZipFile("input.zip","w") as z:
                    z.writestr("worker.py",worker)
                    z.writestr("source",str(i))
                asyncio.run(colab_transfer.transfer(mock,{"cache":False,"keep":True},lambda x:None,cloud_bridge.Failure))
                self.assertEqual(Path("result.zip").read_bytes(),[b"0cold",b"1warm"][i])
                Path("result.zip").unlink()
                self.assertEqual(list(remote.iterdir()),[cache])
            self.assertNotEqual(names[0],names[1])
        finally:os.chdir(before)

    def test_multipart(self):
        tmp=self.root
        def make_reply(data):
            return f"SG_RESULT_COUNT 1\nSG_DIGEST {hashlib.sha256(data).hexdigest()}\n"
        pieces=[]
        async def mock(action,*args,**kwargs):
            if action=="upload":pieces.append(Path(args[0]).read_bytes())
            if action=="exec":
                compile(kwargs["code"],"remote","exec")
                self.assertNotIn("private",kwargs["code"])
                return make_reply(b"done")
            if action=="download":Path(args[1]).write_bytes(b"done")
        before=os.getcwd()
        try:
            os.chdir(tmp)
            Path("input.zip").write_bytes(b"private payload")
            with patch.object(colab_transfer,"CHUNK",5):
                asyncio.run(colab_transfer.transfer(mock,{"cache":False},lambda x:None,cloud_bridge.Failure))
            self.assertEqual(len(pieces),3)
            self.assertEqual(Path("result.zip").read_bytes(),b"done")
        finally:os.chdir(before)


    def test_deepinfra_api_to_gallery(self):
        self.samples()
        original=g.run
        for mode in ("i2v","image"):
            args={"image_path":self.img} if mode=="i2v" else {"sources":[self.img]}
            raw=request(mode,"deepinfra",width=960,height=544,seconds=4.5,**args)
            plan=cloud.prepare(raw,jobs.media)
            key=server.submit(None,ticket=plan["ticket"])["job_id"]
            _,body=server.waiting.get_nowait()
            def mock(cmd,*a,**kw):
                if not any(str(x).endswith("deepinfra_client.py") for x in cmd):return original(cmd,*a,**kw)
                folder=Path(cmd[-1])
                data=json.loads((folder/"api.json").read_text())
                self.assertEqual(len(data["media"]),1)
                self.assertNotIn("key",data)
                self.assertNotIn("sampler",data["body"])
                if mode=="image":
                    shutil.copy(self.root/self.img,folder/"response.bin")
                else:
                    self.assertEqual(data["body"]["duration"],4)
                    self.assertEqual(data["media"][0][0],"first_frame")
                    g.ff("-i",self.root/self.movie,"-t","4","-c","copy","-f","mp4",folder/"response.bin")
            with patch.object(g,"run",side_effect=mock):
                jobs.work(body,self.root/key)
            output=self.root/key/("image.png" if mode=="image" else "video.mp4")
            self.assertTrue(output.exists())
            server.tasks[key].update(status="done")

    def test_unknown_and_drift_are_rejected(self):
        src=self.root/"unknown.safetensors"
        src.write_bytes(b"local only")
        with self.assertRaisesRegex(ValueError,"下载来源"):wb.source_for(src)
        self.samples()
        body=request("i2v",image_path=self.img)
        review=cloud.prepare(body,jobs.media)
        (self.root/self.img).write_bytes(b"different bytes")
        with self.assertRaisesRegex(ValueError,"发生变化"):server.submit(None,ticket=review["ticket"])
        self.assertTrue(server.waiting.empty())

    def test_login_probe_never_starts_a_session(self):
        from types import SimpleNamespace
        data=SimpleNamespace(returncode=0,stdout=json.dumps(dict(connected=True,balance=100,hourly=0)),stderr="")
        with patch("cloud.subprocess.run",return_value=data) as runner:
            self.assertEqual(cloud.balance(),dict(connected=True,balance=100,hourly=0))
            self.assertEqual(runner.call_args.args[0][-1],"usage")
            data.returncode=1
            data.stdout=json.dumps(dict(connected=False,login=True))
            self.assertEqual(cloud.balance(),dict(connected=False,login=True))

    def test_complete_snapshot_reuses_verified_shards(self):
        import types,cuda_weights
        from unittest.mock import Mock
        root=self.root/"cache"
        file=root/"revision/model.safetensors"
        file.parent.mkdir(parents=True)
        cfg=dict(qwen=dict(files={file.name:hashlib.sha256(b"abc").hexdigest()},repo="public/test",revision="revision"))
        download=Mock(side_effect=lambda **kwargs:file.write_bytes(b"abc"))
        with patch.dict(sys.modules,huggingface_hub=types.SimpleNamespace(hf_hub_download=Mock(),snapshot_download=download)):
            cuda_weights.fetch(cfg,root)
            cuda_weights.fetch(cfg,root)
            download.assert_called_once()
            file.write_bytes(b"bad")
            cuda_weights.fetch(cfg,root)
            self.assertEqual(download.call_count,2)

    def test_bf16_large_encoder_xet_and_verified_cache(self):
        import types,cuda_weights,ssh_runner
        from unittest.mock import Mock
        env=ssh_runner.bf16_environment(self.root/"models",self.root/"scratch")
        self.assertEqual(env["HF_HUB_DISABLE_XET"],"0")
        self.assertEqual(env["HF_XET_CACHE"],str(self.root/"scratch/xet"))
        self.assertEqual(env["HF_XET_CHUNK_CACHE_SIZE_BYTES"],"0")
        item=dict(wb.CATALOG[jobs.CLIP_BF16])
        self.assertGreater(item["size"],50_000_000_000)
        cache=Path(env["SG_MODEL_DIR"])
        file=cache/item["revision"]/item["file"]
        file.parent.mkdir(parents=True)
        item["sha256"]=hashlib.sha256(b"test clip").hexdigest()
        constants=types.SimpleNamespace(HF_HUB_DISABLE_XET=True)
        download=Mock(side_effect=lambda **kw:file.write_bytes(b"test clip"))
        hub=types.SimpleNamespace(hf_hub_download=download,snapshot_download=Mock(),constants=constants)
        with patch.dict(sys.modules,huggingface_hub=hub,hf_xet=types.SimpleNamespace()):
            with self.assertRaises(cuda_weights.XetRequired):
                cuda_weights.fetch(dict(clip=item),cache)
            download.assert_not_called()
            constants.HF_HUB_DISABLE_XET=False
            for _ in range(2):
                self.assertEqual(cuda_weights.fetch(dict(clip=item),cache),dict(clip=str(file)))
            download.assert_called_once()
            self.assertFalse(download.call_args.kwargs["token"])
            file.unlink()
            download.side_effect=ValueError("too large to be downloaded using the regular download method")
            with self.assertRaises(cuda_weights.XetRequired):
                cuda_weights.fetch(dict(clip=item),cache)
            download.side_effect=OSError("private diagnostic")
            with self.assertRaisesRegex(cuda_weights.WeightDownloadError,"^model download failed$"):
                cuda_weights.fetch(dict(clip=item),cache)

    def test_verified_cache_and_bad_sha(self):
        import types,cuda_weights
        from unittest.mock import Mock
        root=self.root/"cache"
        file=root/"revision/model.gguf"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"abc")
        cfg=dict(base=dict(file=file.name,repo="public/test",revision="revision",sha256=hashlib.sha256(b"abc").hexdigest()))
        download=Mock()
        with patch.dict(sys.modules,huggingface_hub=types.SimpleNamespace(hf_hub_download=download,snapshot_download=Mock())):
            self.assertEqual(cuda_weights.fetch(cfg,root)["base"],str(file))
            download.assert_not_called()
            file.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"verification failed"):cuda_weights.fetch(cfg,root)
            download.assert_called_once()
            self.assertTrue(download.call_args.kwargs["force_download"])
