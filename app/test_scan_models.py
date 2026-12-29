"""Header-only and offline tests for the model catalog and H3 still jobs."""
from pathlib import Path
import json
import math
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import h3_stills as still
import jobs as j
import model_paths as mp
import model_scan as scan
import optional_weights as optional


def fixture(path, tensors):
    path.parent.mkdir(exist_ok=True,parents=True)
    rows={}
    payload=bytearray()
    for name,shape in tensors.items():
        start=len(payload)
        payload+=struct.pack("<f",1.0)*math.prod(shape)
        rows[name]=dict(dtype="F32",shape=shape,data_offsets=[start,len(payload)])
    header=json.dumps(rows).encode()
    path.write_bytes(struct.pack("<Q",len(header))+header+payload)
    return path


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.models=self.root/"ComfyUI"/"models"
        self.models.mkdir(parents=True)
        for k,v in (("RT",self.root),("CONFIG",self.root/"settings.json")):
            patcher=patch.object(mp,k,v)
            self.addCleanup(patcher.stop)
            patcher.start()
        self.defaults={k:str(v) for k,v in mp.slots().items()}

    def test_nested_turbo_and_errors(self):
        turbo=fixture(self.models/"loras"/"sub"/mp.REF8,
                      {"diffusion_model.blocks.0.attn.qkv_proj.lora_A.weight":[1],
                       "token_refiner.test":[1]})
        fixture(self.models/"model_patches"/"h3_controlnet.safetensors",{"a":[1]})
        bad=fixture(self.models/"vae"/"minimax_h3_video_vae.safetensors",{"a":[1]})
        bad.write_bytes(bad.read_bytes()[:-1])
        items=scan.scan({"path":str(self.models)})["items"]
        byrole={q["slot"]:q for q in items}
        self.assertEqual(byrole["control"]["reason"],"invalid")
        self.assertEqual(byrole["video"]["reason"],"invalid")
        self.assertTrue(byrole["ref8"]["valid"])
        self.assertFalse(mp.CONFIG.exists())
        cfg=mp.save(dict(self.defaults,models=str(self.models),ref8=str(turbo)))
        self.assertEqual(mp.read(),cfg)
        self.assertEqual(j.catalog(cfg)[3][mp.REF8],turbo)
        with self.assertRaisesRegex(ValueError,"ref4"):
            mp.save(dict(self.defaults,ref4=str(turbo)))
        self.assertEqual(cfg,mp.read())
        self.assertEqual(mp.save({k:str(v) for k,v in mp.DEFAULTS.items()}),cfg)
        self.assertEqual(mp.save(dict(self.defaults,models="")),{})

    def test_scan_api(self):
        from email.message import Message
        from io import BytesIO
        import studio_server
        raw=json.dumps(dict(path=str(self.models))).encode()
        headers=Message()
        headers["Content-Type"]="application/json"
        headers["Content-Length"]=str(len(raw))
        req=SimpleNamespace(command="POST",headers=headers,rfile=BytesIO(raw))
        result=studio_server.Handler.api(req,"model-scan",{})
        self.assertEqual(result["items"],[])
        self.assertEqual(result["root"],str(self.models))
        self.assertFalse(mp.CONFIG.exists())

    def test_download_skips_custom(self):
        file=fixture(self.models/mp.PIKA,{"x":[1]})
        cfg={"pika":{"path":str(file),"flash":False}}
        with patch.object(mp,"read",return_value=cfg),patch.object(mp,"inspect"), \
                patch.object(optional,"WEIGHTS",self.root),patch.object(optional,"download") as download, \
                patch.object(optional,"log"), patch.object(optional.os,"umask"):
            row=optional.status()["items"][0]
            self.assertTrue(row["custom"] and row["ready"])
            self.assertEqual(row["path"],str(file))
            optional.main()
            download.assert_called_once_with(mp.REMIX)

    def test_root_and_escape(self):
        for path in (None, '/', str(Path.home()), '../weights', 'bad\x00name',str(self.root/"missing")):
            with self.assertRaises(ValueError):scan.scan({"path":path})
        with self.assertRaises(ValueError):scan.snapshot(str(self.models))
        external=fixture(self.models.parent/"ref2va_lora.safetensors",{"a":[1]})
        link=self.models/external.name
        link.symlink_to(external)
        cfg={"models":{"path":str(self.models),"files":[str(external),"../"+external.name,link.name]}}
        with patch.object(mp,"inspect") as reader:
            self.assertFalse(list(scan.entries(cfg)))
            self.assertFalse(scan.discover(self.models)["items"])
            reader.assert_not_called()

    def test_extra_loras(self):
        candidates=[fixture(self.models/"loras"/folder/"example_ref2va.safetensors",{"a":[1]})
                    for folder in ("A","B")]
        with patch.object(mp.subprocess,"run",return_value=SimpleNamespace(
                    returncode=0,stdout=b"50 blocks 208 projections 0 ignored 0 scale")):
            cfg=mp.save(dict(self.defaults,models=str(self.models)))
            keys=[k for slot,k,p in scan.entries(cfg)]
            self.assertEqual(len(set(keys)),2)
            self.assertEqual([k for _,k,_ in scan.entries(mp.read())],keys)
            adapters=[a for a in j.catalog_ui()["loras"] if a["name"] in keys]
            self.assertEqual(len(adapters),2)
            self.assertTrue(all(a["extra"] and a["variant"]=="ref2v" for a in adapters))
            candidates[0].write_bytes(b"broken")
            self.assertEqual(len(list(scan.entries(cfg))),1)
            with patch.object(scan,"LIMIT",1):
                self.assertTrue(scan.discover(self.models)["truncated"])

    def test_super_resolution_folders(self):
        for slot,files in mp.VR_FOLDERS.items():
            base=self.models/slot
            for name in files[1:]:
                fixture(base/name,{"a":[2]})
            (base/files[0]).write_text("{}")
            self.assertFalse(mp.inspect(slot,base))
            cfg=mp.save(dict(self.defaults,**{slot:str(base)}))
            item=mp.describe(cfg)[slot]
            self.assertTrue(item["folder"] and item["bytes"]>0)
            self.assertTrue(any(x["valid"] and x["slot"]==slot for x in scan.discover(self.models)["items"]))
            (base/files[-1]).write_bytes(b"bad")
            with self.assertRaises(ValueError):mp.inspect(slot,base)

    def test_controlnet(self):
        file=self.models/"model_patches"/"MiniMax-H3-Fun-ControlNet.safetensors"
        rows={"control_proj_in.weight":[5376,196],"control_blocks.0.before_proj.weight":[1]}
        for i in range(10):
            for part in ("adaln_proj.linear","after_proj","attn.qkv_proj","attn.q_norm","mlp.fc1"):
                rows[f"control_blocks.{i}.{part}.weight"]=[1]
        fixture(file,rows)
        entry,=scan.discover(self.models)["items"]
        self.assertTrue(entry["valid"])
        self.assertEqual(entry["slot"],"control")
        cfg=mp.save(dict(self.defaults,control=str(file)))
        self.assertEqual(mp.path(cfg,"control"),file)
        del rows["control_blocks.9.after_proj.weight"]
        fixture(file,rows)
        with self.assertRaises(ValueError):mp.inspect("control",file)

    def test_latent_upscaler(self):
        path=self.models/"latent_upscale_models"/"H3-3D.safetensors"
        dims={"conv_in.weight":[512,24,3,3,3],"conv_out.weight":[24,512,3,3,3],
              "conv_in.bias":[512],"conv_out.bias":[24],
              "norm_out.weight":[512],"norm_out.bias":[512],
              "embed.0.weight":[64,1],"embed.0.bias":[64],
              "embed.2.weight":[64,64],"embed.2.bias":[64],
              "in_blocks.0.in_layers.0.weight":[512],"out_blocks.0.in_layers.0.weight":[512]}
        fixture(path,dims)
        entry,=scan.discover(self.models)["items"]
        self.assertTrue(entry["valid"])
        self.assertEqual(entry["slot"],"latent2x")
        cfg=mp.save(dict(self.defaults,latent2x=str(path)))
        self.assertEqual(mp.path(cfg,"latent2x"),path)
        fixture(path,dict(dims,**{"conv_in.weight":[512,16,3,3,3]}))
        self.assertFalse(scan.discover(self.models)["items"][0]["valid"])

    def test_h3_image_pair(self):
        dit=fixture(self.models/"diffusion_models"/"minimax_h3_image.safetensors",
                    {"video_patch_proj.weight":[1],"final_layer.video_out.weight":[1]})
        vae=fixture(self.models/"vae"/"minimax_h3_image_vae_fp16.safetensors",
                    {"decoder.x_embedder.weight":[64,24],"decoder.proj_out.weight":[768,64],
                     "decoder.transformer_blocks.0.ff.w2.weight":[1,1],
                     "latents_mean":[24],"latents_std":[24]})
        hits=scan.discover(self.models)["items"]
        self.assertTrue(any(x["valid"] and x["slot"]=="h3image" for x in hits))
        cfg=mp.save(dict(self.defaults,h3image=str(self.models)))
        args=dict(width=512,height=512,prompt="test",steps=6,sources=["a.png"],image_strength=.5)
        spec=still.resolve(cfg,args,42,str)
        self.assertEqual(spec["backend"],"h3_image")
        for bad in (dict(sources=["a.mov"]),dict(width=510),dict(steps=8),dict(sources=[]),
                    dict(image_strength=0),dict(image_strength=float("nan"))):
            with self.assertRaises(ValueError):still.resolve(cfg,dict(args,**bad),42,str)
        work=self.root/"worker"
        work.mkdir()
        (self.root/"tokenizer").mkdir()
        encoder=self.root/"model.gguf"
        encoder.write_bytes(b"test")
        with patch.object(mp,"FL_BASE",self.root):
            still._prepare(self.models,work,encoder)
        self.assertEqual((work/"transformer/model.safetensors").resolve(),dit)
        self.assertEqual((work/"vae/model.safetensors").resolve(),vae)
        self.assertEqual((work/"text_encoder/model.gguf").resolve(),encoder)
        self.assertEqual(json.loads((work/"vae/config.json").read_text())["latents_mean"],[1.]*24)
        self.assertFalse((self.models/"vae/config.json").exists())
        self.assertEqual(mp.h3_folder(work),dit.stat().st_size+vae.stat().st_size)
        self.assertFalse(mp.inspect("h3image",work))
        (work/"vae/config.json").write_text("{}")
        with self.assertRaises(ValueError):mp.inspect("h3image",work)
        fixture(dit.with_name("second_h3_image.safetensors"),{"other":[1]})
        with self.assertRaises(ValueError):mp.inspect("h3image",self.models)

    @unittest.skipUnless(mp.images.H3_HERETIC.is_file() and mp.OPTIONAL["pika"].is_file()
            and all(x.exists() for x in mp.DEFAULTS.values()),"requires local H3 and Pika")
    def test_pika_uses_selected_encoder(self):
        mp.save(dict(self.defaults,clip=str(mp.images.H3_HERETIC)))
        ui=j.catalog_ui()
        self.assertEqual(ui["encoder_paths"][j.ORIGINAL_CLIP],str(mp.DEFAULTS["clip"]))
        args=dict(mode="ref2v",width=640,height=384,prompt="test",steps=6,seed=42,seconds=1,
                  sampler_name="euler",refs=dict(images=["A"],videos=[],audios=[]),lora_name=j.PIKA)
        for key,path in ((j.CLIP,mp.images.H3_HERETIC),(j.ORIGINAL_CLIP,mp.DEFAULTS["clip"])):
            with patch.object(j,"media",side_effect=str):
                spec=j.resolve(dict(model=j.REF,params=dict(args,clip_name=key)))
            self.assertEqual(spec["backend"],"metal")
            self.assertEqual(spec["clip"],str(path.resolve()))


if __name__=="__main__":
    unittest.main()
