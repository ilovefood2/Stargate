"""Isolated regression tests for the local library, queue and Ref2VA downloads."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jobs
import materials
import optional_weights as weights
import pipeline
import studio_server as server


class LocalFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.uploads = self.root/"uploads"
        self.uploads.mkdir()
        self.library = materials.Library(self.uploads)

    def test_existing_uploads_and_duplicate_import(self):
        for i in ("a", "b"):
            (self.uploads/(i*32+".png")).write_bytes(b"image")
        (self.uploads/("c"*32+".png")).symlink_to(self.uploads/("a"*32+".png"))
        (self.uploads/"unrelated.txt").write_text("not an upload")
        before = self.library.list()["items"]
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0]["copies"], 2)
        imp = self.library.receive(io.BytesIO(b"image"), 5, "png", "old.png")
        self.assertTrue(imp["duplicate"])
        self.assertEqual(imp["path"], before[0]["path"])
        self.assertEqual(len(list(self.uploads.iterdir())), 4)
        self.assertEqual((self.uploads/("b"*32+".png")).read_bytes(), b"image")

    def test_grouping_rename_hide_restore_and_reopen(self):
        char, project = [self.library.change(dict(op="create",category=c,name="Test"))["group"]
                         for c in ("character","project")]
        item = self.library.receive(io.BytesIO(b"abc"),3,"wav","../one.wav",char)
        p = item["path"]
        change = lambda op,**extra: self.library.change(dict(op=op,paths=[p],**extra))
        change("add",group=project)
        change("rename", name="Voice")
        change("renameGroup",group=project,name="Video")
        change("hide")
        read = materials.Library(self.uploads).list
        saved = read()["items"][0]
        self.assertCountEqual(saved["groups"],[char,project])
        self.assertEqual(saved["name"],"Voice")
        self.assertTrue(saved["hidden"])
        change("restore")
        change("remove", group=project)
        change("drop", group=char)
        self.assertFalse(read()["items"][0]["hidden"])
        self.assertEqual(read()["items"][0]["groups"],[])
        self.assertEqual((self.uploads/p).read_bytes(),b"abc")
        self.assertEqual(read()["groups"][0]["name"],"Video")

    def test_reject_partial_files_and_invalid_changes(self):
        for n, ext in [(4,"png"),(3,"app"),(0,"mov"),(3*pipeline.GIB,"mp4")]:
            with self.assertRaises(ValueError):self.library.receive(io.BytesIO(b"abc"),n,ext)
        with self.assertRaises(ValueError):self.library.receive(io.BytesIO(b"abc"),3,"png","x",999)
        with self.assertRaises(ValueError):self.library.change(dict(op="hide",paths=["../outside.png"]))
        self.assertEqual(list(self.uploads.iterdir()),[])

    @unittest.skipUnless(shutil.which("ffmpeg",path=pipeline.CLEAN["PATH"]),"requires ffmpeg")
    def test_exact_last_frame(self):
        movie = self.root/"moving.mp4"
        def ff(*args):
            return subprocess.check_output(["ffmpeg","-nostdin","-loglevel","error",*args],env=pipeline.CLEAN)
        ff("-f","lavfi","-i","testsrc2=s=160x96:rate=24","-frames:v","49","-c:v","libx264",movie)
        item = self.library.last_frame(movie,"frame.png")
        opts = ("-pix_fmt","rgb24","-f","rawvideo","-")
        pixels = ff("-i",movie,*opts)
        last = ff("-i",self.uploads/item["path"],*opts)
        self.assertEqual(len(last),160*96*3)
        self.assertEqual(last,pixels[-len(last):])
        self.assertNotEqual(last,pixels[:len(last)])

    def test_cancel_just_one_job(self):
        tasks = {k:dict(status=s) for k,s in (("a","running"),("b","queued"),("c","done"))}
        for k in tasks:(self.root/k).mkdir()
        with patch.object(server,"HISTORY",self.root), patch.object(server,"tasks",tasks):
            self.assertTrue(server.cancel("b"))
            self.assertFalse(server.cancel("b"))
            self.assertFalse(server.cancel("c"))
            self.assertEqual(server.active(),["a"])
            self.assertEqual(tasks["c"]["status"],"done")
            self.assertTrue((self.root/"b"/".cancelled").is_file())
            self.assertFalse((self.root/"a"/".cancelled").exists())

    def test_partial_and_checked_publication(self):
        header = json.dumps({"row":{"data_offsets":[0,57]}}).encode()
        data = struct.pack("<Q",len(header))+header+bytes(range(57))
        name = weights.PIKA
        table = {name:("test","repo","rev","",len(data),hashlib.sha256(data).hexdigest())}
        def fetch(url,folder,offset,end,total):
            self.assertGreaterEqual(offset,11)
            self.assertFalse((self.root/name).exists())
            dest = folder/f"{offset}.part"
            dest.write_bytes(data[offset:end+1])
            return dest
        with patch.object(weights,"WEIGHTS",self.root), patch.object(weights,"CHUNK",13), \
             patch.object(weights,"FILES",table), patch.object(weights,"fetch",fetch), \
             patch.object(weights,"log"), patch.object(pipeline,"room"):
            weights.partial(name).write_bytes(data[:11])
            self.assertEqual(weights.status()["items"][0]["received"],11)
            weights.download(name)
            self.assertEqual((self.root/name).read_bytes(),data)
            self.assertFalse(weights.partial(name).exists())
            (self.root/name).write_bytes(data[:-1]+b"!")
            with self.assertRaisesRegex(ValueError,"SHA-256"):weights.verify(self.root/name,name)
            self.assertEqual((self.root/name).read_bytes()[-1:],b"!")

    def test_pika_contract_and_optional_catalog(self):
        def f(name):
            p=self.root/name
            p.write_bytes(b"x")
            return p
        model=f(weights.REMIX)
        f(weights.PIKA)
        with patch.object(jobs,"WEIGHTS",self.root), patch.object(jobs.mp,"read",return_value={}):
            self.assertNotIn(jobs.REMIX_REF,jobs.catalog()[0])
            self.assertNotIn(weights.PIKA,jobs.catalog()[3])
        rows = {str(i):{"dtype":"BF16","shape":[128,7168]} for i in range(415)}
        rows["blocks.0.attn.qkv_proj.lora_A.weight"]={"dtype":"BF16","shape":[384,5376]}
        files={k:(v[0],"","","",1,"") for k,v in weights.FILES.items()}
        params=dict(mode="ref2v",seed=42,prompt="test",sampler_name="lcm",width=640,height=384,
                    seconds=1,steps=6,lora_name=weights.PIKA,lora_strength=1,refs=dict(images=["frame"],videos=[],audios=[]))
        def resolve(**extra):
            return jobs.resolve(dict(model=jobs.REMIX_REF,params=dict(params,**extra)))
        with patch.object(jobs,"WEIGHTS",self.root),patch.object(jobs,"FILES",files), \
             patch.object(jobs.mp,"read",return_value={}), patch.object(jobs.mp,"inspect",return_value=False), \
             patch.object(jobs.mp,"safe_header",return_value=(rows,{})),patch.object(jobs,"media",return_value="frame"), \
             patch.dict(jobs.mp.DEFAULTS, {k:f(k) for k in ("clip","video","audio","fl2va")}):
            self.assertEqual(jobs.catalog()[0][jobs.REMIX_REF],model)
            for method in ("euler","lcm"):
                spec = resolve(sampler_name=method)
                self.assertEqual(spec["backend"],"metal")
                self.assertEqual(spec["pika"],method)
                checkpoint=resolve(sampler_name=method,save_steps=True)
                self.assertTrue(checkpoint["save_steps"])
                self.assertEqual(jobs.metal_env(checkpoint,self.root)["STARGATE_RENDER_PIKA"],method)
            self.assertEqual(resolve(lora_strength=0.75)["strength"],0.75)
            for bad in [dict(steps=4),dict(sampler_name="heun"),dict(lora_strength=2.1),dict(lora_strength=-1.1),dict(mode="t2v"),dict(mode="viggle")]:
                with self.assertRaises(ValueError):resolve(**bad)
            self.assertNotIn("pika",resolve(steps=20,lora_name=None,sampler_name="euler"))
