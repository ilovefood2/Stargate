"""Standing model routing contract. Every test runs without credentials or real models."""
from pathlib import Path
import json
import re
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
import zipfile

import cloud
import cloud_bridge
import cuda_diagnostics
import cuda_worker
import cuda_workbench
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
    def test_h3_cuda12_overrides_checkpoint_attention_before_guider(self):
        # A checkpoint can choose Kitchen even when the global SDPA flag is set.
        pytorch=object()
        sampler=Mock()
        sampler.RandomNoise.execute.return_value=["noise"]
        sampler.KSamplerSelect.execute.return_value=["euler"]
        sampler.SamplerCustomAdvanced.execute.return_value=["result"]
        sampler.BasicGuider.execute.side_effect=lambda model,pos:[model.model_options["transformer_options"].copy()]
        modules={"torch":NS(version=NS(cuda="12.8")),
                 "comfy.ldm.modules.attention":NS(attention_pytorch=pytorch),
                 "comfy_extras":NS(nodes_custom_sampler=sampler),
                 "sg_viggle":NS(RemakeNoise=lambda:NS(run=lambda pos,seed:["noise"]))}
        self.addCleanup(cuda_diagnostics.mark,cuda_diagnostics.PHASE)
        for mode in ("image","t2v","i2v","flf2v","ref2v","viggle","relay"):
            options={}
            model=NS(model_options={"transformer_options":options},
                     set_model_optimized_attention=lambda fn:options.update(optimized_attention_override=fn))
            with self.subTest(mode=mode),patch.dict(sys.modules,modules),patch.object(cuda_worker,"stage") as stage,\
                 patch.object(cuda_workbench,"stage"),patch.object(cloud_bridge,"REPORT",{}):
                sample=sampler.SamplerCustomAdvanced.execute
                sample.reset_mock()
                spec=dict(mode=mode,seed=42,cuda={"mode":"original"})
                self.assertEqual(cuda_workbench.solve(spec,model,None,None,None),"result")
                sample.assert_called_once()
                if mode=="relay":
                    stage.assert_not_called()
                    self.assertEqual(options,{})
                else:
                    self.assertIs(sample.call_args.args[1]["optimized_attention_override"],pytorch)
                    stage.assert_called_once()
                    cloud_bridge.record_compute(stage.call_args.args[0])
                    self.assertIn("PyTorch SDPA",cloud_bridge.REPORT["cuda"][0])

    def test_h3_keeps_cuda13_and_explicit_attention(self):
        for version,options in (("13.0",{}),("13.2",{}),("12.8",{"optimized_attention_override":object()})):
            model=Mock(model_options={"transformer_options":options})
            cuda_worker.configure_h3_attention(model,NS(version=NS(cuda=version)))
            model.set_model_optimized_attention.assert_not_called()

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
        self.assertEqual(set(mp.OPTIONAL),{*mp.PRECISIONS,*vm.MODELS,"magi2","sulphur3","moss","ref4","ref8","pika","remix",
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
                        if key==vm.LTX25 and provider not in ssh_node.PROVIDERS:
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

class EnvironmentParity(unittest.TestCase):
    def test_magi_streaming_is_worker_local_and_does_not_change_weights(self):
        import magi, magi_fetch
        for name in ("magi2_w4a8","magi2_int8"):
            with self.subTest(name=name),patch.object(magi,"check_local") as check:
                params=dict(mode="magi2",magi_mode="t2v",prompt="cup",fps=12.5,aspect="16:9",
                            resolution=352,seconds=1,steps=4,seed=42,magi_lora=1)
                with patch.object(magi_fetch,"install") as fetch:
                    spec=jobs.resolve(dict(params=params,model=name))
                    fetch.assert_not_called()
                check.assert_called_once_with(name)
                self.assertEqual((spec["backend"],spec["model"],spec["width"],spec["height"]),
                                 ("magi_mps",name,640,352))
                self.assertNotIn("cloud",spec)
                self.assertEqual(spec["steps"],4)
                self.assertEqual(spec["fps"],12.5)

    def test_magi_selected_variant_independent_of_provider(self):
        import magi,magi_worker
        for name,variant in magi_fetch.VARIANTS.items():
            for provider in ["local",*NODES]:
                with self.subTest(name=name,provider=provider),tempfile.TemporaryDirectory() as temp:
                    p=dict(mode="magi2",prompt="test",magi_mode="t2v",fps=24,aspect="16:9",
                           resolution=540,seconds=8,steps=4,seed=42,magi_lora=1.,magi_second=True)
                    data={"model":name,"params":p}
                    if provider=="local":
                        root=Path(temp)
                        (root/variant.marker).write_text(json.dumps(magi_fetch.manifest(name)))
                        self.assertEqual(magi_worker.verified_variant({"magi_model":name},root,True),variant)
                        with patch.object(magi,"check_local") as check:
                            spec=jobs.resolve(data)
                            check.assert_called_once_with(name)
                            self.assertEqual(spec["model"],name)
                            self.assertEqual(spec["backend"],"magi_mps")
                        continue
                    cfg=dict(provider=provider,gpu="H100",profile="workbench",cache=True,rate=0,minutes=30)
                    with patch.object(ssh_node,"options",return_value=cfg),patch.object(ssh_node,"lookup",return_value={}), \
                         patch.object(magi,"check_local",side_effect=AssertionError("no local weights")):
                        s=cloud.resolve(dict(data,cloud=cfg),jobs.media)
                        self.assertEqual(s["cloud"]["provider"],provider)
                        self.assertEqual(wb.stamp(s)["magi_manifest"],variant.digest)
                        self.assertIn(variant.label,wb.review(s)["model"])
                        packet=wb.Packet(s,Path(temp),wb.stamp(s))
                        packet.parts=[dict(mode="t2v")]
                        packet.write()
                        with zipfile.ZipFile(Path(temp)/"input.zip") as z:
                            self.assertEqual(json.loads(z.read("job.json"))["parts"][0]["magi_model"],name)
                            self.assertEqual(json.loads(z.read("magi_files.json")),magi_fetch.manifest(name))
                            for x in ("magi_fetch.py","magi_install.sh","worker.py"):self.assertIn(x,z.namelist())
                            self.assertNotIn("STARGATE_MAGI_MODELS",str(z.read("job.json")))
                            self.assertTrue(all(not n.endswith(".safetensors") for n in z.namelist()))

    def test_verified_local_diffusers_no_cloud_probe(self):
        self.assertEqual(set(vm.LOCAL_MODELS),set(vm.MODELS))
        for key in vm.MODELS:
            with self.subTest(key=key),patch.object(vm,"local_status",return_value={key:dict(ready=True)}), \
                 patch.object(vm,"folder",return_value=Path("/fixture")/key), \
                 patch.object(vm,"check_cloud",side_effect=AssertionError("not a node")):
                p=dict(mode="diffusers_video",steps=11 if key==vm.LTX25 else 6,
                       resolution="preview" if key=="wan21" else "720",seconds=1,seed=7,
                       prompt="test",license_use_confirmed=True,license_region_confirmed=True,
                       license_user_region="CA",license_use="academic_research" if key=="ltx" else "license_permitted")
                if key==vm.VACE:p["vace_mode"]="t2v"
                s=jobs.resolve(dict(model=key,params=p))
                self.assertEqual((s["model"],s["backend"],s["model_folder"]),(key,"video_mps","/fixture/"+key))
                self.assertNotIn("cloud",s)

    def test_no_local_bf16_gate_or_shard_substitution(self):
        files={k:Path("/test")/k for k in mp.PRECISIONS.values()}
        models={k:v for k,v in files.items() if k!=jobs.CLIP_BF16}
        with patch.object(jobs,"catalog",return_value=(models,{jobs.CLIP_BF16:files[jobs.CLIP_BF16],jobs.CLIP:Path("/q.gguf")},{},{})), \
             patch.object(mp,"read",return_value={}),patch.object(mp,"precision_file") as verify,patch.object(jobs,"local",side_effect=str), \
             patch.object(jobs,"media",side_effect=lambda x:"/tmp/"+x):
            for model in (jobs.REF_BF16,*vm.SULPHUR_BF16):
                p=dict(mode="ref2v" if "ref2va" in model else "t2v",width=320,height=192,steps=20,
                       seconds=1,seed=123,sampler_name="euler",prompt="test",
                       refs=dict(images=["a.png"],videos=[],audios=[]),license_use_confirmed=True,
                       license_use="license_permitted",license_region_confirmed=True,license_user_region="CA")
                if model==jobs.REF_BF16:p["clip_name"]=jobs.CLIP_BF16
                verify.reset_mock()
                spec=jobs.resolve(dict(params=p,model=model))
                self.assertEqual(spec["model"],str(files[model]))
                self.assertEqual(spec["backend"],"metal")
                self.assertEqual(verify.call_count,2 if model==jobs.REF_BF16 else 1)
                self.assertTrue(all(call.kwargs["verify"] for call in verify.call_args_list))

    def test_magi_space_uses_only_the_requested_manifest(self):
        import ssh_runner as runner
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            cache=root/".cache"/runner.WORKSPACE_NAME/"models"
            cache.mkdir(mode=0o700,parents=True)
            (cache/"MAGI-2").mkdir(mode=0o700)
            (cache/"MAGI-2"/"token.safetensors").write_bytes(b"test")
            plan=dict(private_cache=True,cache=True,weights=[dict(path="MAGI-2/token.safetensors",size=4)])
            with patch.object(runner.Path,"home",return_value=root),patch.object(runner.shutil,"disk_usage",return_value=SimpleNamespace(free=55<<30)):
                self.assertEqual(runner.magi_capacity(plan)["reusable"],4)
                self.assertEqual(runner.magi_capacity(dict(plan,cache=False))["reusable"],0)
                with self.assertRaises(runner.Stop):runner.magi_capacity(dict(plan,weights=[dict(path="../x",size=1)]))

    def test_long_ltx_matches_last_frame_without_repeating_timeline(self):
        import storyboard_queue as q
        with tempfile.TemporaryDirectory() as root:
            files=["a.png","b.png","c.png"]
            for f in files:(Path(root)/f).write_bytes(b"preview")
            p=dict(mode="diffusers_video",seed=2,steps=11,resolution="1080",seconds=12.5,
                   ltx25_mode="ref2v",refs=dict(images=files),ltx25_strength=.8,ltx25_offload="disk",
                   prompt="Walk",license_use="license_permitted",license_use_confirmed=True)
            e=dict(title="Exterior",index=0,model=vm.LTX25,params=p,slice=False,carry="off",**{"pass":False})
            with patch.object(jobs,"media",side_effect=lambda fn:str(Path(root)/fn)):
                pieces=q.split_entry(q.normalize_entry(e,0),False)
                self.assertAlmostEqual(sum(x["params"]["seconds"] for x in pieces),12.5)
                self.assertEqual([x["params"]["last_image_path"] for x in pieces if "last_image_path" in x["params"]],files[1:])
                self.assertTrue(all(x["params"]["seconds"]<=3 and not x["params"].get("refs") for x in pieces))
                self.assertTrue(all(x["carry"]=="auto" for x in pieces[1:]))
