"""Official LTX 2.5 contract; synthetic files and mocked native pipeline only."""
import contextlib,copy,json,tempfile,types,sys,unittest,zipfile
from pathlib import Path
from unittest.mock import Mock,patch
import ltx25_worker as worker
import video_models as vm
import cloud, colab_workbench as wb, ssh_runner, ssh_node, pipeline as g, mcp_local, storyboard_queue

class LTX25(unittest.TestCase):
    cfg=dict(provider="hyperstack",gpu="A6000",index=0,node_id="fixture",minutes=120,rate=.55,cache=True,profile="workbench")
    card=dict(uuid="fixture",gpu="A6000",total=46068,free=46000,driver=570)
    def body(self,**kw):
        p=dict(mode="diffusers_video",resolution="1080",quality="1080",portrait=False,seconds=2,
               seed=42,steps=11,prompt="Synthetic landscape",ltx25_mode="t2v",ltx25_offload="disk",ltx25_strength=.8,
               license_use_confirmed=True,license_use="license_permitted")
        p.update(kw);return dict(model=vm.LTX25,params=p)
    def setUp(self):
        self.stack=contextlib.ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(ssh_node,"saved",return_value={"cards":[self.card]}))
        self.stack.enter_context(patch.object(ssh_node,"lookup",return_value={"uuid":"fixture","target":{"address":"fixture.invalid","port":22}}))
    def spec(self,**kw):
        return vm.resolve(self.body(**kw),lambda x:x,self.cfg.copy())
    def test_manifest_and_size_gated_preflight(self):
        s=self.spec()
        self.assertEqual((s["width"],s["height"],s["output_width"],s["output_height"],s["frames"],s["steps"]),(1920,1088,1920,1080,49,11))
        self.assertEqual(worker.verify_manifest({"weights":s["weights"],"model_license":s["model_license"]}),
                         vm.MODELS[vm.LTX25]["files"])
        self.assertEqual(ssh_runner.licensed_manifest(s["weights"]),ssh_runner.LTX25_LICENSED)
        self.assertEqual(ssh_runner.capacity_manifest(s["weights"]),ssh_runner.LTX25_LICENSED)
        self.assertEqual(vm.review(s)["download"],0)
        for field,value in [("revision","0"*40),("gated",False),("file_sizes",{})]:
            bad=copy.deepcopy(s["weights"]);bad["video_diffusers"][field]=value
            with self.assertRaises(ValueError):worker.verify_manifest({"weights":bad,"model_license":worker.LICENSE})
        with self.assertRaises(ValueError):worker.verify_manifest({"weights":s["weights"],"model_license":"wrong"})
    def test_limits_and_no_provider_substitution(self):
        for changes in (dict(steps=12),dict(seconds=3.5),dict(resolution="720",quality="1080"),
                        dict(license_use_confirmed=False),dict(license_use="academic_research"),dict(ltx25_offload="none")):
            with self.assertRaises(ValueError):self.spec(**changes)
        with self.assertRaises(ValueError):vm.resolve(self.body(),str,None)
        s=vm.resolve(self.body(),str,dict(self.cfg,provider="deepinfra_ssh"))
        self.assertEqual(s["cloud"]["provider"],"deepinfra_ssh")
        self.assertTrue(s["weights"]["video_diffusers"]["gated"])
        for change in (dict(cache=False),dict(provider="runpod"),dict(tela=True)):
            with self.assertRaises(ValueError):vm.resolve(self.body(),str,dict(self.cfg,**change))
    def test_keyframes_exact_packet_and_license(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); pics=[]
            for i in range(3):
                p=root/f"synthetic-{i}.png"
                g.ff("-f","lavfi","-i",f"color=blue:s=64x64","-frames:v","1",p);pics.append(str(p))
            s=self.spec(ltx25_mode="ref2v",refs=dict(images=pics,videos=[],audios=[]))
            packet=wb.Packet(s,root,wb.stamp(s));data=vm.part(s,packet);packet.parts=[data]
            self.assertEqual([k["index"] for k in data["keyframes"]],[0,24,48])
            self.assertEqual(worker.validate(data),vm.LTX25)
            with self.assertRaises(ValueError):worker.validate(dict(data,height=1080))
            with self.assertRaises(ValueError):worker.validate(dict(data,steps=12))
            packet.write()
            with zipfile.ZipFile(root/"input.zip") as z:
                self.assertIn("ltx25_worker.py",z.namelist())
                job=json.loads(z.read("job.json"))
                self.assertEqual(job["parts"][0]["keyframes"],data["keyframes"])
                self.assertNotIn(str(root),json.dumps(job))
            opts=json.loads((root/"options.json").read_text())
            self.assertEqual(opts["licensed"],ssh_runner.LTX25_LICENSED)
            self.assertEqual(opts["licensed_offload"],"disk")
            with self.assertRaises(ValueError):self.spec(ltx25_mode="ref2v",refs=dict(images=pics,videos=["bad"],audios=[]))
    def test_explicit_720_timing_and_aspect_fit(self):
        from test_storyboard_bundle import png
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);pics=[]
            for i in range(5):
                p=root/f"anchor-{i}.png";p.write_bytes(png(i));pics.append(str(p))
            indices=[0,17,39,55,95]
            args=dict(resolution="720",quality="720",seconds=4,ltx25_mode="ref2v",
                      refs=dict(images=pics,videos=[],audios=[]),ltx25_keyframe_indices=indices)
            s=self.spec(**args)
            self.assertEqual((s["frames"],s["output_width"],s["output_height"]),(97,1280,720))
            packet=wb.Packet(s,root,wb.stamp(s));data=vm.part(s,packet)
            self.assertTrue(data["keyframe_timeline"])
            self.assertEqual([k["index"] for k in data["keyframes"]],[0,17,39,55,96])
            self.assertEqual(worker.validate(data),vm.LTX25)
            # A square source must remain square inside the content-safe 720
            # rectangle; verify real pixels and outer padding, not metadata alone.
            import subprocess
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/"input0.png"),"-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertEqual(len(raw),1280*768*3)
            pix=lambda x,y:raw[(y*1280+x)*3:(y*1280+x)*3+3]
            self.assertEqual(pix(640,12),b"\0\0\0")
            self.assertEqual(pix(100,384),b"\0\0\0")
            self.assertEqual(pix(640,24),bytes([0,55,99]))
            self.assertEqual(pix(640,743),bytes([0,55,99]))
            self.assertEqual(pix(640,744),b"\0\0\0")
            for invalid in ([0,17,17,55,95],[0,17,39,55,96],[1,17,39,55,95]):
                with self.assertRaises(ValueError):self.spec(**dict(args,ltx25_keyframe_indices=invalid))
            wrong=copy.deepcopy(data);wrong["keyframes"][3]["index"]=95
            with self.assertRaises(ValueError):worker.validate(wrong)
            del data["keyframe_timeline"]
            with self.assertRaises(ValueError):worker.validate(data)
    def test_licensed_missing_read_only(self):
        rows=ssh_runner.LTX25_LICENSED
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/"models").mkdir()
            with patch.object(ssh_runner,"ephemeral_status",return_value={"ready":True,"free":1<<40}),patch.object(ssh_runner,"workspace_dir",return_value=root),\
                 patch.object(ssh_runner,"cache_stat",return_value=None),patch.object(ssh_runner,"host_available_ram",return_value=55<<30):
                with self.assertRaisesRegex(ssh_runner.Stop,"ltx25_missing"):ssh_runner.licensed_status(rows,"disk")
                self.assertEqual(list((root/"models").iterdir()),[])
        with self.assertRaises(ssh_runner.Stop):ssh_runner.validate_licensed([dict(rows[0],size=1),*rows[1:]])
    def test_access_metadata_only_existing_env(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);mockenv=root/"video-diffusers-py312-cu128-291";(mockenv/"bin").mkdir(parents=True);(mockenv/"bin/python").touch()
            ran=Mock(return_value=types.SimpleNamespace(stdout="verified\n"))
            with patch.object(ssh_runner.sys,"version_info",types.SimpleNamespace(major=3,minor=12)),patch.object(ssh_runner,"ephemeral_status",return_value={"ready":True}),patch.object(ssh_runner,"workspace_dir",return_value=root),patch.object(ssh_runner,"private_existing",side_effect=lambda p:p==mockenv),patch.object(ssh_runner,"cache_stat",return_value=None),patch.object(ssh_runner.sp,"run",ran):
                self.assertEqual(ssh_runner.ltx25_access(),dict(access="verified",preloaded=False))
                self.assertIn("get_hf_file_metadata",ran.call_args.args[0][-1])
                self.assertIn("token=True",ran.call_args.args[0][-1])
                self.assertNotIn("hf_hub_download",ran.call_args.args[0][-1])
                self.assertNotIn("auth login",ran.call_args.args[0][-1])
        # Wrong destination fields/credentials never reach the SSH connection.
        with self.assertRaises(ValueError):ssh_node.ltx25_access(dict(node_id="fixture",index=0,gpu="A6000",token="dummy"))
    def test_no_download_for_missing_weights(self):
        s=self.spec()
        with patch("cuda_weights.relative_cache",return_value=None),patch("urllib.request.urlopen",side_effect=AssertionError("network")):
            with self.assertRaisesRegex(RuntimeError,"preloaded"):worker.verified_files({"weights":s["weights"],"model_license":s["model_license"]},Path("/missing"))
    def test_actual_native_api_arguments_silent(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);g.ff("-f","lavfi","-i","color=blue:s=1920x1088","-frames:v","1",root/"input0.png")
            p=self.spec()
            data=vm.part(p,Mock());data.update(ltx25_mode="i2v",keyframes=[dict(image="input0.png",index=0,strength=.8)])
            pipeline=Mock(return_value=types.SimpleNamespace(video=iter(()),audio="discard",num_frames=49))
            construct=Mock(return_value=pipeline);encode=Mock();paths=Mock();condition=Mock()
            values=dict(torch=types.SimpleNamespace(device=lambda x:x,inference_mode=contextlib.nullcontext),
                **{"ltx_pipelines.distilled":types.SimpleNamespace(DistilledPipeline=construct),
                   "ltx_pipelines.utils.model_paths":types.SimpleNamespace(ModelPaths=types.SimpleNamespace(from_split=paths)),
                   "ltx_pipelines.utils.types":types.SimpleNamespace(ImageConditioningInput=types.SimpleNamespace(at=condition),OffloadMode=lambda x:x),
                   "ltx_pipelines.utils.constants":types.SimpleNamespace(DISTILLED_SIGMA_VALUES=worker.SG1,STAGE_2_DISTILLED_SIGMA_VALUES=worker.SG2),
                   "ltx_pipelines.utils.media_io":types.SimpleNamespace(encode_video=encode),
                   "ltx_pipelines":types.ModuleType("ltx_pipelines"),"ltx_pipelines.utils":types.ModuleType("ltx_pipelines.utils"),
                   "ltx_pipelines.utils.samplers":types.SimpleNamespace(tqdm=lambda x,*a,**k:x)})
            values["ltx_pipelines"].utils=values["ltx_pipelines.utils"];values["ltx_pipelines.utils"].samplers=values["ltx_pipelines.utils.samplers"]
            with patch.dict(sys.modules,values):worker.render(data,dict((k,"fixture/"+v) for k,v in worker.COMPONENTS.items()),root)
            self.assertEqual(construct.call_args.kwargs["offload_mode"],"disk")
            self.assertIsNone(construct.call_args.kwargs["quantization"])
            self.assertEqual(pipeline.call_args.kwargs["num_frames"],49)
            self.assertEqual(pipeline.call_args.kwargs["height"],1088)
            self.assertEqual(condition.call_args.args[1:],(0,.8))
            self.assertIsNone(encode.call_args.args[2])
    def test_native_progress_only_completed_steps(self):
        mock=types.SimpleNamespace(tqdm=lambda x,*a,**k:x)
        original=mock.tqdm
        with patch.object(worker,"stage") as out,worker.sampler_progress(mock):
            self.assertEqual(list(mock.tqdm(range(8))),list(range(8)))
            self.assertEqual(list(mock.tqdm(range(3))),list(range(3)))
            self.assertEqual([x.args[0] for x in out.call_args_list],[f"step {i}/11" for i in range(1,12)])
        self.assertIs(mock.tqdm,original)
    def test_crop_native_1080(self):
        class Packet:
            def __init__(self,s,tmp,expected):self.parts=[];self.outputs=[]
            def finish(self):g.ff("-f","lavfi","-i","color=blue:s=1920x1088:r=24","-frames:v","25","-pix_fmt","yuv420p","-c:v","libx264",self.outputs[0])
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);s=self.spec(seconds=1)
            with patch.object(wb,"Packet",Packet),patch.object(wb,"stamp",return_value="exact"):vm.render(s,root,"exact")
            info,seconds,sound=g.probe(root/"video.mp4")
            self.assertEqual((info["width"],info["height"],int(info["nb_frames"]),seconds,sound),(1920,1080,24,1.,False))
    def test_mcp_never_confirms_license_or_selects_compute(self):
        rows={"cloud_models":[{"name":vm.LTX25}]}
        with patch.object(mcp_local,"models",return_value=rows):
            p=mcp_local.draft(None,dict(mode="t2v",prompt="Synthetic",model=vm.LTX25,runtime="hyperstack",gpu="A6000"))
            self.assertEqual((p["width"],p["height"],p["ltx25_offload"],p["steps"],p["quality"]),(1920,1088,"disk",11,"1080"))
            self.assertNotIn("license_use_confirmed",p)
            with self.assertRaises(ValueError):mcp_local.draft(None,dict(mode="t2v",prompt="Synthetic",model=vm.LTX25,runtime="local"))
if __name__=="__main__":unittest.main()
