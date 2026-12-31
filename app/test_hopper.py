"""Hopper offline contracts, no accounts, CUDA toolkit or GPU required."""
import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
import zipfile

import cloud,cloud_bridge,colab_workbench as wb,deepinfra_ssh,jobs,ssh_node
import tela,tela_worker as tw,tela_sm80 as sm,tela_session as session
from test_deepinfra_ssh import node,UUID

class Hopper(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.root=Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.stack.enter_context(patch.dict(os.environ))
        self.stack.enter_context(patch.object(cloud,"PENDING",{}))
        self.stack.enter_context(patch.object(cloud,"status",return_value=dict(installed=dict.fromkeys(tela.GPUS,True))))
        self.stack.enter_context(patch.object(ssh_node,"key_ready",return_value=True))
        self.stack.enter_context(patch.object(jobs.mp,"read",return_value={}))
        self.before=Path.cwd()
        self.addCleanup(os.chdir,self.before)
        os.chdir(self.root)

    def test_review_echo(self):
        for gpu in ("A100","H100","H200","4090"):
            selected=dict(sm80="build" if gpu=="A100" else "off",
                          sm90="build" if gpu.startswith("H") else "off",warm="off")
            cfg=tela.options(dict(provider="runpod",gpu=gpu,tela=selected),"t2v")
            self.assertTrue(selected.items()<=cfg["tela"].items())

    def test_profiles_and_packets(self):
        for provider in ssh_node.PROVIDERS:
            for gpu in ("H100","H200"):
                info=node()
                info["cards"][0]["gpu"]=gpu
                cfg=dict(provider=provider,gpu=gpu,minutes=30,cache=True,index=1,node_id=info["id"],
                         tela=dict(sm90="build",warm="90"))
                with patch.object(ssh_node,"saved",return_value=info):
                    for t in ({},dict(sm90="build",model="nvfp4"),dict(sm90="build",sm80="build"),
                              dict(sm90="build",warm="90",checkpoint="3")):
                        with self.assertRaises(ValueError):tela.options(dict(cfg,tela=t),"t2v")
                    with self.assertRaises(ValueError):tela.options(dict(cfg,cache=False),"t2v")
                    data=dict(cloud=cfg,model=jobs.FL_INT8,params=dict(mode="t2v",prompt="leaves",seed=18,
                              seconds=2,width=512,height=320,steps=20,metal_mode="int8",sampler_name="euler"))
                    summary=cloud.prepare(data,jobs.media)
                    self.assertIn("90s",str(summary))
                    body,_=cloud.consume(summary["ticket"])
                    spec=jobs.resolve(body)
                    work=self.root/(provider+gpu)
                    work.mkdir()
                    packet=wb.Packet(spec,work,body["_photos"])
                    packet(spec,work,work)
                    packet.write()
                    with zipfile.ZipFile(work/"input.zip") as archive:
                        self.assertTrue({"tela_worker.py","tela_sm80.py","tela_session.py"}<=set(archive.namelist()))
                        req=json.loads(archive.read("job.json"))
                        self.assertEqual(req["gpu"],gpu)
                        self.assertEqual(req["tela"]["residency"],"keep")
                        self.assertNotIn("backups",req)
                        self.assertNotIn("cuda",req["parts"][0])
                        args=tw.command(req["parts"][0],req["tela"],{k:w["file"] for k,w in req["weights"].items()},0,"out.mp4")
                        self.assertNotIn("attn=int8",args)
                        self.assertIn("dit=int8",args)

    def test_colab_before_upload(self):
        cfg=dict(gpu="H100",cache=False,tela=dict(sm90="build"))
        async def call(*args,code,**kw):
            if "compute_cap" in code:return "SG_CUDA 9.0, 580.01"
            if "SG_SM90_READY" in code:
                compile(code,"<preflight>","exec")
                return result
            return "SG_GPU NVIDIA H100 80GB HBM3\nSG_NO_DRIVE"
        result="SG_SM90_FAILED"
        with self.assertRaisesRegex(cloud_bridge.Failure,"未上传素材"):asyncio.run(cloud_bridge.check_gpu(call,cfg))
        result="SG_SM90_READY"
        asyncio.run(cloud_bridge.check_gpu(call,cfg))

    def test_arch(self):
        self.assertEqual(tw.runtime("9.0",570,sm90=True),"sm90")
        self.assertTrue(cloud_bridge.source_requested(dict(gpu="H200",tela={"sm90":"build"})))
        self.assertFalse(cloud_bridge.source_requested(dict(gpu="H100")))
        for cap,driver,a,h in (("9.0",570,False,False),("8.9",580,False,True),("9.0",580,True,True),("9.0",569,False,True)):
            with self.assertRaises(ValueError):tw.runtime(cap,driver,a,h)
        code=shlex.split(deepinfra_ssh.command("render"))[-2]
        self.assertIn("def native_preflight(",code)
        compile(code,"<remote>","exec")

    def test_device(self):
        report=dict(build=dict(cuda_architectures="90"),gpu=dict(cc=90,name="NVIDIA H100 80GB HBM3",
                        ok=True,kernel_image_ok=True,support="untested"))
        sm.verify_device(report,"H100")
        with self.assertRaises(RuntimeError):sm.verify_device(report,"H200")
        for change in (dict(cc=89),dict(ok=False),dict(kernel_image_ok=False),dict(support="unsupported")):
            with self.assertRaises(RuntimeError):sm.verify_device(dict(report,gpu={**report["gpu"],**change}),"H100")
        report["build"]["cuda_architectures"]="80"
        with self.assertRaises(RuntimeError):sm.verify_device(report,"H100")

    def test_comparison_and_timing(self):
        import studio_server
        job=dict(parts=[dict(mode="t2v",prompt="not exported",seed=1)],weights={"base":"abc"})
        sample=self.root/"input0.png"
        sample.write_bytes(b"same")
        first=wb.comparison(job,[sample.name],self.root,"native")
        job["parts"][0]["cuda"]={"reuse":"core"}
        self.assertEqual(first,wb.comparison(job,[sample.name],self.root,"native"))
        job["parts"][0]["seed"]=2
        self.assertNotEqual(first,wb.comparison(job,[sample.name],self.root,"native"))
        job["parts"][0]["seed"]=1
        sample.write_bytes(b"diff")
        self.assertNotEqual(first,wb.comparison(job,[sample.name],self.root,"native"))
        report=dict(engine="tela",gpu="H100",provider="hyperstack",elapsed_sec=9.5,
                    comparison=first,secret="not exported")
        with patch.object(cloud_bridge,"REPORT",report),patch.object(cloud_bridge,"stage"):
            for label in ("tela H100 SM90 cache ready 1s","tela engine warm","tela window 1 3.44s"):
                cloud_bridge.worker_event(("SG_STAGE "+label).encode(),"Hyperstack")
        self.assertEqual(report["engine_sessions"],["warm"])
        path=self.root/"cloud-usage.json"
        path.write_text(json.dumps(report))
        timing=studio_server.cloud_timing(self.root)["timing"]
        self.assertEqual(timing["window_sec"],3.44)
        self.assertTrue(timing["cached"])
        self.assertNotIn("not exported",json.dumps(timing))
        path.write_text("invalid")
        self.assertEqual(studio_server.cloud_timing(self.root),{})

    def test_cache(self):
        cache=self.root/"native-builds"
        cache.mkdir(mode=0o700)
        os.environ["SG_TELA_BUILD_ROOT"]=str(cache)
        self.assertIsNone(sm.cache_slot("A100","580",[]))
        tools=("cmake","nvcc","cc","cxx")
        with patch.object(sm.sp,"check_output",return_value=b"v1"),patch.object(sm,"preflight",return_value=(*tools,(12,8))):
            slot=sm.cache_slot("H100","580",tools)
            self.assertNotEqual(slot,sm.cache_slot("H200","580",tools))
            self.assertNotEqual(slot,sm.cache_slot("H100","581",tools))
            prefix=self.root/"build"
            (prefix/"bin").mkdir(parents=True)
            for file in ("tela","mma-check"):(prefix/"bin"/file).write_bytes(b"binary")
            sm.publish(prefix,slot)
            self.assertTrue(sm.verified(slot))
            with patch.object(sm,"doctor") as doctor,patch.object(sm.sp,"run") as run:
                cli=sm.build(self.root,None,Mock(),"H100","580")
                self.assertEqual(cli,slot/"install/bin/tela")
                self.assertEqual(run.call_args.args[0],[slot/"install/bin/mma-check"])
                doctor.assert_called_once_with(slot/"install","H100")
                doctor.side_effect=RuntimeError("mismatch")
                with self.assertRaises(RuntimeError):sm.build(self.root,None,Mock(),"H100","580")
            cli.write_bytes(b"changed")
            self.assertFalse(sm.verified(slot))
            sm.publish(prefix,slot)
            cli.unlink()
            cli.symlink_to(prefix/"bin"/"tela")
            self.assertFalse(sm.verified(slot))
            cache.chmod(0o755)
            with self.assertRaises(RuntimeError):sm.cache_slot("H100","580",tools)

    def test_session(self):
        self.check_session(False)

    def test_disconnect(self):
        self.check_session(True)

    def check_session(self,disconnect):
        root=self.root/"native-builds"
        slot=root/"90"
        exe=slot/"install/bin/tela"
        exe.parent.mkdir(parents=True)
        (slot/"manifest.json").write_text("{}")
        os.environ.update(SG_TELA_BUILD_ROOT=str(root),SG_GPU_UUID=UUID)
        # Test actual engine pipes and socket protocol without binding a port.
        # A compiled C++ harness can also exercise the exact injected loop.
        if os.environ.get("SG_TEST_LOOP"):
            import shutil
            shutil.copy2(os.environ["SG_TEST_LOOP"],exe)
        else:
            exe.write_text("#!"+sys.executable+"\n"+"""
import sys, json
for index,line in enumerate(sys.stdin):
    job=json.loads(line)
    if index==2:
        import time
        time.sleep(10)
    assert job["work"].endswith("job-"+str(index))
    assert job["args"][-2:]==["--preview","off"]
    if index:print("step 2/2")
    print("step 1/2")
    print("SG_RENDER_COMPLETE",flush=True)
""")
            exe.chmod(0o700)
        pairs=[socket.socketpair() for _ in range(3)]
        args=["render","--offline","--metadata","none"]
        key=session.hashlib.sha256(Path(session.__file__).read_bytes()+str(exe).encode()+UUID.encode()+b"{}").hexdigest()
        # Run the server in an isolated interpreter to give it its own cwd.
        source="""
import sys,socket
from unittest.mock import Mock,patch
sys.path.insert(0,sys.argv[1])
import tela_session as s
peers=[socket.socket(fileno=int(fd)) for fd in sys.argv[4:]]
listener=Mock()
listener.__enter__=Mock(return_value=listener)
listener.__exit__=Mock(return_value=False)
listener.accept.side_effect=[(p,None) for p in peers]
with patch.object(s.socket,'socket',return_value=listener):
    s.serve(sys.argv[2],sys.argv[3])
"""
        fds=[p[0].fileno() for p in pairs]
        proc=sp.Popen([sys.executable,"-IBc",source,str(Path(session.__file__).parent),str(exe),key,*map(str,fds)],
                      pass_fds=fds,cwd=root,stdout=sp.DEVNULL)
        try:
            for a,b in pairs:
                a.close()
                b.settimeout(8)
            logs=[]
            with patch.object(session,"connect",side_effect=[p[1] for p in pairs]):
                for i in range(2):
                    job=self.root/f"job-{i}"
                    job.mkdir()
                    os.chdir(job)
                    session.run(exe,args,logs.append)
            self.assertEqual(logs,["tela engine cold","step 1/2","tela engine warm","step 2/2","step 1/2"])
            last=pairs[-1][1]
            if disconnect:
                # Client disappears between submitting a third window and
                # reading progress. The engine must be reaped, not left busy.
                last.sendall(json.dumps(dict(key=key,work=str(Path.cwd()),path=os.environ["PATH"],
                                             args=args[1:])).encode()+b"\n")
                self.assertEqual(last.recv(5),b"warm\n")
                last.shutdown(socket.SHUT_WR)
            else:last.sendall(b"stop\n")
            self.assertEqual(proc.wait(timeout=5),0)
        finally:
            for a,b in pairs:a.close();b.close()
            if proc.poll() is None:proc.kill();proc.wait()
