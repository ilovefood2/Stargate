import copy,hashlib,json,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch

import video_models as v
import video_worker as worker
import pipeline as g
import colab_workbench as wb
import cloud, ssh_node, ssh_runner, jobs, cuda_worker, model_paths

class VideoModels(unittest.TestCase):
    licensed=dict(license_region_confirmed=True,license_use_confirmed=True,
                  license_use="license_permitted",license_user_region="CA",license_node_region="CA")
    research=dict(license_use_confirmed=True,license_use="academic_research")
    def request(self,model="wan21",**kw):
        return dict(model=model,params=dict(mode="diffusers_video",prompt="synthetic cloud",resolution="480",
                   portrait=False,seconds=3,steps=20,seed=42,quality="native",**kw))

    def test_pinned_manifests(self):
        self.assertEqual(set(v.MODELS),{"wan21","ltx","hunyuan","wan_vace_14b","wan22_ti2v_5b","ltx25_distilled_22b"})
        for key,row in v.MODELS.items():
            w=v.weights(key)["video_diffusers"]
            self.assertEqual(w["revision"],row["revision"])
            self.assertTrue(w["exact_files"])
            self.assertEqual(len(w["files"]),len(row["files"]))
            self.assertEqual(w["size"],sum(a for a,b in row["files"].values()))
            for entry,(size,sha) in row["files"].items():
                self.assertEqual(len(sha),64)
                self.assertGreater(size,0)
                self.assertFalse(Path(entry).is_absolute())
                self.assertNotIn("..",Path(entry).parts)

    def test_integrity_marker_invalidated(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"weights").write_bytes(b"synthetic")
            fixture={"files":{"weights":[9,hashlib.sha256(b"synthetic").hexdigest()]},"revision":"0"*40}
            with patch.dict(v.MODELS,{"fixture":fixture}):
                self.assertEqual(v.snapshot_state("fixture",p),(9,False))
                self.assertEqual(v.verify_snapshot("fixture",p),9)
                self.assertEqual(v.snapshot_state("fixture",p),(9,True))
                (p/"weights").write_bytes(b"modified!")
                self.assertEqual(v.snapshot_state("fixture",p),(9,False))
                with self.assertRaises(ValueError):v.verify_snapshot("fixture",p)

    def test_local_resolution_and_ltx_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);image=p/"image.png";image.write_bytes(b"synthetic")
            with patch.object(v,"local_status",return_value={"wan21":{"ready":True},"ltx":{"ready":True}}),patch.object(v,"folder",return_value=p):
                wan=v.resolve(self.request(),lambda x:image)
                self.assertEqual((wan["backend"],wan["width"],wan["height"],wan["fps"],wan["frames"]),("video_mps",832,480,16,49))
                b=self.request("ltx",image_path="0"*32+".png",**self.research)
                b["params"].update(portrait=True)
                ltx=v.resolve(b,lambda x:image)
                self.assertEqual((ltx["width"],ltx["height"],ltx["fps"],ltx["frames"]),(480,832,24,73))
                self.assertEqual(ltx["images"],[str(image)])
                for b in [self.request("hunyuan",**self.licensed),self.request("wan21",image_path="0"*32+".png")]:
                    with self.assertRaises(ValueError):v.resolve(b,lambda x:image)
                longer=self.request();longer["params"]["seconds"]=4
                self.assertEqual(v.resolve(longer,str)["seconds"],4)
                for field,value in [("seconds",6),("resolution","720"),("steps",61),("lora_name","unsupported")]:
                    b=self.request();b["params"][field]=value
                    with self.assertRaises(ValueError):v.resolve(b,lambda x:image)

    def test_cloud_requires_exact_card_and_territory(self):
        cfg=dict(provider="hyperstack",gpu="A100",index=0,node_id="synthetic",minutes=30,rate=1.0,cache=True,profile="workbench")
        card=dict(uuid="synthetic",gpu="A100",total=81920)
        with patch.object(ssh_node,"lookup",return_value={"uuid":"synthetic","target":{"address":"127.0.0.1","port":22}}),patch.object(ssh_node,"saved",return_value={"cards":[card]}):
            with self.assertRaises(ValueError):v.resolve(self.request("hunyuan"),str,cfg)
            s=v.resolve(self.request("hunyuan",**self.licensed),str,cfg)
            self.assertEqual(s["backend"],"cloud")
            self.assertEqual(s["fps"],24)
            self.assertEqual(s["cloud"]["gpu"],"A100")
            self.assertEqual(ssh_node.storage_kind(s),"workspace")
            self.assertEqual(v.review(s)["download"],round(v.total(v.MODELS["hunyuan"])/1e9,2))
            card["total"]=40960
            with self.assertRaises(ValueError):v.resolve(self.request("hunyuan",**self.licensed),str,cfg)
            with self.assertRaises(ValueError):v.resolve(self.request(),str,dict(cfg,provider="colab"))
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);packet=wb.Packet(s,p,wb.stamp(s));packet.parts.append(v.part(s,packet))
                packet.write()
                with zipfile.ZipFile(p/"input.zip") as z:
                    job=json.loads(z.read("job.json"))
                    self.assertTrue(job["video_diffusers"])
                    self.assertIn("video_worker.py",z.namelist())
                    self.assertEqual(worker.validate(job["parts"][0]),"hunyuan")
                    self.assertIn("video_diffusers",job["weights"])
                    self.assertNotIn("license_region_confirmed",str(job))
                    self.assertNotIn("license_user_region",str(job))
                    self.assertNotIn("license_node_region",str(job))
                    self.assertEqual(job["model_license"],v.LICENSE_SCOPE["hunyuan"])
                    worker.validate_license_packet(job,"hunyuan")
                opts=json.loads((p/"options.json").read_text())
                self.assertEqual(opts["storage"],"workspace")
                self.assertGreater(sum(x["size"] for x in opts["capacity"]),0)

    def test_wan22_hd_cloud_first_frame_and_manifest(self):
        row=v.MODELS[v.WAN22]
        self.assertEqual((row["revision"],v.total(row),len(row["files"]),row["fps"],row["local"]),
                         ("b8fff7315c768468a5333511427288870b2e9635",34201418400,20,24,True))
        cfg=dict(provider="hyperstack",gpu="A6000",index=0,node_id="fixture",minutes=90,rate=2.0,cache=True,profile="workbench")
        card=dict(uuid="fixture",gpu="A6000",total=46068)
        with tempfile.TemporaryDirectory() as t,patch.object(ssh_node,"lookup",return_value={"uuid":"fixture","target":{"address":"127.0.0.1","port":22}}),patch.object(ssh_node,"saved",return_value={"cards":[card]}):
            root=Path(t);image=root/"synthetic.png"
            g.ff("-f","lavfi","-i","color=blue:s=256x256","-frames:v","1",image)
            def body(with_image=True,quality="720"):
                b=self.request(v.WAN22)
                b["params"].update(resolution="720",quality=quality,seconds=2,steps=30)
                if with_image:b["params"]["image_path"]="a"*32+".png"
                return b
            with self.assertRaises(ValueError):v.resolve(body(),lambda _:image)
            spec=v.resolve(body(),lambda _:image,cfg)
            self.assertEqual((spec["width"],spec["height"],spec["frames"],spec["fps"],spec["output_width"],spec["output_height"]),(1280,736,49,24,1280,720))
            self.assertEqual(spec["images"],[str(image)])
            self.assertIn("crop only",str(v.review(spec)))
            native=v.resolve(body(False,"native"),lambda _:image,cfg)
            self.assertEqual((native["output_width"],native["output_height"],native["images"]),(1280,736,[]))
            packet=wb.Packet(spec,root,wb.stamp(spec));packet.parts.append(v.part(spec,packet));packet.write()
            with zipfile.ZipFile(root/"input.zip") as z:
                job=json.loads(z.read("job.json"));part=job["parts"][0]
                self.assertEqual(worker.validate(part),v.WAN22)
                self.assertEqual(part["image"],"input0.png")
                worker.validate_license_packet(job,v.WAN22)
                bad=copy.deepcopy(job);bad["weights"]["video_diffusers"]["revision"]="0"*40
                with self.assertRaises(ValueError):worker.validate_license_packet(bad,v.WAN22)
                bad=copy.deepcopy(job);bad["weights"]["video_diffusers"]["files"]["model_index.json"]="0"*64
                with self.assertRaises(ValueError):worker.validate_license_packet(bad,v.WAN22)
                with self.assertRaises(ValueError):worker.validate(dict(part,height=704))
            # Actual Diffusers class selection without loading a model.
            import sys,types
            mock=types.SimpleNamespace(WanPipeline=object(),WanImageToVideoPipeline=object())
            with patch.dict(sys.modules,{"diffusers":mock}):
                self.assertIs(worker.pipeline_class(v.WAN22,True),mock.WanImageToVideoPipeline)
                self.assertIs(worker.pipeline_class(v.WAN22,False),mock.WanPipeline)
            card["total"]=16000
            with self.assertRaises(ValueError):v.resolve(body(),lambda _:image,cfg)
    def test_wan22_crop_is_native_no_upscale(self):
        class Packet:
            def __init__(self,s,tmp,expected):self.parts=[];self.outputs=[]
            def asset(self,*_):return "input0.png"
            def finish(self):
                g.ff("-f","lavfi","-i","color=blue:s=1280x736:r=24","-frames:v","49","-pix_fmt","yuv420p","-c:v","libx264",self.outputs[0])
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            spec=dict(mode="diffusers_video",family=v.WAN22,width=1280,height=736,frames=49,fps=24,seconds=2,
                prompt="Synthetic blue",steps=30,seed=42,images=[],videos=[],sounds=[],quality="720",
                output_width=1280,output_height=720,cloud={"provider":"hyperstack"})
            with patch.object(wb,"Packet",Packet),patch.object(wb,"stamp",return_value="exact"):
                v.render(spec,root,"exact")
            native,_,_=g.probe(root/"native.mp4");out,seconds,sound=g.probe(root/"video.mp4")
            self.assertEqual((native["width"],native["height"],out["width"],out["height"]), (1280,736,1280,720))
            self.assertEqual((int(out["nb_frames"]),seconds,sound),(48,2.0,False))
    def test_acknowledgement_cannot_be_only_boolean_or_unknown_region(self):
        for key in ("sulphur","hunyuan"):
            with self.assertRaises(ValueError):v.license_scope({"license_region_confirmed":True},key,True)
            for region in ("DE","GB","KR","XX",""):
                for field in ("license_user_region","license_node_region"):
                    with self.assertRaises(ValueError):v.license_scope(dict(self.licensed,**{field:region}),key,True)
            self.assertEqual(v.license_scope(self.licensed,key,True),v.LICENSE_SCOPE[key])
        for field in ("license_user_region","license_node_region"):
            with self.assertRaises(ValueError):v.license_scope(dict(self.licensed,**{field:"US"}),"sulphur",True)
        self.assertEqual(v.license_scope(dict(self.licensed,license_user_region="US"),"hunyuan",True),v.LICENSE_SCOPE["hunyuan"])
        self.assertEqual(v.license_scope(dict(self.licensed,license_node_region=""),"sulphur",False),v.LICENSE_SCOPE["sulphur"])
        with self.assertRaises(ValueError):v.license_scope(dict(self.licensed,license_use="commercial"),"ltx",True)
        with self.assertRaises(ValueError):v.license_scope({},"ltx",False)
        self.assertEqual(v.license_scope(self.research,"ltx",True),v.LICENSE_SCOPE["ltx"])

    def test_remote_requires_model_specific_scope_before_fetch(self):
        for key in ("ltx","hunyuan"):
            job={"weights":v.weights(key)}
            with self.assertRaises(ValueError):worker.validate_license_packet(job,key)
            job["model_license"]=v.LICENSE_SCOPE[key];worker.validate_license_packet(job,key)
            with self.assertRaises(ValueError):worker.validate_license_packet(job,"wan21")
        job=dict(weights={"base":v.SULPHUR_REMOTE})
        with self.assertRaises(ValueError):cuda_worker.validate_model_license(job)
        job["model_license"]=v.LICENSE_SCOPE["sulphur"];cuda_worker.validate_model_license(job)

    def test_known_sulphur_weights_cannot_use_generic_picker(self):
        from types import SimpleNamespace
        # A test path shaped as a known checkpoint. No model bytes, hashing or GPU.
        with patch.object(jobs,"catalog",return_value=({jobs.FL:Path("/synthetic/checkpoint.gguf")},{},{},{})),patch.object(v,"known_sulphur",return_value=True),patch.object(model_paths,"read",return_value={}):
            with self.assertRaisesRegex(ValueError,"Sulphur-3"):
                jobs.resolve(dict(model=jobs.FL,params=dict(mode="t2v",prompt="synthetic",seed=42,width=832,height=480,seconds=2)))
        spec=dict(mode="t2v",model="/synthetic/derivative.safetensors")
        with patch.object(wb,"source_for",return_value=v.SULPHUR_REMOTE):
            with self.assertRaisesRegex(ValueError,"Sulphur-3"):wb.models(spec)

    def test_licenses_served_from_local_exact_files(self):
        import webui
        for name,filename in webui.MODEL_LICENSE_FILES.items():
            self.assertEqual(webui.page(name),(Path(webui.__file__).parent/"model_notices"/filename).read_bytes())
        with self.assertRaises(FileNotFoundError):webui.page("../model_notices/NOTICE")

    def test_worker_frame_contract(self):
        part=dict(mode="diffusers_video",family="ltx",width=832,height=480,seconds=3,steps=20,seed=42,frames=73,fps=24,prompt="sample",image="input0.png")
        self.assertEqual(worker.validate(part),"ltx")
        for k,x in (("frames",72),("image","../user.png"),("width",888),("steps",61)):
            with self.assertRaises(ValueError):worker.validate(dict(part,**{k:x}))

if __name__=="__main__": unittest.main()
