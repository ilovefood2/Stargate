"""Offline smoke tests with synthetic weights. No GPU, network or user data."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import queue
import struct
import tempfile
import unittest
from unittest.mock import patch

import cloud
import image_models
import jobs
import model_paths
import moss_image as m
import studio_server as server


class MossImage(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root=Path(scratch.name).resolve()
        self.folder=self.root/"weights"
        self.folder.mkdir()
        self.file=self.folder/"test.safetensors"
        self.file.write_bytes(b"abc")
        exe=self.root/"python"
        exe.touch()
        fixture=dict(revision="1"*40,files={self.file.name:[3,hashlib.sha256(b"abc").hexdigest()]})
        for p in (patch.multiple(m,MODEL=fixture,PY=exe),
                  patch.object(model_paths,"read",return_value={}),
                  patch.dict(model_paths.OPTIONAL,moss=self.folder),
                  patch.multiple(server,HISTORY=self.root,tasks={},waiting=queue.Queue(),running={},source_of={}),
                  patch.object(image_models,"HISTORY",self.root)):
            p.start()
            self.addCleanup(p.stop)
        self.data=dict(mode="image",image_engine="moss",width=512,height=512,prompt="中文排版",seed=42)

    def test_status_and_integrity(self):
        self.assertFalse(m.check_files(self.folder))
        self.assertEqual(m.verify_manifest(m.MODEL,self.folder),3)
        self.assertTrue(m.info(self.folder)["verified"])
        self.file.write_bytes(b"bad")
        self.assertFalse(m.check_files(self.folder))
        with self.assertRaisesRegex(ValueError,"校验失败"):
            m.verify_manifest(m.MODEL,self.folder)
        self.file.unlink()
        self.assertEqual(m.info(self.folder)["bytes"],0)
        with self.assertRaisesRegex(ValueError,"模型不完整"):
            jobs.resolve(dict(params=self.data))

    def test_text_only_and_no_cloud_fallback(self):
        with patch.object(m,"PY",self.root/"missing"):
            with self.assertRaisesRegex(ValueError,"setup_moss"):jobs.resolve(dict(params=self.data))
        for change in [dict(sources=["a.png"]),dict(source="a.png"),dict(manual_mask="x"),
                       dict(character_sheet=True),dict(width=511),dict(width=2048,height=2048),
                       dict(steps=0),dict(prompt=" "),dict(guidance=float("nan")),
                       dict(guidance=1,negative_prompt="blur")]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                jobs.resolve(dict(params=dict(self.data,**change)))
        for cfg in (dict(provider="deepinfra"),dict(provider="hyperstack",tela={"model":"foo"})):
            with self.assertRaisesRegex(ValueError,"CUDA"):
                cloud.prepare(dict(params=self.data,cloud=cfg),str)

    def test_node_without_mac_weights(self):
        import zipfile
        import colab_workbench as wb
        import moss_cuda
        import ssh_node
        self.file.unlink()
        for provider in ("hyperstack","deepinfra_ssh","colab","modal","runpod"):
            cfg=dict(provider=provider,profile="workbench",cache=False,gpu="H100",minutes=30,rate=0)
            body=dict(params=dict(self.data,steps=25,guidance=4.5,negative_prompt="test"),cloud=cfg)
            with patch.object(ssh_node,"options",return_value=cfg),patch.object(cloud,"status",return_value={"installed":{provider:True}}), \
                 patch.object(ssh_node,"lookup",return_value={"target":{"address":"example","port":22},"uuid":"fixture"}), \
                 patch.object(ssh_node,"storage_preflight",return_value={"ready":True,"free":100<<30}), \
                 patch.object(model_paths,"read",side_effect=AssertionError("local model lookup")),patch.object(m,"PY",self.root/"absent"), \
                 patch.object(cloud,"balance",return_value=dict(connected=True,eligible=["H100"],denied=[])), \
                 patch.dict(cloud.PENDING,{},clear=True):
                review=cloud.prepare(body,str)
                self.assertIn("MOSS",review["model"])
                self.assertEqual(review["download"],27.22)
                self.assertEqual(review["cloud"]["provider"],provider)
                approved,_=cloud.consume(review["ticket"])
                with self.assertRaises(ValueError):cloud.consume(review["ticket"])
                spec=jobs.resolve(approved)
                self.assertEqual(spec["weights"]["moss"]["repo"],moss_cuda.REPO)
                self.assertEqual(spec["local_files"],{})
                self.assertEqual(spec["image_label"],m.CUDA_LABEL)
                tmp=self.root/provider
                tmp.mkdir()
                packet=wb.Packet(spec,tmp,approved["_photos"])
                packet(spec,tmp,tmp)
                packet.write()
                with zipfile.ZipFile(tmp/"input.zip") as z:
                    job=json.loads(z.read("job.json"))
                    self.assertIn("moss_cuda.py",z.namelist())
                    self.assertFalse(any(x.endswith(".safetensors") for x in z.namelist()))
                    self.assertNotIn(str(self.root),str(job))
                part=moss_cuda.validate(job)
                self.assertEqual((part["seed"],part["steps"],part["guidance"],part["negative_prompt"]),(42,25,4.5,"test"))
                self.assertEqual(part["images"],[])
                job["weights"]["moss"]["revision"]="invalid"
                with self.assertRaises(ValueError):moss_cuda.validate(job)

    def test_cuda_worker_and_result_import_with_synthetic_node(self):
        import os,sys,types,zipfile
        from unittest.mock import MagicMock
        import colab_workbench as wb, moss_cuda, cuda_weights
        cfg=dict(provider="modal",gpu="H100",profile="workbench",cache=False,minutes=30,rate=0)
        spec=wb.resolve(dict(params=self.data.copy()),cfg)
        result=self.root/"result"
        result.mkdir()
        calls=[]
        def send(args):
            tmp=args[-1]
            with zipfile.ZipFile(tmp/"input.zip") as source:
                job=json.loads(source.read("job.json"))
            self.assertEqual(job["gpu"],"H100")
            pipeline=MagicMock()
            image=pipeline.return_value.images[0]
            image.size=(512,512)
            image.save.side_effect=lambda filename,**kw:Path(filename).write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            torch=MagicMock()
            torch.cuda.get_device_name.return_value="NVIDIA H100"
            upstream=MagicMock()
            upstream.MOSSImagePipeline.return_value=pipeline
            before=Path.cwd()
            try:
                os.chdir(tmp)
                with patch.dict(sys.modules,torch=torch,diffusers=MagicMock(),transformers=MagicMock()), \
                     patch.dict(os.environ,SG_MODEL_DIR=str(tmp/"models")),patch.object(moss_cuda,"install"), \
                     patch.object(moss_cuda,"load_pipeline",return_value=upstream), \
                     patch.object(cuda_weights,"fetch",return_value={"moss":str(tmp/"models")}) as fetch:
                    moss_cuda.run(job)
                    fetch.assert_called_once_with(spec["weights"],tmp/"models")
                    pipeline.enable_model_cpu_offload.assert_called_once()
                    calls.append(pipeline.call_args.kwargs)
            finally:os.chdir(before)
        with patch.object(m.g,"run",side_effect=send),patch.object(m.g,"room"), \
             patch.object(m.g,"probe",return_value=({"width":512,"height":512},0,False)):
            wb.render(spec,wb.stamp(spec),result)
        self.assertTrue((result/"image.png").is_file())
        self.assertEqual(calls[0]["prompt"],self.data["prompt"])
        self.assertEqual(calls[0]["num_inference_steps"],50)
        self.assertEqual(calls[0]["guidance_scale"],3.0)

    def test_publish_and_recover(self):
        data=dict(params=dict(self.data,negative_prompt="blur"))
        job=server.submit(data)["job_id"]
        dest=self.root/job
        self.addCleanup(server.tasks[job]["_hold"].close)
        self.assertEqual(server.waiting.get_nowait(),(job,data))
        self.assertEqual(server.tasks[job]["backend"],"moss_mlx")
        def run(args,env,budget,**options):
            self.assertEqual(args[0],m.PY)
            self.assertEqual(env["HF_HUB_OFFLINE"],"1")
            self.assertNotIn(self.data["prompt"],str(args))
            request=json.loads(args[-2].read_text())
            self.assertEqual(request["steps"],50)
            self.assertEqual(request["guidance"],3)
            self.assertEqual(request["negative_prompt"],"blur")
            self.assertEqual(request["seed"],42)
            args[-1].write_bytes(b"\x89PNG\r\n\x1a\n"+bytes(8)+struct.pack(">II",512,512))
        with patch.object(m.g,"run",side_effect=run),patch.object(m.g,"room"), \
             patch.object(m.g,"model_lock",return_value=nullcontext()),patch("resource_guard.Budget"):
            jobs.work(data,dest)
        self.assertTrue((dest/"image.png").is_file())
        self.assertFalse(list(dest.glob(".moss-*")))
        server.tasks[job]["_hold"].close()
        pic=image_models.gallery()[0]
        self.assertEqual((pic["image_label"],pic["image_engine"],pic["compute_provider"]),(m.LABEL,"moss","local"))
        self.assertEqual((pic["steps"],pic["quantize"],pic["guidance"]),(50,8,3))
