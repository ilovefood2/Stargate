"""Offline contract tests. No provider, account, weights or GPU required."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud
import colab_workbench as wb
import jobs
import pipeline as g
import tela
import tela_worker as tw
import test_colab_workbench as old


def request(mode="t2v",options=None,**params):
    body=old.request(mode,**params)
    body["cloud"].update(gpu="L4",tela=options or {})
    return body


class Native(unittest.TestCase):
    samples=old.Workbench.samples
    render=old.Workbench.render
    def setUp(self):
        old.Workbench.setUp(self)
        for ctx in (patch.object(cloud,"balance",return_value=dict(connected=True,eligible=["L4","G4","A100","H100"])),
                    patch.object(cloud,"status",return_value=dict(installed=dict.fromkeys(tela.GPUS,True)))):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_plan(self):
        for provider,cards in tela.GPUS.items():
            if provider in ("deepinfra_ssh","hyperstack"):continue
            for gpu in cards:
                d=request(options=dict(steps="liteca",spark="on"))
                if gpu=="A100":
                    d["cloud"]["tela"]["sm80"]="build"
                    if provider=="colab":d["cloud"]["high_ram"]=True
                if gpu in ("H100","H200"):d["cloud"]["tela"]["sm90"]="build"
                d["cloud"].update(provider=provider,gpu=gpu)
                q=cloud.prepare(d,jobs.media)
                s=jobs.resolve(d)
                self.assertEqual(wb.stamp(s),d["_photos"])
                self.assertNotIn("cuda",s)
                self.assertEqual(q["cloud"]["profile"],"workbench")
                self.assertIn("tela",q["model"])
                self.assertEqual(s["weights"]["base"],wb.CATALOG[jobs.FL_INT8])
        self.assertEqual(tw.runtime("8.0",570,True),"sm80")
        with self.assertRaises(ValueError):tw.runtime("8.9",580,True)
        self.assertEqual(tw.runtime("8.9",570),"cu128")
        self.assertEqual(tw.runtime("12.0",580),"cu134")
        for cap,drv in (("8.0",600),("9.0",580),("8.9",550)):
            with self.assertRaises(ValueError):tw.runtime(cap,drv)

    def test_reject_before_request(self):
        for bad in (dict(gpu="auto"),dict(gpu="A100"),dict(gpu="H100"),dict(gpu="G4",fallback=True),
                    dict(provider="deepinfra"),dict(tela={"script":"exit 1"}),dict(tela={"model":"nvfp4"}),
                    dict(tela={"model":"singularity"}),dict(tela={"model":"singularity_v3"}),dict(tela={"text":"@secret"})):
            d=request()
            d["cloud"].update(bad)
            with self.assertRaises(ValueError):cloud.prepare(d,jobs.media)
        with self.assertRaises(ValueError):jobs.resolve(request(options=dict(steps="liteca"),steps=6))
        with self.assertRaises(ValueError):jobs.resolve(request(options=dict(checkpoint="2",phase="resume")))
        self.assertFalse(cloud.PENDING)

    def test_sm80(self):
        import tela_sm80 as sm
        d=request(options=dict(sm80="build"))
        with self.assertRaises(ValueError):jobs.resolve(d)
        d["cloud"].update(gpu="A100",high_ram=True)
        self.render(d)
        j=self.received[0]
        args=tw.command(j["parts"][0],j["tela"],{k:r["file"] for k,r in j["weights"].items()},0,"out.mp4")
        self.assertIn("attn=int8",args)
        report=dict(build=dict(cuda_architectures="80"),gpu=dict(cc=80,name="NVIDIA A100",ok=True,
                    kernel_image_ok=True,support="untested"))
        sm.verify_device(report)
        for key,bad in [("cc",86),("name","NVIDIA A30"),("kernel_image_ok",False),("ok",False)]:
            with self.assertRaises(RuntimeError):sm.verify_device(dict(report,gpu={**report["gpu"],key:bad}))

    def test_output(self):
        self.samples()
        d=request("ref2v",dict(model="singularity_v3",refs="dna",text="plato2",tokens="pcrg"),
                  steps=6,refs=dict(images=[self.img],videos=[],audios=[]),lora_name=jobs.PIKA)
        dest=self.render(d)
        self.assertTrue((dest/"video.mp4").exists())
        j=self.received[0]
        self.assertEqual(j["weights"]["base"]["file"],"Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors")
        self.assertEqual(j["weights"]["base"]["repo"],"DataifyResearch/Minimax-h3_Singularity_V3")
        self.assertIn("key",j["weights"])
        self.assertFalse("cuda" in j["parts"][0])
        paths={k:r["file"] for k,r in j["weights"].items()}
        argv=tw.command(j["parts"][0],j["tela"],dict(paths,clip="dir"),0,"out.mp4")
        self.assertIn("--knots",argv)
        self.assertNotIn("--steps",argv)
        self.assertIn("dna",argv)
        self.assertIn("--plato-key",argv)
        self.assertEqual(argv[argv.index("--ref")+1],"input0.png")
        self.assertEqual(json.loads((dest/"job.json").read_text())["cloud_render"]["engine"],"tela")

    def test_image(self):
        self.samples()
        d=request("image",dict(size="4096x4096"),width=256,height=256)
        s=jobs.resolve(d)
        self.assertEqual(s["width"],4096)
        d=request("image",dict(image="ideogram"),width=256,height=256,sources=[self.img],manual_mask=self.img)
        with self.assertRaises(ValueError):jobs.resolve(d)
        d["cloud"].update(cache=True,tela=dict(image="ideogram",licensed="yes"))
        self.render(d)
        j=self.received[0]
        self.assertTrue(all(v["gated"] for v in j["weights"].values()))
        a=tw.command(j["parts"][0],j["tela"],{k:v["file"] for k,v in j["weights"].items()},0,"result0.png")
        self.assertIn("--mask",a)
        self.assertIn("--canvas",a)
        self.assertNotIn("--spark",a)

    def test_facefix(self):
        self.samples()
        d=request("image",dict(facefix="on",diffusion="on"),width=256,height=256,sources=[self.img])
        with self.assertRaisesRegex(ValueError,"FaceFix"):jobs.resolve(d)
        d["params"]["manual_mask"]=self.img
        self.render(d)
        j=self.received[0]
        a=tw.command(j["parts"][0],j["tela"],{k:v["file"] for k,v in j["weights"].items()},0,"result0.png")
        for flag in ("--facefix","--diff-diffusion"):
            self.assertEqual(a[a.index(flag)+1],"on")
        self.assertIn("--mask",a)
        self.assertIn("--offline",a)
        self.assertEqual(a[a.index("--metadata")+1],"none")

    def test_swap(self):
        self.samples()
        d=request("viggle",swap_engine="metal",source_video=self.movie,ref_images=[self.img],
                  short_edge=480,swap_start=.25,swap_end=4.25,swap_audio="source",swap_window=90,
                  steps=6,swap_preset="lcm",lora_name=jobs.PIKA,sampler_name="lcm",prompt="A || B")
        d["model"]=jobs.REMIX_REF
        self.render(d)
        j=self.received[0]
        self.assertEqual(len(j["parts"]),2)
        a=tw.command(j["parts"][1],j["tela"],{k:v["file"] for k,v in j["weights"].items()},1,"out.mp4","result0.mp4")
        self.assertIn("--extend",a)
        self.assertIn(j["parts"][1]["forced"],a)

    def test_windows_and_quant(self):
        d=request(options=dict(model="int4",blend="average",rope="global"),seconds=22,
                  longform=dict(window=141,overlap=39))
        s=jobs.resolve(d)
        self.assertNotIn("longform",s)
        self.assertEqual(s["windows"],1)
        self.assertEqual(s["tela"]["quant"],"w4a8")
        a=tw.command(s,s["tela"],s["weight_names"],0,"x.mp4")
        self.assertIn("--window-frames",a)
        self.assertIn("global",a)
        d["cloud"]["tela"]["refs"]="dna"
        with self.assertRaises(ValueError):jobs.resolve(d)

    def test_checkpoint_roundtrip(self):
        d=request(options=dict(checkpoint="3"),prompt="@/etc/private\n风吹草地",steps=6)
        first=jobs.resolve(d)
        original=g.run
        seen=[]
        header=json.dumps({"__metadata__":{"format":"tela_av_latent_v1"},
            "video":{"dtype":"F32","shape":[1,1,1,1],"data_offsets":[0,4]},
            "audio_state":{"dtype":"F32","shape":[1,1],"data_offsets":[4,8]}}).encode()
        state=len(header).to_bytes(8,"little")+header+bytes(8)
        def fake(exe,argv):
            seen.append(argv)
            self.assertNotIn(d["params"]["prompt"],argv)
            self.assertEqual(Path("prompt0.txt").read_text(),d["params"]["prompt"])
            if "--stop-preview" in argv:
                Path("state.safetensors").write_bytes(state)
            else:self.assertEqual(Path("state.safetensors").read_bytes(),state)
            out=argv[argv.index("--stop-preview" if "--stop-preview" in argv else "-o")+1]
            original(["ffmpeg","-v","error","-f","lavfi","-i","color=s=192x128:r=24","-f","lavfi","-i","anullsrc",
                      "-t",str(first["frames"]/24),"-c:v","libx264","-c:a","aac",out])
        def bridge(args,*other,**kw):
            if not any(str(x).endswith("cloud_bridge.py") for x in args):return original(args,*other,**kw)
            prev=Path.cwd()
            try:
                os.chdir(args[-1])
                with zipfile.ZipFile("input.zip") as z:
                    self.assertIn("tela_worker.py",z.namelist())
                    z.extractall()
                job=json.loads(Path("job.json").read_text())
                tw.render(job,"mock",first["weight_names"])
            finally:os.chdir(prev)
        with patch.object(tw,"execute",side_effect=fake),patch.object(g,"run",side_effect=bridge):
            for phase in ("preview","resume"):
                body=copy.deepcopy(d)
                body["cloud"]["tela"]["phase"]=phase
                s=jobs.resolve(body)
                tmp=self.root/phase
                tmp.mkdir()
                wb.render(s,wb.stamp(s),tmp)
                self.assertTrue((tmp/"video.mp4").is_file())
        self.assertIn("--stop-after-step",seen[0])
        self.assertIn("--resume-step",seen[1])
        corrupt=Path(first["state"])
        corrupt.write_bytes(state[:-1])
        with self.assertRaisesRegex(ValueError,"断点不完整"):jobs.resolve(copy.deepcopy(body))
        corrupt.write_bytes(state)
        d["params"]["seed"]+=1
        d["cloud"]["tela"]["phase"]="resume"
        with self.assertRaises(ValueError):jobs.resolve(d)

    def test_hashes(self):
        sample=self.root/"cache"
        sample.write_bytes(b"abc")
        self.assertTrue(tw.valid(sample,dict(size=3,sha256=hashlib.sha256(b"abc").hexdigest())))
        self.assertTrue(tw.valid(sample,dict(size=3,blob=hashlib.sha1(b"blob 3\0abc").hexdigest())))
        self.assertFalse(tw.valid(sample,dict(size=3,sha256="bad")))
        for row in tela.EXTRA.values():
            self.assertRegex(row["revision"],"^[0-9a-f]{40}$")
            self.assertTrue(row["size"]>0)
            self.assertTrue(row.get("blob") or row.get("sha256"))

if __name__=="__main__":unittest.main()
