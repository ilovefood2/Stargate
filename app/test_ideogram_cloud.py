"""Real named-model SSH/CUDA packet and gated-cache contract. No network or GPU."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

import cloud
import colab_workbench as wb
import deepinfra
import image_models as im
import jobs
import pipeline as g
import ssh_node
import ssh_runner
import tela
import tela_worker

class IdeogramCloud(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.ref=self.root/("a"*32+".png")
        g.ff("-f","lavfi","-i","color=gray:s=512x512","-frames:v","1",self.ref)
        self.cfg=dict(provider="hyperstack",profile="workbench",gpu="A6000",minutes=45,rate=1.0,
                      node_id="fixture",index=0,cache=True,tela=dict(image="ideogram",licensed="yes"))
        self.params=dict(mode="image",image_engine="ideogram",width=512,height=512,seed=42,steps=16,
                         prompt="Fictional landscape",license_use_confirmed=True,license_use="ideogram_permitted")
        self.body=dict(params=self.params,cloud=self.cfg)
        for p in (
            patch.object(jobs,"UPLOADS",self.root),
            patch.object(g,"RUNTIME",self.root),
            patch.object(ssh_node,"lookup",return_value=dict(target=dict(address="fixture.invalid",port=22),uuid="fixture")),
            patch.object(ssh_node,"key_ready",return_value=True),
            patch.object(ssh_node,"saved",return_value={"id":"fixture","cards":[{"index":0,"driver":580}]}),
            patch.object(cloud,"status",return_value={"installed":{"hyperstack":True,"deepinfra_ssh":True}}),
            patch.object(cloud,"PENDING",{}),
        ):
            p.start();self.addCleanup(p.stop)

    def test_explicit_named_ideogram_prepare_and_packet(self):
        self.params.update(sources=[self.ref.name])
        with patch.object(ssh_node,"licensed_preflight",return_value={"ready":True,"free":99}) as check:
            review=cloud.prepare(self.body,jobs.media)
            check.assert_called_once()
            self.assertTrue(review["ticket"])
            self.assertIn("non-commercial",str(review["notes"]).lower())
        spec=jobs.resolve(self.body)
        self.assertEqual(spec["image_engine"],"ideogram")
        self.assertEqual(spec["local_backend"],"ideogram")
        self.assertEqual(spec["tela"]["image"],"ideogram")
        self.assertEqual(spec["weights"],{"base":tela.EXTRA["ideo"],"clip":tela.EXTRA["ideo_clip"],"video":tela.EXTRA["flux"]})
        self.assertTrue(all(row["gated"] for row in spec["weights"].values()))
        self.assertEqual(im.picture_settings(dict(self.params,backend="cloud",cloud_render=spec["cloud"]))["image_engine"],"ideogram")
        self.assertNotIn("license_use_confirmed",im.picture_settings(self.params))
        temp=self.root/"packet";temp.mkdir()
        packet=wb.Packet(spec,temp,wb.stamp(spec));packet(spec,temp,temp);packet.write()
        with zipfile.ZipFile(temp/"input.zip") as z:
            job=json.loads(z.read("job.json"))
            self.assertEqual(job["tela"]["image"],"ideogram")
            self.assertEqual(job["parts"][0]["image_engine"],"ideogram")
            self.assertEqual(len(job["parts"][0]["images"]),1)
            self.assertNotIn("license_use_confirmed",str(job))
            self.assertNotIn(str(self.root),str(job))
            part=job["parts"][0]
            args=tela_worker.command(part,job["tela"],{k:r["file"] for k,r in job["weights"].items()},0,"result0.png")
            self.assertIn("--ref",args);self.assertIn("--vae",args);self.assertNotIn("--image-vae",args)
            self.assertNotIn("--spark",args)
        opts=json.loads((temp/"options.json").read_text())
        self.assertEqual(opts["licensed"],ssh_runner.licensed_manifest(spec["weights"]))
        self.assertEqual(len(opts["licensed"]),3)
        self.assertTrue(all(row["path"].startswith("tela/") for row in opts["licensed"]))

    def test_unsupported_or_missing_license_never_prepares(self):
        for p,c in (
            (dict(self.params,license_use_confirmed=False),self.cfg),
            (dict(self.params,license_use="commercial_unverified"),self.cfg),
            (dict(self.params,character_sheet=True),self.cfg),
            (self.params,dict(self.cfg,tela={"image":"h3"})),
            (self.params,dict(self.cfg,tela={"image":"ideogram","licensed":"no"})),
            (self.params,dict(self.cfg,cache=False)),
            (self.params,dict(self.cfg,provider="colab")),
            (dict(self.params,image_engine="edit"),self.cfg),
            (dict(self.params,image_engine="h3"),self.cfg),
        ):
            with patch.object(ssh_node,"licensed_preflight") as check:
                with self.assertRaises(ValueError):cloud.prepare(dict(params=p,cloud=c),jobs.media)
                check.assert_not_called()
        self.assertEqual(cloud.PENDING,{})
        with patch.object(ssh_node,"licensed_preflight",side_effect=ValueError("Missing licensed cache")):
            with self.assertRaisesRegex(ValueError,"Missing licensed cache"):cloud.prepare(self.body,jobs.media)
        self.assertEqual(cloud.PENDING,{})

    def test_hosted_api_does_not_substitute_h3_or_ideogram(self):
        s=dict(mode="image",image_engine="h3",width=512,height=512,prompt="fictional",seed=42,images=[])
        for engine in ("h3","ideogram"):
            with self.assertRaisesRegex(ValueError,"托管 Qwen"):deepinfra.plan(dict(s,image_engine=engine),{})
        weights,_=deepinfra.plan(dict(s,image_engine="generate"),{})
        self.assertEqual(weights["base"]["repo"],"Qwen/Qwen-Image-3.0-Pro")

    def test_gated_cache_read_only_no_symlinks_wrong_size_or_wrong_scope(self):
        weights={k:dict(v,size=3) for k,v in {"base":tela.EXTRA["ideo"],"clip":tela.EXTRA["ideo_clip"],"video":tela.EXTRA["flux"]}.items()}
        rows=ssh_runner.licensed_manifest(weights)
        home=self.root/"home";home.mkdir(mode=0o700)
        cache=home/".cache/stargate-ssh-v1/models"
        with patch.object(Path,"home",return_value=home):
            with self.assertRaisesRegex(ssh_runner.Stop,"licensed_missing"):ssh_runner.licensed_status(rows)
            self.assertFalse(cache.exists())
            for row in rows:
                p=cache/row["path"];p.parent.mkdir(parents=True,mode=0o700,exist_ok=True);p.write_bytes(b"abc")
                p.chmod(0o600)
            cache.chmod(0o700)
            self.assertTrue(ssh_runner.licensed_status(rows)["ready"])
            target=cache/rows[0]["path"]
            target.write_bytes(b"bad size")
            with self.assertRaisesRegex(ssh_runner.Stop,"licensed_missing"):ssh_runner.licensed_status(rows)
            target.unlink();target.symlink_to(self.ref)
            with self.assertRaisesRegex(ssh_runner.Stop,"licensed_missing"):ssh_runner.licensed_status(rows)
            with self.assertRaisesRegex(ssh_runner.Stop,"packet"):ssh_runner.licensed_status([dict(rows[0],path="../escape"),*rows[1:]])
