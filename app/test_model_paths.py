"""Run from the project root on macOS. Uses headers and temporary paths only."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import duration
import image_models as im
import jobs as j
import model_paths as mp
import studio_server as server
from webui import page


requires_project = unittest.skipUnless(
    all(p.exists() for p in mp.DEFAULTS.values()) and (j.ROOT/"Stargate.app/Contents/MacOS/StargateRender").is_file(),
    "requires the installed local model family",
)


class ModelSettings(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work=Path(scratch.name).resolve()
        self.real=dict(mp.DEFAULTS)
        # Stand in for a second project whose weights are stored elsewhere.
        detached={k:self.work/"other"/k/p.name for k,p in self.real.items()}
        self.apply(patch.dict(mp.DEFAULTS,detached))
        self.apply(patch.object(mp,"CONFIG",self.work/"paths.json"))
        self.apply(patch.object(mp,"RT",self.work))
        self.apply(patch.object(j.g,"BIN",j.ROOT/"Stargate.app/Contents/MacOS/StargateRender"))
        self.paths={k:str(p) for k,p in self.real.items()}

    def apply(self,patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_seed_mlx_null_metadata_still_checks_tensor_offsets(self):
        config,*weights=mp.VR_FOLDERS["seedvr2"]
        (self.work/config).write_text("{}")
        header=json.dumps({"__metadata__":None,"t":{"dtype":"F16","shape":[1],"data_offsets":[0,2]}}).encode()
        data=len(header).to_bytes(8,"little")+header+b"00"
        for name in weights:(self.work/name).write_bytes(data)
        self.assertGreater(mp.vr_folder("seedvr2",self.work,True),0)
        with self.assertRaises(ValueError):mp.safe_header(self.work/weights[0])
        (self.work/weights[0]).write_bytes(data[:-1])
        with self.assertRaises(ValueError):mp.vr_folder("seedvr2",self.work,True)

    def job(self, mode, sampler="euler"):
        ref=mode in ("viggle","ref2v")
        variant="ref2va" if ref else "fl2va"
        model=next(m for m in j.catalog_ui()["models"] if m["preferred"] and m["variant"]==variant)
        params=dict(mode=mode,prompt="Test",seed=1,sampler_name=sampler,steps=8,seconds=1,
                    width=640,height=384,short_edge=480,ref_images=["a"],source_video="b",
                    image_path="a",last_image_path="b",refs=dict(images=["a"],videos=[],audios=[]))
        if not ref:params["lora_name"]=mp.T8
        with patch.object(j,"media",side_effect=lambda x:x):
            return j.resolve(dict(model=model["name"],params=params))

    @requires_project
    def test_config_and_backends(self):
        cfg=mp.save(self.paths)
        self.assertEqual(mp.read(),cfg)
        self.assertEqual(len(cfg),len(self.real))
        for mode in ("t2v","i2v","flf2v","ref2v"):
            variant="Ref2VA" if mode=="ref2v" else "FL2VA"
            spec=self.job(mode)
            self.assertEqual(spec["backend"],"metal")
            base=self.work/mode
            base.mkdir()
            with patch.object(j.g,"run") as run:
                j.metal(spec,self.work,base)
            command,env=run.call_args.args
            self.assertEqual(command[2],base)
            if variant=="FL2VA":self.assertEqual(env["STARGATE_RENDER_LORA"],self.paths["turbo8"])
            for key,folder in ((variant.lower(),"transformer"),("video","video_vae/source"),
                               ("audio","audio_vae"),("clip","text_encoder")):
                links=list((base/variant/folder).glob("model.*"))
                self.assertEqual([v.resolve() for v in links],[self.real[key]])
            alt=self.job(mode,"heun")
            self.assertEqual(alt["backend"],"mps")
            self.assertEqual(alt["model"],self.paths[variant.lower()])
            self.assertEqual(alt["clip"],self.paths["clip"])
            self.assertEqual(alt["vae"],self.paths["video"])
            self.assertEqual(alt["audio_vae"],self.paths["audio"])
        # Relocated weights can be symlinks to a mounted data volume.
        self.assertTrue(Path(self.job("viggle")["viggle"]).samefile(self.real["viggle"]))
        with patch.object(j,"video_file",return_value="source"):
            up=j.resolve(dict(params=dict(mode="viggle_2x",source_video="video")))
            self.assertTrue(Path(up["relay"]).samefile(self.real["relay"]))
            self.assertTrue(Path(up["decoder"]).samefile(self.real["decoder"]))
        mp.save({k:str(v) for k,v in mp.DEFAULTS.items()})
        self.assertEqual(mp.read(),{})

    @requires_project
    def test_errors_do_not_overwrite(self):
        good=mp.save(self.paths)
        for key,bad in (("clip","fl2va"),("fl2va","clip"),("fl2va","ref2va"),
                        ("ref2va","fl2va"),("video","audio"),("relay","decoder"),
                        ("turbo4","turbo8"),("viggle","turbo4")):
            with self.assertRaisesRegex(ValueError,key):
                mp.save(dict(self.paths,**{key:self.paths[bad]}))
            self.assertEqual(mp.read(),good)
        for bad in ("not-absolute.gguf","/missing-disk/file.gguf","/tmp/not-a-model.txt"):
            with self.assertRaises(ValueError):mp.save(dict(self.paths,fl2va=bad))
            self.assertEqual(mp.read(),good)
        with patch.object(server,"running",{"job":True}):
            from io import BytesIO
            from email.message import Message
            from types import SimpleNamespace
            raw=json.dumps({"paths":self.paths}).encode()
            headers=Message()
            headers["Content-Type"]="application/json"
            headers["Content-Length"]=str(len(raw))
            req=SimpleNamespace(command="POST",headers=headers,rfile=BytesIO(raw))
            with self.assertRaisesRegex(ValueError,"排队"):
                server.Handler.api(req,"model-paths",{})

    @requires_project
    def test_disconnected_volume(self):
        cfg=mp.save(self.paths)
        cfg["fl2va"]["path"]=str(self.work/"外置 硬盘"/"FL2VA.gguf")
        mp.CONFIG.write_text(json.dumps(dict(version=1,slots=cfg)))
        model=next(m for m in j.catalog_ui()["models"] if m["variant"]=="fl2va" and m["preferred"])
        self.assertFalse(model["available"])
        with self.assertRaisesRegex(ValueError,"文件不可用"):self.job("t2v")
        self.assertEqual(self.job("ref2v","heun")["model"],self.paths["ref2va"])

    @unittest.skipUnless(im.HERETIC.is_dir() and im.H3_HERETIC.is_file(),"requires local Heretic weights")
    @requires_project
    def test_heretic_models_are_independent(self):
        both=dict(self.paths,clip=str(im.H3_HERETIC),image=str(im.HERETIC))
        cfg=mp.save(both)
        self.assertEqual(self.job("ref2v")["clip"],both["clip"])
        self.assertEqual(self.job("i2v","heun")["clip"],both["clip"])
        params=dict(mode="image",seed=42,width=256,height=256,steps=6,prompt="a teapot")
        spec=j.resolve(dict(params=params))
        self.assertEqual((spec["backend"],spec["bits"],spec["model"]),("mlx",4,both["image"]))
        command=im.command(spec,self.work/"prompt.txt",self.work/"out.png")
        self.assertNotIn("--quantize",command)
        self.assertNotIn("--image-paths",command)
        with patch.object(j,"media",return_value=str(self.work/"photo.jpg")):
            edit=j.resolve(dict(params=dict(params,source="a"*32+".jpg")))
            self.assertEqual(im.command(edit,"in","out")[-2:],["--image-paths",str(self.work/"photo.jpg")])
        for key,other in (("clip","image"),("image","clip")):
            with self.assertRaises(ValueError):mp.save(dict(both,**{key:both[other]}))
            self.assertEqual(mp.read(),cfg)
        with self.assertRaises(ValueError):im.image_file("../image.png")
        with self.assertRaises(ValueError):j.resolve(dict(params=dict(params,source="../photo.jpg")))
        mp.save(dict(self.paths,image=both["image"]))
        self.assertEqual(self.job("ref2v")["clip"],self.paths["clip"])
        self.assertEqual(j.resolve(dict(params=params))["model"],both["image"])

    @requires_project
    @unittest.skipUnless(im.H3_HERETIC.is_file() and im.ENTRY.is_file(),"requires local video encoder and mflux")
    def test_original_qwen_with_video_heretic(self):
        cfg=mp.save(dict(self.paths,clip=str(im.H3_HERETIC)))
        self.assertEqual(mp.describe(cfg)["image"]["path"],str(im.STOCK))
        params=dict(mode="image",seed=42,width=256,height=256,steps=25,prompt="blue teapot",source="a"*32+".png")
        with patch.object(j,"media",return_value=str(self.work/"test.png")):
            spec=j.resolve(dict(params=params))
        command=im.command(spec,"prompt","out")
        self.assertEqual(command[2].name,"mflux-generate-qwen-2.1-edit")
        self.assertEqual(command[command.index("--model")+1],str(im.STOCK))
        self.assertEqual(command[command.index("--image-paths")+1],str(self.work/"test.png"))
        self.assertEqual(command[command.index("--quantize")+1],"4")
        self.assertEqual(self.job("ref2v")["clip"],str(im.H3_HERETIC))

    def test_auto_timing(self):
        def plan(text,**kw):
            return duration.plan(dict(dict(mode="t2v",prompt=text),**kw),j.media)
        with patch.object(duration,"classify",return_value=2) as classify:
            for text,seconds in [("总时长 8 秒，停留 2 秒",8),("生成一段十二秒的视频",12),("A 6-second video",6),
                             ("0-2秒，2–6.5秒",6.5),("00:00-00:04, 00:04-00:09",9),
                             ("时长 30 秒",15),("时长 0.5 秒",1)]:
                self.assertEqual(plan(text)["seconds"],seconds)
            refs=dict(videos=[dict(video="a",audio="b")],audios=["c"])
            with patch.object(duration,"probe",side_effect=[({},2,False),({},4,True),({},3,True)]), \
                 patch.object(j,"media",side_effect=lambda name:name):
                self.assertEqual(plan("match the clip",mode="ref2v",refs=refs)["seconds"],4)
                self.assertEqual(plan("总时长 8 秒",mode="ref2v",refs=refs)["seconds"],8)
            classify.assert_not_called()
            self.assertEqual(plan("眨眼一下")["seconds"],2)
            self.assertGreater(plan('他说：“我们现在一起出发，看看今天的天气怎么样。”')["seconds"],2)
            classify.return_value=None
            self.assertEqual(plan("起身，然后走到窗前")["source"],"rules")
        with self.assertRaises(ValueError):plan("  ")
        with self.assertRaises(ValueError):plan("a",mode="ref2v",refs={"audios":["../secrets"]})

    @requires_project
    def test_auto_submit_restore(self):
        import queue
        self.apply(patch.dict(mp.DEFAULTS,self.real))
        params=dict(mode="t2v",seed=13,width=672,height=384,steps=4,prompt="leaves",
                    seconds=None,duration_mode="auto",sampler_name="euler")
        # Isolate history and queue. No subprocess or render in this test.
        self.apply(patch.object(server,"HISTORY",self.work))
        self.apply(patch.object(server,"tasks",{}))
        pending=self.apply(patch.object(server,"waiting",queue.Queue()))
        classify=self.apply(patch.object(duration,"classify",return_value=8))
        res=server.submit(dict(model=j.FL,params=params.copy()))
        key,body=pending.get_nowait()
        self.assertEqual(res["duration_plan"]["seconds"],8)
        self.assertEqual(j.resolve(body)["frames"],192)
        record=json.loads((self.work/key/"job.json").read_text())
        self.assertEqual((record["seconds"],record["length"]),(8,192))
        self.assertEqual(record["duration_plan"]["source"],"qwen3")
        for i,meta in enumerate([dict(mode="image"),dict(mode="t2v",diagnostic=True)],1):
            newer=self.work/("99991231-235959-%08x"%i)
            newer.mkdir()
            (newer/"job.json").write_text(json.dumps(meta))
        self.assertEqual(server.latest_video()["seconds"],8)
        explicit=dict(params,seconds=5.2,length=141,duration_mode="manual")
        server.submit(dict(model=j.FL,params=explicit))
        self.assertEqual(pending.get_nowait()[1]["params"]["seconds"],5.2)
        classify.assert_called_once_with("leaves")

    @unittest.skipUnless((mp.WEIGHTS/j.FL_INT8).exists() and (mp.WEIGHTS/j.REF_TURBO).exists(),
                         "requires local INT8 and Ref2V Turbo files")
    @requires_project
    def test_extra_models(self):
        self.apply(patch.dict(mp.DEFAULTS,self.real))
        common=dict(steps=4,sampler_name="euler",width=320,height=192,seconds=1,
                    prompt="moving shapes",seed=42)
        with patch.object(j, "media", side_effect=lambda x:x):
            for mode,model,adapter in [("t2v",j.FL_INT8,mp.T4),("ref2v",j.REF,j.REF_TURBO)]:
                data=dict(model=model,params=dict(common,mode=mode,lora_name=adapter,
                          refs=dict(images=["a"],videos=[],audios=[])))
                spec=j.resolve(data)
                self.assertEqual(spec["backend"],"metal")
                self.assertEqual(Path(spec["lora"]).name,adapter)
                if mode=="t2v":self.assertEqual(Path(spec["model"]).name,j.FL_INT8)
                if mode=="ref2v":
                    data["params"]["steps"]=20
                    with self.assertRaises(ValueError):j.resolve(data)

    def test_ui(self):
        html=page("index.html").decode()
        js=page("app.js").decode()
        self.assertIn('id="modelPathsButton"',html)
        self.assertIn("function selectModelForMode",js)
        self.assertIn("window.showModelPaths",js)
        self.assertIn('id="imageStudioButton"',html)
        self.assertEqual(html.count('id="taskLogButton"'),1)
        self.assertIn('$("taskLogButton").onclick = showTaskLog',js)
        self.assertNotIn('id="logSection"',html)
        self.assertNotIn('/api/logs',js)
        self.assertIn('id="imageTaskLog"',js)
        self.assertLess(js.index('document.body.appendChild(imageStudio)'),js.index('$("imageTaskLog").onclick'))
        self.assertIn('postMessage("taskLog")',js)
        self.assertIn('value="auto">自动',html)
        for label in ("window.reopenVideo","restoreVideoMedia(e)","restoreTiming(e)","/api/duration",'duration_mode: n === null ? "auto" : "manual"'):
            self.assertIn(label,js)
        self.assertEqual(js.count("function loadModels("),1)
        self.assertIn('.hist-card:hover .hist-trash',page('style.css').decode())
        subprocess.run(["node","--no-warnings","--check"],input=js,text=True,check=True)


if __name__=="__main__":unittest.main(verbosity=2)
