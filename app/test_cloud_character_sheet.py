"""Offline cloud sheet data contract, using actual packets, not a real GPU."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import character_sheet as sheet
import cloud
import colab_workbench as wb
import image_models as im
import jobs
import pipeline as g
import ssh_node
import test_character_sheet


class CloudSheet(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.upload=self.root/("a"*32+".png")
        g.ff("-f","lavfi","-i","color=gray:s=512x864","-frames:v","1",self.upload)
        self.cfg=dict(provider="hyperstack",profile="workbench",gpu="A100",minutes=90,rate=1.5,
                      node_id="fixture",index=0,cache=True)
        self.params=dict(mode="image",character_sheet=True,image_engine="auto",width=1152,height=864,
                         seed=42,steps=20,quantize=4,prompt="Fictional character",sources=[self.upload.name])
        self.body=dict(params=self.params,cloud=self.cfg)
        checker=self.root/"StargateSheetCheck"
        checker.touch()
        for p in (
            patch.object(jobs.mp,"read",return_value={}),
            patch.object(jobs.mp,"path",side_effect=lambda cfg,slot: im.STOCK if slot=="image" else self.root/("missing-"+slot)),
            patch.object(jobs,"UPLOADS",self.root),
            patch.object(g,"BIN",self.root/"StargateRender"),
            patch.object(g,"RUNTIME",self.root),
            patch.object(ssh_node,"lookup",return_value=dict(target=dict(address="fixture.invalid",port=22),uuid="fixture")),
            patch.object(ssh_node,"options",return_value=self.cfg),
            patch.object(cloud,"status",return_value={"installed":{"hyperstack":True}}),
        ):
            p.start();self.addCleanup(p.stop)

    def test_admission_and_review(self):
        spec=jobs.resolve(self.body)
        self.assertEqual(spec["backend"],"cloud")
        self.assertEqual(spec["local_backend"],"mlx")
        self.assertEqual(spec["image_engine"],"edit")
        self.assertEqual(set(spec["weights"]),{"qwen"})
        self.assertEqual(spec["windows"],1)
        review=wb.review(spec)
        self.assertEqual(review["sheet_views"],4)
        self.assertIn("12",str(review["notes"]))
        self.assertIn("90",str(review["notes"]))
        self.assertEqual(im.picture_settings(dict(self.params,backend="cloud",cloud_render=self.cfg))["compute_provider"],"hyperstack")
        self.assertEqual(im.picture_settings(dict(self.params,backend="mlx"))["compute_provider"],"local")
        deep=wb.resolve(self.body,dict(self.cfg,provider="deepinfra_ssh"))
        self.assertEqual(deep["cloud"]["provider"],"deepinfra_ssh")
        for provider in ("colab","deepinfra","local"):
            with self.assertRaises(ValueError):wb.resolve(self.body,dict(self.cfg,provider=provider))
        for cfg in (dict(self.cfg,cache=False),dict(self.cfg,minutes=5),dict(self.cfg,tela=True)):
            with self.assertRaises(ValueError):wb.resolve(self.body,cfg)
        for engine in ("h3","ideogram"):
            with self.assertRaises(ValueError):wb.resolve(dict(self.body,params=dict(self.params,image_engine=engine)),self.cfg)
        with self.assertRaises(ValueError):jobs.resolve(dict(params=self.params),remote=True)
        with self.assertRaises(ValueError):
            wb.resolve(dict(self.body,params=dict(self.params,sources=[self.upload.name]*9)),self.cfg)

    def use_h3(self,**changes):
        self.params.update(image_engine="h3",steps=6,license_use_confirmed=True,license_region_confirmed=True,
                           license_use="license_permitted",license_user_region="CA",license_node_region="CA",**changes)

    def test_h3_admission_review_and_region_fail_closed(self):
        self.use_h3()
        spec=jobs.resolve(self.body)
        self.assertEqual(spec["local_backend"],"h3_image")
        self.assertEqual(spec["image_engine"],"h3")
        self.assertEqual(spec["steps"],6)
        self.assertEqual(spec["weights"],{field:wb.CATALOG[name] for field,name in
                                        (("base","h3_still"),("video","h3_still_vae"),("clip","default_clip"))})
        self.assertEqual(spec["cuda"]["kind"],"h3")
        review=wb.review(spec)
        self.assertEqual(review["sheet_views"],4)
        self.assertEqual(review["steps"],6)
        self.assertGreater(review["download"],40)
        self.assertIn("Six-step H3 Image",str(review["notes"]))
        self.assertEqual(im.picture_settings(dict(self.params,backend="cloud",cloud_render=self.cfg))["compute_provider"],"hyperstack")
        self.assertNotIn("license_user_region",im.picture_settings(self.params))
        for changes in (dict(license_use_confirmed=False),dict(license_user_region="US"),
                        dict(license_node_region="GB"),dict(license_node_region=""),
                        dict(license_node_region="KR"),dict(license_user_region="DE"),
                        dict(image_strength=.5),dict(steps=40)):
            with self.assertRaises(ValueError):wb.resolve(dict(self.body,params=dict(self.params,**changes)),self.cfg)
        deep=wb.resolve(self.body,dict(self.cfg,provider="deepinfra_ssh"))
        self.assertEqual(deep["cloud"]["provider"],"deepinfra_ssh")
        for provider in ("colab","deepinfra","local"):
            with self.assertRaises(ValueError):wb.resolve(self.body,dict(self.cfg,provider=provider))
        # Licenses are validated before even read-only node storage checks.
        with patch.object(ssh_node,"storage_preflight") as storage,patch.object(cloud,"PENDING",{}):
            self.params["license_node_region"]="US"
            with self.assertRaises(ValueError):cloud.prepare(self.body,jobs.media)
            storage.assert_not_called()
            self.assertEqual(cloud.PENDING,{})

    def test_h3_four_real_packets_with_retry(self):
        self.use_h3()
        calls=self.render_fixture(reject_at=2)
        self.assertEqual([c[:2] for c in calls],[("0-0",42),("1-0",43),("2-0",44),("2-1",48),("3-0",45)])
        self.assertEqual([c[2] for c in calls],[1,1,1,1,1])
        self.assertEqual({c[3] for c in calls},{"h3"})

    def test_h3_text_first_and_auto_fit_real_packets(self):
        self.use_h3(sources=[],width=1440,height=1088,prompt="Fictional adult with broad wings",sheet_auto_fit=True)
        calls=self.render_fixture(adaptive=True)
        self.assertEqual(len(calls),4)
        self.assertEqual([c[2] for c in calls],[0,1,1,1])

    def test_h3_transport_failure_never_resubmits(self):
        self.use_h3()
        self.assertEqual(len(self.render_fixture(network_fail_at=2)),2)

    def test_composite_preflight_stops_before_node_access_or_ticket(self):
        with patch.object(sheet,"inspect",return_value={"faces":[{},{}],"poses":[{},{},{}]}), \
             patch.object(ssh_node,"storage_preflight") as storage,patch.object(cloud,"PENDING",{}):
            with self.assertRaisesRegex(ValueError,"参考图 1.*选择单个视角"):
                cloud.prepare(self.body,jobs.media)
            storage.assert_not_called()
            self.assertEqual(cloud.PENDING,{})

    def render_fixture(self, *, reject_at=None,reject_always=False,network_fail_at=None,cancel_at=None,expire_after=None,adaptive=False,target=None,uncertain=False):
        dest=target or self.root/"out"
        dest.mkdir()
        spec=wb.resolve(self.body,self.cfg)
        real_run=g.run
        calls=[]
        def run(args,*a,**kw):
            if len(args)<4 or Path(args[2]).name!="cloud_bridge.py":
                return real_run(args,*a,**kw)
            tmp=Path(args[3])
            # This is the exact ZIP a normal SSH render would receive.
            with zipfile.ZipFile(tmp/"input.zip") as z:
                job=json.loads(z.read("job.json"))
                h3=self.params["image_engine"]=="h3"
                expected={"base","video","clip"} if h3 else {"qwen"}
                self.assertEqual(set(job["weights"]),expected)
                self.assertEqual(len(job["parts"]),1)
                part=job["parts"][0]
                if h3:
                    self.assertEqual(job["model_license"],spec["model_license"])
                    self.assertEqual(part["cuda"]["kind"],"h3")
                    self.assertEqual(part["steps"],6)
                    self.assertIsNone(part.get("image_strength"))
                    self.assertTrue(all(f"<Picture {i+1}>" in part["prompt"] for i in range(len(part["images"]))))
                    self.assertNotIn("license_node_region",str(job))
                    self.assertNotIn("license_user_region",str(job))
                self.assertNotIn("character_sheet",part)
                self.assertNotIn(str(self.root),str(job))
                self.assertTrue(all(name in z.namelist() for name in part["images"]))
                self.assertTrue(all(name.startswith("input") for name in part["images"]))
                view=int(tmp.parent.name.split("-")[0])
                size=self.params["width"],self.params["height"]
                self.assertEqual((part["width"],part["height"]),(sheet.working_width(*size,view),size[1]))
                # The next rotation receives the accepted wider working
                # portrait, not the narrow assembled sheet column.
                if tmp.parent.name.startswith(("2-","3-")):
                    import struct
                    self.assertEqual(struct.unpack(">II",z.read(part["images"][0])[16:24]),(sheet.working_width(*size,1),size[1]))
            opts=json.loads((tmp/"options.json").read_text())
            self.assertEqual(opts["provider"],"hyperstack")
            self.assertEqual(opts["node_id"],"fixture")
            self.assertEqual(opts["storage"],"workspace")
            self.assertTrue(opts["cache"])
            self.assertLessEqual(opts["minutes"],90)
            calls.append((tmp.parent.name,part["seed"],len(part["images"]),part["image_engine"],opts["minutes"]))
            if network_fail_at==len(calls):raise ValueError("synthetic network failure")
            if cancel_at==len(calls):raise InterruptedError("stop")
            img=tmp/"output.png"
            g.ff("-f","lavfi","-i",f"color=gray:s={part['width']}x{part['height']}","-frames:v","1",img)
            with zipfile.ZipFile(tmp/"result.zip","x") as z:z.write(img,"result0.png")
            (tmp.parent/"cloud-usage.json").write_text('{"remote_cleanup":"confirmed"}')
            if expire_after==len(calls):clock[0]=999999999
        def inspect(path):
            name=path.parent.name
            view,attempt=(int(name.split("-")[1]),-1) if name.startswith("restored-") else map(int,name.split("-"))
            fixture=test_character_sheet.Sheets()
            raw=path.name=="image.png" and view
            if adaptive and view:
                body=fixture.broad_geometry(view)
                if raw:result=body
                else:
                    reason,rect=sheet.fit_plan(body,view,(640,1088),(512,864))
                    self.assertEqual(reason,"")
                    result=fixture.fit_geometry(body,rect,(512,864))
            else:result=fixture.raw_metrics(view) if raw or view and self.params["width"]==2048 else fixture.metrics(view)
            if view==reject_at and (attempt==0 or reject_always):
                if uncertain:result.update(faces=[],poses=[],instances=1,poseAlternates=[[],[]])
                else:result["faces"]=[{},{}]
            return result
        clock=[10000000]
        with patch.object(g,"run",side_effect=run),patch.object(sheet,"inspect",side_effect=inspect),patch.object(wb.time,"monotonic",side_effect=lambda:clock[0]):
            if reject_always or network_fail_at or cancel_at or expire_after:
                with self.assertRaises((ValueError,InterruptedError)):
                    wb.render(spec,wb.stamp(spec),dest)
                self.assertFalse((dest/"image.png").exists())
            else:
                wb.render(spec,wb.stamp(spec),dest)
                self.assertEqual((g.probe(dest/"image.png")[0]["width"],g.probe(dest/"image.png")[0]["height"]),(2048,864) if adaptive else (self.params["width"],self.params["height"]))
                if adaptive:
                    receipt=json.loads((dest/"sheet-layout.json").read_text())
                    self.assertEqual(receipt["requested"],[1440,1088])
                    self.assertEqual(receipt["actual"],[2048,864])
        report=json.loads((dest/"cloud-usage.json").read_text())
        self.assertEqual(report["sheet_attempts"],len(calls))
        self.assertEqual(report["remote_cleanup"],"unknown" if network_fail_at or cancel_at else "confirmed")
        self.assertFalse(any(p.name.startswith(".sheet-") for p in dest.iterdir()))
        return calls

    def test_four_real_packets_with_quality_retry(self):
        calls=self.render_fixture(reject_at=2)
        self.assertEqual([c[:2] for c in calls],[("0-0",42),("1-0",43),("2-0",44),("2-1",48),("3-0",45)])
        self.assertEqual([c[2] for c in calls],[1,1,1,1,1])
        self.assertEqual({c[3] for c in calls},{"edit"})

    def test_adaptive_wide_uses_original_reviewed_render_sizes_and_four_requests(self):
        self.params.update(width=1440,height=1088,prompt="Fictional adult with broad wings",sheet_auto_fit=True)
        spec=wb.resolve(self.body,self.cfg)
        self.assertTrue(spec["sheet_auto_fit"])
        self.assertIn("Auto-fit enabled",str(wb.review(spec)["notes"]))
        calls=self.render_fixture(adaptive=True)
        self.assertEqual(len(calls),4)
        self.assertEqual([c[0] for c in calls],["0-0","1-0","2-0","3-0"])

    def test_wide_sheet_uses_exact_packet_dimensions_and_one_scope(self):
        self.params.update(width=2048,height=864)
        calls=self.render_fixture()
        self.assertEqual(len(calls),4)
        self.assertEqual([c[2] for c in calls],[1,1,1,1])

    def test_three_quality_attempts_then_stop(self):
        self.assertEqual(len(self.render_fixture(reject_at=2,reject_always=True)),5)

    def test_transport_failure_no_retry(self):
        self.assertEqual(len(self.render_fixture(network_fail_at=2)),2)

    def test_cancel_no_retry(self):
        self.assertEqual(len(self.render_fixture(cancel_at=2)),2)

    def test_total_deadline_no_next_render(self):
        self.assertEqual(len(self.render_fixture(expire_after=1)),1)

    def test_recover_verified_prefix_only_new_back_packet(self):
        import sheet_recovery
        previous=self.root/"20261231-010000-00000001"
        resumed=self.root/"20261231-010100-00000002"
        with patch.object(g,"HISTORY",self.root):
            calls=self.render_fixture(reject_at=3,reject_always=True,uncertain=True,target=previous)
            self.assertEqual([c[0] for c in calls],["0-0","1-0","2-0","3-0","3-1","3-2"])
            self.assertEqual([c[1] for c in calls[-3:]],[45,49,53])
            check=sheet_recovery.public(previous.name)
            self.assertEqual(len(check["accepted"]),3)
            self.assertEqual(len(check["candidates"]),3)
            self.assertEqual(check["remaining"],1)
            self.assertFalse((previous/"image.png").exists())
            self.assertNotIn("prompt",str(check))
            self.params["sheet_resume"]=previous.name
            review=wb.review(wb.resolve(self.body,self.cfg))
            self.assertEqual(review["sheet_resume_count"],3)
            self.assertIn("up to 3 renders",str(review["notes"]))
            calls=self.render_fixture(target=resumed)
            self.assertEqual([c[:2] for c in calls],[("3-0",57)])
            self.assertTrue((resumed/"image.png").exists())
            self.assertFalse((resumed/"sheet-recovery").exists())
            self.assertTrue((previous/"sheet-recovery/checkpoint.json").is_file())
            # Changes after review must never silently start over.
            original=self.params["prompt"]
            self.params["prompt"]="Different subject"
            with self.assertRaisesRegex(ValueError,"原人物描述"):wb.resolve(self.body,self.cfg)
            self.params["prompt"]=original
            raw=sheet_recovery.image_path(previous.name,check["candidates"][0]["file"])
            raw.write_bytes(b"tampered file")
            with self.assertRaises(ValueError):wb.resolve(self.body,self.cfg)
