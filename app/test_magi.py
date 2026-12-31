"""Offline, synthetic-only coverage for reviewed jobs and joined-shot boundaries."""
from pathlib import Path
from unittest.mock import patch
import hashlib,io,json,shutil,tempfile,unittest,zipfile
import cloud,jobs,magi,magi_fetch,finishing,model_paths as mp,colab_workbench as wb,pipeline as g

def body(**params):
    values=dict(mode="magi2",magi_mode="t2v",prompt="Paper windmill",fps=25,seconds=1,steps=6,
                resolution=352,aspect="16:9",magi_lora=1.0,seed=42)
    values.update(params)
    return dict(params=values,model=magi.ID)

CFG=dict(provider="hyperstack",gpu="H100",minutes=45,profile="workbench",index=0,rate=0,cache=True)

class Magi(unittest.TestCase):
    def test_download_only_during_authorized_render(self):
        import ssh_runner as ssh,sys
        from types import SimpleNamespace
        q=dict(body(),cloud=dict(CFG))
        # Review and discard remain local.
        with patch.object(ssh,"launch") as launch,patch.object(magi_fetch,"install") as fetch:
            ticket=cloud.prepare(q,jobs.media)["ticket"]
            cloud.PENDING.pop(ticket)
            with self.assertRaises(ValueError):cloud.consume(ticket)
            launch.assert_not_called()
            fetch.assert_not_called()
        ticket=cloud.prepare(q,jobs.media)["ticket"]
        confirmed,_=cloud.consume(ticket)
        s=jobs.resolve(confirmed)
        packet=wb.Packet(s,self.tmp,confirmed["_photos"])
        packet.parts.append(dict(mode="t2v"));packet.write()
        raw=(self.tmp/"input.zip").read_bytes()
        work=self.tmp/"work";work.mkdir()
        req=dict(size=len(raw),digest=hashlib.sha256(raw).hexdigest(),gpu="H100",cache=True)
        with patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(raw))):
            job=ssh.receive_job(req,work)
        store=self.tmp/"store";store.mkdir(mode=0o700)
        runtime=store/"stargate-magi2";runtime.mkdir(mode=0o700)
        (runtime/"env/bin").mkdir(parents=True)
        (runtime/"env/bin/python").touch();(runtime/"requirements-installed.txt").touch()
        card=dict(driver=570,uuid="stub")
        for cache in (False,True):
            calls=[]
            def launch(cmd,cwd,env,abort,phase):
                calls.append(phase)
                if phase=="magi_fetch":
                    path=Path(cmd[-1]);self.assertTrue(path.is_relative_to(store))
                    (path/"verified-files.json").write_text("[]")
                elif phase=="inference":
                    self.assertEqual(env["HF_HUB_OFFLINE"],"1")
                    self.assertTrue((Path(env["SG_MAGI_MODELS"])/"verified-files.json").exists())
            with patch.object(ssh,"magi_storage",return_value=store),patch.object(ssh,"launch",side_effect=launch),patch.object(ssh,"monitor"):
                ssh.render(dict(req,cache=cache),job,work,store,card)
            self.assertEqual(calls,["magi_fetch","inference"])
            self.assertEqual((store/"models/MAGI-2/verified-files.json").exists(),cache)
            self.assertFalse(list(store.glob("magi-job-*")))

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp=Path(temp.name).resolve()
        for change in (patch.multiple(jobs,UPLOADS=self.tmp,HISTORY=self.tmp,MODELS=self.tmp,WEIGHTS=self.tmp),
                       patch.object(g,"RUNTIME",self.tmp),patch.dict(mp.DEFAULTS,{k:self.tmp/k for k in mp.DEFAULTS if k!="image"}),
                       patch.object(mp,"read",return_value={}),patch.object(cloud,"PENDING",{}),
                       patch.object(cloud.ssh_node,"lookup",return_value={"target":{"address":"test.invalid","port":22}}),
                       patch.object(cloud.ssh_node,"options",return_value=CFG)):
            change.start()
            self.addCleanup(change.stop)
    def test_contract(self):
        s=magi.resolve(body(magi_second=True,resolution=720),jobs.media,CFG)
        self.assertEqual((s["width"],s["height"],s["frames"]),(1920,1088,25))
        for q in (body(steps=16),body(magi_mode="ref2v"),body(prompt="@Image1"),body(seconds=16),body(magi_second=1),body(guides=[])):
            with self.assertRaises(ValueError):magi.resolve(q,jobs.media,CFG)
        for provider in ("colab","deepinfra","runpod"):
            with self.assertRaises(ValueError):cloud.resolve(dict(body(),cloud=dict(provider=provider)),jobs.media)
        for row in json.loads(Path(magi.__file__).with_name("magi_files.json").read_text()):
            self.assertTrue(magi_fetch.location(self.tmp,row["file"]).is_relative_to(self.tmp))
    def test_review_normalization(self):
        q=dict(body(),cloud=dict(CFG))
        review=cloud.prepare(q,jobs.media)
        self.assertEqual(review["download"],157.64)
        self.assertEqual(review["weights"]["base"],"MAGI-2 · QTIP 2bit")
        s=jobs.resolve(q)
        self.assertEqual(q["_photos"],wb.stamp(s))
        packet=wb.Packet(s,self.tmp,q["_photos"])
        packet.parts.append(dict(mode="t2v"))
        packet.write()
        with zipfile.ZipFile(self.tmp/"input.zip") as z:
            self.assertTrue(json.loads(z.read("job.json"))["magi2"])
            self.assertSetEqual(set(z.namelist()),{"job.json","worker.py","magi_fetch.py","magi_install.sh","magi_files.json"})
            self.assertNotIn(str(self.tmp),z.read("job.json").decode())
    def test_resume_and_reuse(self):
        data=b"synthetic weight"
        row=dict(file="qtip_2bit_sharded/demo.safetensors",size=len(data),repo="local/test",revision="mock",sha256=hashlib.sha256(data).hexdigest())
        final=magi_fetch.location(self.tmp,row["file"])
        final.parent.mkdir(parents=True)
        final.with_suffix(".safetensors.part").write_bytes(data[:3])
        def read(req,timeout):
            self.assertEqual(req.headers["Range"],"bytes=3-")
            f=io.BytesIO(data[3:]);f.status=206;f.headers={"Content-Range":"bytes 3-15/16"}
            return f
        magi_fetch.fetch(self.tmp,row,read)
        self.assertEqual(final.read_bytes(),data)
        magi_fetch.fetch(self.tmp,row,lambda *args,**kwargs:self.fail("unnecessary download"))
    def sample(self):
        clip=self.tmp/("a"*32+".mp4")
        g.ff("-f","lavfi","-i","testsrc2=size=320x192:rate=25","-f","lavfi","-i","sine=frequency=440:sample_rate=48000",
             "-t","3","-c:v","libx264","-c:a","aac",clip)
        return clip
    def test_materials(self):
        file=self.sample()
        q=body(magi_mode="ref2v",prompt="<Video 1>",refs=dict(videos=[file.name]),video_audio=True)
        s=magi.resolve(q,jobs.media,CFG)
        self.assertEqual(s["prompt"],"@Video1")
        b=wb.Packet(s,self.tmp,None)
        for kind,expected in [("movie",False),("movie_audio",True),("sound",True)]:
            self.assertEqual(g.probe(self.tmp/b.asset(file,kind))[2],expected)
    def test_refine(self):
        clip=self.sample()
        folder=self.tmp/"20261229-110223-1234abcd";folder.mkdir()
        clip.rename(folder/"video.mp4")
        (folder/"job.json").write_text(json.dumps(dict(mode="magi2",model=magi.ID)))
        p=dict(mode="t2v",magi_refine_source=folder.name+".mp4",magi_denoise=.18,magi_target=720,prompt="test",steps=4)
        q=dict(params=p,model=jobs.FL_INT8,cloud=CFG)
        with self.assertRaises(ValueError):jobs.resolve(dict(params=p,model=jobs.FL_INT8))
        review=cloud.prepare(q,jobs.media)
        self.assertTrue(any("Silent" in x for x in review["uploads"]))
        s=jobs.resolve(q)
        self.assertEqual(q["_photos"],wb.stamp(s))
        b=wb.Packet(s,self.tmp,q["_photos"])
        b(s,self.tmp,self.tmp)
        part=b.parts[0]
        v,_,a=g.probe(self.tmp/part["magi_input"])
        self.assertFalse(a)
        self.assertEqual(int(v["nb_frames"]),part["frames"])
        self.assertEqual(part["magi_refine"],.18)
        p["magi_denoise"]=.9
        with self.assertRaises(ValueError):jobs.resolve(q)
    def test_carry_only(self):
        src=self.sample()
        out=self.tmp/"native.mp4"
        shutil.copyfile(src,out)
        spec=dict(finish_op="extend",extend_only=True,seconds=1,source_duration=3,
                  source_movie=str(src),overlap=39,frames=73,width=320,height=192)
        finishing.complete(spec,self.tmp,self.tmp)
        v,d,a=g.probe(out)
        self.assertEqual(int(v["nb_frames"]),24)
        self.assertAlmostEqual(d,1,delta=.03)
        self.assertTrue(a)
    def test_h3_guides_and_continuation(self):
        png="3"*32+".png"
        clip=self.sample()
        g.ff("-i",clip,"-frames:v","1",self.tmp/png)
        p=dict(mode="ref2v",prompt="Move",width=1920,height=1088,steps=6,sampler_name="euler",seed=123,seconds=3,
               refs=dict(images=[png],videos=[],audios=[]),guides=[dict(frame=n,path=png) for n in (0,24,71)])
        s=wb.resolve(dict(params=p,model=jobs.REF),CFG)
        self.assertEqual([z["frame"] for z in s["guides"]],[0,24,71])
        folder=self.tmp/"20261229-110223-1234abcd";folder.mkdir()
        g.ff("-i",clip,"-vf","scale=320:180","-c:a","copy",folder/"video.mp4")
        p.pop("guides")
        p.update(finish_op="extend",finish_source=folder.name+".mp4",extend_only=True,overlap=39)
        s=wb.resolve(dict(params=p,model=jobs.REF),CFG)
        self.assertTrue(s["extend_only"])
        self.assertEqual(s["width"],1920)
        self.assertEqual(s["overlap"],39)
