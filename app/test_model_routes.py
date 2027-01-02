"""Standing model routing contract. Every test runs without credentials or real models."""
from pathlib import Path
import json
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud
import colab_workbench as wb
import jobs
import magi_fetch
import model_paths as mp
import moss_image
import ssh_node
import video_models as vm

NODES = ("hyperstack","deepinfra_ssh","colab","runpod","modal")
ROOT = Path(__file__).parent


class ModelRoutes(unittest.TestCase):
    def test_invalid_relay_decoder_is_not_advertised(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            defaults={k:root/k for k in mp.DEFAULTS}
            defaults["decoder"]=root/"decoder.safetensors"
            defaults["decoder"].write_bytes(b"not a valid decoder")
            with patch.dict(mp.DEFAULTS,defaults):
                self.assertEqual(mp.describe({})["decoder"]["bytes"],0)

    def test_relay_output_sizes(self):
        for key,size in (("1080p",[1920,1080]),("2K",[2560,1440]),("4K",[3840,2160]),("8K",[7680,4320])):
            self.assertEqual(jobs.g.relay_size(key,640,360),size)
            self.assertEqual(jobs.g.relay_size(key,360,640),size[::-1])
        self.assertEqual(jobs.g.relay_size("4K",640,480),[2880,2160])
        for key in ("10K",0,[]):
            with self.assertRaises(ValueError):jobs.g.relay_size(key,640,360)

    def test_external_relay_route(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(jobs,"UPLOADS",Path(tmp)), \
             patch.object(mp,"read",return_value={}),patch.dict(mp.DEFAULTS,{k:Path(tmp)/k for k in ("relay","decoder")}):
            clip=Path(tmp)/("c"*32+".mp4")
            clip.write_bytes(b"fixture")
            req=dict(params=dict(mode="viggle_2x",source_video=clip.name,seed=12),relay_ticket="LOCAL_ONLY_GRANT")
            cfg=dict(provider="hyperstack",gpu="H100",profile="workbench",cache=True)
            info=dict(width=1920,height=1080,side_data_list=[dict(rotation=90)])
            with patch.object(jobs.g,"probe",return_value=(info,5,True)):
                spec=wb.resolve(req,cfg)
                self.assertNotIn("LOCAL_ONLY_GRANT",str(spec))
                self.assertEqual((spec["slot"],spec["width"],spec["height"]),("relay",2160,3840))
                self.assertEqual(spec["weights"],dict(base=wb.CATALOG["relay"],video=wb.CATALOG["decoder"]))
                self.assertEqual(spec["source"],str(clip.resolve()))
                self.assertTrue(spec["cloud"]["cache"])
            for invalid in (str(clip),"../"+clip.name,"c"*32+".png"):
                with self.assertRaises(ValueError):jobs.relay_source(invalid)
            with patch.object(jobs.g,"probe",return_value=(info,121,True)):
                with self.assertRaisesRegex(ValueError,"120"):jobs.relay_source(clip.name)

    def test_every_workbench_family_has_a_cloud_route(self):
        # New picker entries need an explicit, tested node route here.
        image_js=(ROOT/"ui/image_studio.js").read_text()
        picker=image_js.split('<select id="imBackend"',1)[1].split('</select>',1)[0]
        self.assertEqual(set(re.findall('option value="([^"]+)"',picker)),
                         {"qwen","h3","ideogram","moss"})
        self.assertEqual(set(vm.MODELS),{"wan21","ltx","hunyuan","wan_vace_14b","wan22_ti2v_5b","ltx25_distilled_22b"})
        self.assertEqual(len(magi_fetch.VARIANTS),3)
        self.assertTrue(all(magi_fetch.manifest(k) for k in magi_fetch.VARIANTS))
        self.assertEqual(set(mp.OPTIONAL),{"wan21","wan_vace_14b","ltx","sulphur3","moss","ref4","ref8","pika","remix",
                                          "h3image","depth","control","seedvr2","swiftvr","latent2x"})
        for name,row in wb.CATALOG.items():
            with self.subTest(name=name):
                self.assertGreater(row["size"],0)
                if row.get("merge"):
                    self.assertTrue(set(row["merge"])<=wb.CATALOG.keys())
                    continue
                self.assertRegex(row["revision"],"^[a-f0-9]{40}$")
                for digest in (row["files"].values() if "files" in row else [row["sha256"]]):
                    self.assertRegex(digest,"^[a-f0-9]{64}$")
        with patch.object(mp,"read",return_value={}):
            catalog=jobs.catalog_ui(remote=True)
        for model in catalog["models"]:
            with self.subTest(model=model["name"]):
                if model["family"]=="video-diffusers":
                    self.assertIn(model["name"],vm.MODELS)
                else:
                    self.assertIn(model["name"],wb.CATALOG)

    def test_cloud_image_workers_without_valid_mac_runtime(self):
        # The caller selects a model, not a Mac path or a mandatory local install.
        with tempfile.TemporaryDirectory() as directory,patch.object(mp,"read",return_value={}):
            for mode,target in (("moss","moss"),("generate","qwen"),("h3","base")):
                for provider in NODES:
                    with self.subTest(model=mode,provider=provider):
                        params=dict(mode="image",image_engine=mode,width=512,height=512,steps=6 if mode=="h3" else 30,
                                    seed=123,prompt="synthetic",guidance=1 if mode=="generate" else 3)
                        cfg=dict(provider=provider,gpu="H100",profile="workbench",minutes=60,cache=True,rate=0)
                        with patch.object(moss_image,"PY",Path(directory)/"none"),patch.object(mp,"inspect",side_effect=AssertionError("Mac weights")):
                            spec=wb.resolve(dict(params=params),cfg)
                        self.assertEqual(spec["backend"],"cloud")
                        self.assertEqual(spec["cloud"]["provider"],provider)
                        self.assertIn(target,spec["weights"])
                        self.assertIn("download",wb.review(spec))

    def test_diffusers_node_packets_and_explicit_permissions(self):
        for key in vm.MODELS:
            for provider in NODES:
                with self.subTest(key=key,provider=provider),tempfile.TemporaryDirectory() as tmp:
                    raw=dict(provider=provider,gpu="H100",profile="workbench",cache=True,minutes=30,rate=0)
                    p=dict(mode="diffusers_video",width=320,height=192,steps=8,resolution="preview",seconds=1,
                           seed=42,prompt="test",license_region_confirmed=True,license_use_confirmed=True,
                           license_user_region="CA",license_node_region="CA",
                           license_use="academic_research" if key=="ltx" else "license_permitted")
                    card=dict(uuid="fixture",gpu="H100",total=81920,driver=570)
                    if key==vm.LTX25:p.update(steps=11,ltx25_mode="t2v",ltx25_offload="disk",ltx25_strength=.8)
                    with patch.object(ssh_node,"options",return_value=raw),patch.object(ssh_node,"saved",return_value=dict(cards=[card])), \
                         patch.object(ssh_node,"lookup",return_value=dict(uuid="fixture",target={})), \
                         patch.object(cloud,"status",return_value=dict(installed={provider:True})), \
                         patch.object(vm,"local_status",side_effect=AssertionError("local fallback")):
                        if key==vm.LTX25 and provider!="hyperstack":
                            with self.assertRaises(ValueError):jobs.resolve(dict(params=p,model=key,cloud=raw))
                            continue
                        s=jobs.resolve(dict(params=p,model=key,cloud=raw))
                        self.assertEqual(s["cloud"]["provider"],provider)
                        self.assertEqual(s["weights"]["video_diffusers"]["repo"],vm.MODELS[key]["repo"])
                        packet=wb.Packet(s,Path(tmp),wb.stamp(s))
                        packet.parts=[vm.part(s,packet)]
                        packet.write()
                        with zipfile.ZipFile(Path(tmp)/"input.zip") as z:
                            self.assertIn("video_worker.py",z.namelist())
                            self.assertEqual(json.loads(z.read("job.json"))["parts"][0]["family"],key)

    def test_sulphur_q4_is_usable_without_the_external_mac_drive(self):
        with patch.object(mp,"read",return_value={}),patch.dict(mp.OPTIONAL,sulphur3=Path("/missing/s3.gguf")):
            for provider in NODES:
                p=dict(mode="t2v",prompt="fixture",quality="native",steps=20,seed=42,width=512,height=512,
                       duration_mode="manual",seconds=1,sampler_name="euler",license_region_confirmed=True,
                       license_use_confirmed=True,license_use="license_permitted",license_user_region="CA",license_node_region="CA")
                cfg=dict(provider=provider,gpu="H100",profile="workbench",cache=True,minutes=30,rate=0)
                with self.subTest(provider=provider):
                    s=wb.resolve(dict(model=vm.SULPHUR,params=p),cfg)
                    self.assertEqual(s["weights"]["base"],vm.SULPHUR_LOCAL)
                    self.assertEqual(s["local_files"],{})
                    self.assertEqual(s["model_license"],vm.LICENSE_SCOPE["sulphur"])

    def test_t4_never_admitted_for_moss(self):
        with self.assertRaises(ValueError):
            wb.resolve(dict(params=dict(mode="image",image_engine="moss")),dict(provider="colab",gpu="T4"))
