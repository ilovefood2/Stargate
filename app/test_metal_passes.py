"""Offline tests for Metal worker handoff, long timelines and latent processing."""
from pathlib import Path
import errno
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import jobs
import local_extras as extras
import longform
import metal_passes as passes
import pipeline as g
import take_latent as lt


def state(path,w,h,n,value):
    count=(lt.size(w,h,n)-lt.HEADER.size)//4
    path.write_bytes(lt.head(w,h,n)+struct.pack("<f",value)*count)


def timeline():
    s=dict(mode="t2v",backend="metal",prompt="first || second",seconds=390/24,
           width=96,height=64,seed=42,steps=3,images=[],videos=[],sounds=[])
    longform.configure(s,{"longform":{"window":243,"overlap":39}})
    return s


class MetalPasses(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def test_pool_two_job_processes(self):
        fake=self.root/"fake"
        fake.write_text("""#!/usr/bin/env python3
import os,struct,sys
assert sys.argv[1:]==['batch','model']
assert os.environ['STARGATE_RENDER_SPARK']=='35'
read=sys.stdin.buffer.read
for i in range(2):
    n,argc=struct.unpack('<II',read(8))
    args=[read(struct.unpack('<I',read(4))[0]).decode() for _ in range(n)]
    assert argc==2 and args==['test','shot'+str(i)]
    print("SG_DONE 0",flush=True)
assert not read(1)
""")
        fake.chmod(0o700)
        ctl=jobs.QueueRenderer()
        spec=dict(mode="t2v",resident=True,backend="metal",spark=35)
        with patch.object(jobs,"RT",self.root),patch.object(g,"BIN",fake), \
                patch.object(jobs,"resolve",return_value=spec),patch.object(g,"model_view",return_value="model"), \
                patch.object(g,"MODELS",self.root/"models"),patch.object(g,"host_model_lock_path",return_value=self.root/"host.lock"):
            try:
                for i in range(2):
                    opts=ctl.prepare({"params":spec})
                    if not i:proc=ctl.session.proc
                    self.assertIs(proc,ctl.session.proc)
                    self.assertNotEqual(subprocess.run(["/bin/zsh","-c","zmodload zsh/system; zsystem flock -t 0 -f lock .pih3.lock"],cwd=self.root/"models",capture_output=True).returncode,0)
                    with self.assertRaisesRegex(ValueError,"另一个 Pi-H3"):
                        with g.model_lock():self.fail("resident lease must exclude same-process callers")
                    code=f"""import sys
sys.path.insert(0,{str(Path(jobs.__file__).parent)!r})
import jobs
with jobs.local_resource_context({spec!r}):
    with jobs.MetalSession({spec!r},None) as session:
        assert session.proc.pid=={proc.pid}
        session.run(['test','shot{i}'],{{}})
"""
                    subprocess.run([sys.executable,"-B","-c",code],**opts,timeout=15,check=True)
                ctl.prepare({})
                self.assertIsNone(ctl.session)
                self.assertEqual(proc.returncode,0)
                with g.model_lock():pass
            finally:ctl.close()
        self.assertNotEqual(jobs.pool_key(spec),jobs.pool_key(dict(spec,spark=50)))

    def test_resident_never_starts_when_locked_or_leaks_on_start_failure(self):
        ctl=jobs.QueueRenderer()
        spec=dict(mode="t2v",resident=True,backend="metal")
        with patch.object(jobs,"RT",self.root),patch.object(jobs,"resolve",return_value=spec), \
                patch.object(g,"MODELS",self.root/"models"),patch.object(g,"host_model_lock_path",return_value=self.root/"host.lock"), \
                patch.object(g,"model_view",return_value="model") as model,patch.object(jobs.MetalSession,"start",side_effect=RuntimeError("mock fail")) as start:
            try:
                with g.model_lock():
                    with self.assertRaisesRegex(ValueError,"另一个 Pi-H3"):
                        ctl.prepare({"params":spec})
                    model.assert_not_called();start.assert_not_called()
                with self.assertRaisesRegex(RuntimeError,"mock fail"):
                    ctl.prepare({"params":spec})
                self.assertIsNone(ctl.lease);self.assertIsNone(ctl.session)
                with g.model_lock():pass
            finally:ctl.close()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
    def test_resume_after_interruption_on_other_volume(self):
        s=dict(timeline(),save_steps=True)
        calls=[]
        def render(part,dest,work):
            calls.append(part["prompt"])
            if len(calls)==2:
                part["step_file"].write_bytes(b"partial")
                raise InterruptedError()
            if len(calls)==3:
                self.assertEqual(part["step_file"].read_bytes(),b"partial")
                lt.check(part["continue_latent"],96,64,243)
            if part.get("save_latent"):
                state(part["save_latent"],96,64,part["frames"],1.)
            g.ff("-f","lavfi","-i","color=blue:s=96x64:r=24","-t",str(part["seconds"]),
                 "-c:v","libx264",dest/"native.mp4")
        with patch.object(jobs,"step_path",return_value=self.root/"job.step"),patch.object(g,"room"), \
                patch.object(longform.os,"link",side_effect=OSError(errno.EXDEV,"test")):
            with tempfile.TemporaryDirectory(dir=self.root) as work,self.assertRaises(InterruptedError):
                longform.render(s,self.root,Path(work),render)
            self.assertTrue((self.root/"job.windows/shot0.mov").exists())
            with tempfile.TemporaryDirectory(dir=self.root) as work:
                longform.render(s,self.root,Path(work),render)
        self.assertEqual(calls,["first","second","second"])
        self.assertFalse((self.root/"job.windows").exists())
        self.assertEqual(int(g.probe(self.root/"native.mp4")[0]["nb_frames"]),390)

    def test_joint_schedules(self):
        for mode in ("warmup","average"):
            tmp=self.root/mode
            tmp.mkdir()
            s=timeline()
            extras.configure(s,dict(join_mode=mode),True,False)
            self.assertTrue(s["resident"])
            calls=[]
            def metal(part,dest,scratch):
                calls.append(part["start_step"])
                (scratch/"v0.mp4").open("xb").close()
                if part.get("save_latent"):
                    state(part["save_latent"],96,64,part["frames"],1 if part["seed"]==42 else 3)
                if not part.get("latent_only") and part["seed"]==43:
                    data=part["from_state"].read_bytes()
                    offset=lt.HEADER.size
                    for at in (0,24*lt.vt(part["frames"])*24):
                        self.assertEqual(struct.unpack_from("<f",data,offset+at*4)[0],2.)
                    self.assertEqual(struct.unpack_from("<f",data,len(data)-4)[0],3.)
                    self.assertEqual(bool(part.get("continue_latent")),mode=="warmup")
            with patch.object(g,"room"):
                self.assertEqual(len(list(passes.joint(s,tmp,metal))),2)
            self.assertEqual(calls,[0,0,1,1,2,2]+([3,3] if mode=="average" else []))

    def test_optional_downloads(self):
        import optional_weights as w
        with patch.object(w,"WEIGHTS",self.root),patch.object(extras,"ROOT",self.root), \
                patch.object(w.subprocess,"Popen") as launch:
            row=next(row for row in w.control("plato4")["items"] if row["name"]=="plato4")
            self.assertFalse(row["ready"])
            self.assertEqual(row["received"],0)
            self.assertEqual(launch.call_args[0][0][-1],"plato4")
            self.assertEqual(len([v for v in w.status()["items"] if not v.get("single")]),2)
            with self.assertRaises(ValueError):w.control("plato3")
            w.control("ideogram")
            self.assertEqual(launch.call_args[0][0][-1],"ideogram")
            self.assertIn(".venv",str(launch.call_args[0][0][0]))

    def test_ideogram(self):
        p=dict(prompt="lamp",width=1024,height=768,steps=6)
        with patch.object(extras,"installed",return_value=True):
            self.assertEqual(extras.image_spec(p,42,False)["backend"],"ideogram")
            for args in ((dict(p,sources=["x"]),False),(p,True),(dict(p,width=511),False)):
                with self.assertRaises(ValueError):extras.image_spec(args[0],42,args[1])

    def test_spectral(self):
        try:
            import numpy as np
            from scipy.fft import dctn
        except ImportError:self.skipTest("requires runtime SciPy")
        a,b=self.root/"a",self.root/"b"
        state(a,192,128,22,1)
        passes.expand(a,b,192,128,256,160,22,42,.75)
        plane=np.frombuffer(b.read_bytes(),"<f4",160,lt.HEADER.size).reshape(10,16)
        ratio=(160/96)**.5
        self.assertAlmostEqual(float(dctn(plane,norm="ortho")[0,0]),96**.5*ratio/(1+.75*(ratio-1)),places=4)
        self.assertGreater(plane.std(),0)
        offset=64*lt.at(22)*4
        self.assertEqual(a.read_bytes()[-offset:],b.read_bytes()[-offset:])

    def test_options(self):
        s=dict(mode="ref2v",steps=6,backend="metal",width=512,height=384)
        extras.configure(s,dict(dna=True,spark="35"),True,True)
        self.assertEqual((s["dna"],s["spark"]),(1,35))
        for p in (dict(spark="0"),dict(spectral=True),dict(join_mode="average")):
            with self.assertRaises(ValueError):extras.configure(s,p,True,True)
