"""Local synthetic nodes and throwaway credentials. No outside sockets or paid work."""
import asyncio
import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

import cloud,cloud_bridge,deepinfra_ssh as ssh,ssh_node as profile,ssh_runner
import colab_workbench as wb
import jobs

FP="SHA256:"+base64.b64encode(b"x"*32).decode().rstrip("=")
UUID="GPU-00000000-1234-0000-1234-000012340000"


def node(address="user@render.example",fp=FP):
    return profile.normalize(dict(target=dict(address=address,port=22,fingerprint=fp),python="3.12.1",disk=100<<30,
        cards=[dict(gpu="H200",index=1,uuid=UUID,driver=580,total=141000,free=140000)]))


def config():
    return dict(provider="deepinfra_ssh",gpu="H200",minutes=30,cache=True,index=1,node_id=node()["id"])


class Settings(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.file=self.root/"ssh.json"
        self.file.write_text(json.dumps(node()))
        for p in (patch.object(profile,"PROFILE",self.file),patch.object(profile,"key_ready",return_value=True),
                  patch.object(cloud,"status",return_value=dict(installed={"deepinfra_ssh":True})),
                  patch.object(cloud,"PENDING",{})):
            p.start()
            self.addCleanup(p.stop)

    def test_address_and_port(self):
        for item in ("ssh -p 1234 user@node.example","user@node.example","ssh user@node.example -p 1234"):
            v=profile.endpoint(dict(address=item,port=1234))
            self.assertEqual(v,dict(address="user@node.example",port=1234,fingerprint=""))
        self.assertEqual(profile.endpoint(dict(address="user@[2001:db8::1]"))["port"],22)
        for item in ("ssh -i other user@host","ssh -p 0 u@host","a b","ssh root@host;whoami",
                     "-x@destination","me@@host","ssh u@host\nid","bad@node/path","u@-o","a@b -p 65536"):
            with self.assertRaises(ValueError):profile.endpoint(dict(address=item))
        with self.assertRaises(ValueError):profile.endpoint(dict(address="u@host",key="other-key"))

    def test_probe_pins_only_after_success(self):
        self.file.unlink()
        result=lambda x:subprocess.CompletedProcess([],0,stdout=json.dumps(x))
        with patch.object(profile.subprocess,"run",return_value=result(dict(fingerprint=FP))):
            challenge=profile.probe(dict(address="user@render.example"))
        self.assertFalse(self.file.exists())
        with patch.object(profile.subprocess,"run",return_value=result(node())):
            saved=profile.probe(challenge["challenge"])
        self.assertEqual(saved["node"],node())
        self.assertEqual(self.file.stat().st_mode&0o077,0)
        self.assertNotIn("PRIVATE",self.file.read_text())
        with patch.object(profile.subprocess,"run",return_value=result(dict(error="failed"))):
            with self.assertRaises(ValueError):profile.probe(dict(address="u@other"))
        self.assertEqual(profile.saved(),node())

    def test_config_drift_and_price(self):
        self.assertEqual(profile.options(config())["rate"],27.92)
        self.assertEqual(profile.options(dict(config(),rate=18.45))["rate"],18.45)
        for attrs in (dict(index=True),dict(index=0),dict(gpu="B200"),dict(host="other"),dict(rate=-1),
                      dict(rate=float("inf")),dict(ssh_key="other"),dict(cache="false"),dict(minutes=1)):
            with self.assertRaises(ValueError):profile.options(dict(config(),**attrs))
        self.file.write_text(json.dumps(node("user@other.example")))
        with self.assertRaises(ValueError):profile.options(config())

    def test_review_and_packet(self):
        data=dict(cloud=config(),model=jobs.FL_INT8,
                  params=dict(mode="t2v",prompt="leaves",seed=18,seconds=2,width=512,height=320,
                              steps=20,reuse="core",metal_mode="int8",sampler_name="euler"))
        with patch.object(jobs.mp,"read",return_value={}):
            summary=cloud.prepare(data,jobs.media)
            self.assertEqual(summary["sshTarget"],"user@render.example:22")
            self.assertEqual(summary["cloud"]["rate"],27.92)
            self.assertTrue(summary["acceleration"]["en"])
            body,_=cloud.consume(summary["ticket"])
            spec=jobs.resolve(body)
            packet=wb.Packet(spec,self.root,body["_photos"])
            packet(spec,self.root,self.root)
            packet.write()
            opts=json.loads((self.root/"options.json").read_text())
            self.assertEqual(opts["link"]["uuid"],UUID)
            with zipfile.ZipFile(self.root/"input.zip") as archive:
                manifest=archive.read("job.json")
                self.assertEqual(json.loads(manifest)["parts"][0]["cuda"]["reuse"],"core")
                self.assertNotIn(b"render.example",manifest)
                self.assertNotIn(b"fingerprint",manifest)
                self.assertFalse(any(name.endswith((".gguf",".safetensors",".pub")) for name in archive.namelist()))
        self.file.write_text(json.dumps(node("user@other.example")))
        with self.assertRaises(ValueError):jobs.resolve(body)

    def test_partial_and_corrupt_download(self):
        before=os.getcwd()
        connection=ssh.Connection()
        connection.channel=io.BytesIO()
        connection.channel.sendall=connection.channel.write
        os.chdir(self.root)
        try:
            Path("data").write_bytes(b"ok")
            stream=io.BytesIO(b"SG_PING\nSG_RESULT 4 "+b"0"*64+b"\nfailSG_DONE\n")
            with self.assertRaisesRegex(ssh.Error,"校验"):
                connection.exchange(stream,Path("data"),2,lambda _:None,None)
            self.assertFalse(Path("result.zip").exists())
            self.assertEqual(connection.channel.getvalue(),b"ok+")
        finally:os.chdir(before)

    def test_half_close_still_reads_own_cleanup_receipt(self):
        from unittest.mock import Mock
        path=self.root/"empty"
        path.write_bytes(b"")
        for response,expected in [(b"SG_CLEANED\nSG_ERROR disconnect\n",True),
                                  (b"SG_ERROR disconnect\n",False),(b"",False)]:
            link=ssh.Connection("hyperstack")
            link.channel=Mock()
            link.request_stop()
            link.channel.shutdown_write.assert_called_once()
            link.channel.close.assert_not_called()
            with self.assertRaises(ssh.Error):
                link.exchange(io.BytesIO(response),path,0,lambda *_:None,lambda *_:None)
            self.assertEqual(link.cleaned,expected)

    def test_download_failure_keeps_reason_and_cleanup_separate(self):
        path=self.root/"empty"
        path.touch()
        for receipt in (b"SG_CLEANED\n",b""):
            for code,reason in (("xet","Xet"),("weight_download","模型下载"),("weight_verify","SHA-256")):
                link=ssh.Connection("hyperstack")
                stream=io.BytesIO(receipt+b"SG_ERROR "+code.encode()+b"\n")
                with self.assertRaisesRegex(ssh.Error,reason):
                    link.exchange(stream,path,0,lambda *_:None,lambda *_:None)
                self.assertEqual(link.cleaned,bool(receipt))

    def test_cancel_waits_for_receipt_and_never_reports_vm_release(self):
        async def attempt(cleaned):
            started=threading.Event()
            conn=ssh.Connection("hyperstack")
            report={}
            def work(*_):
                started.set()
                if conn.cancel.wait(2):
                    conn.cleaned=cleaned
                    raise ssh.Error("closed")
            with patch.object(ssh,"Connection",return_value=conn),patch.object(conn,"transfer",side_effect=work):
                task=asyncio.create_task(ssh.render(dict(provider="hyperstack",index=0),lambda *_:None,None,report,ssh.Error))
                self.assertTrue(await asyncio.to_thread(started.wait,2))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):await task
            self.assertEqual(report["remote_cleanup"],"confirmed" if cleaned else "unknown")
            self.assertFalse(report["rental_managed"])
            self.assertNotIn("released",report)
        for cleaned in (True,False):asyncio.run(attempt(cleaned))

    def test_remote_packet_allowlist(self):
        data=io.BytesIO()
        with zipfile.ZipFile(data,"w") as z:z.writestr("../override",b"bad")
        length=len(data.getvalue())
        info=dict(size=length,digest=hashlib.sha256(data.getvalue()).hexdigest())
        data.seek(0)
        with patch.object(ssh_runner.sys,"stdin",type("Stream",(),{"buffer":data})):
            with self.assertRaisesRegex(ssh_runner.Stop,"packet"):ssh_runner.receive_job(info,self.root)

    def test_usage_is_not_node_shutdown(self):
        from unittest.mock import AsyncMock
        before=os.getcwd()
        tmp=self.root/"job"
        tmp.mkdir()
        os.chdir(tmp)
        try:
            with patch.object(ssh,"render",new=AsyncMock()),patch.object(cloud_bridge,"REPORT",{}), \
                 patch.object(cloud_bridge,"stage") as stage:
                asyncio.run(cloud_bridge.dispatch(profile.options(config())))
                report=json.loads((self.root/"cloud-usage.json").read_text())
                self.assertNotIn("released",report)
                self.assertEqual(report["node_rate_usd_h"],27.92)
                self.assertIn("仍在租用",stage.call_args.args[0])
        finally:os.chdir(before)


try:
    import paramiko
except ImportError:
    paramiko=None


@unittest.skipUnless(paramiko,"run with cloud-env for actual SSH tests")
class SSHTransport(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,NoEncryption
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.host=paramiko.RSAKey.generate(2048)
        self.key=self.root/"identity"
        self.key.write_bytes(Ed25519PrivateKey.generate().private_bytes(Encoding.PEM,PrivateFormat.OpenSSH,NoEncryption()))
        self.key.chmod(0o600)
        self.endpoint=node(fp=self.host.fingerprint)["target"]
        p=patch.object(profile,"IDENTITY",self.key)
        p.start()
        self.addCleanup(p.stop)

    @contextlib.contextmanager
    def channel(self,respond=None):
        left,right=socket.socketpair()
        server=paramiko.Transport(right)
        server.add_server_key(self.host)
        approved=paramiko.Ed25519Key.from_private_key_file(str(self.key))
        auth=[]
        replies=[]
        class Handler(paramiko.ServerInterface):
            def check_auth_publickey(self,username,key):
                auth.append(username)
                return paramiko.AUTH_SUCCESSFUL if key==approved and username=="user" else paramiko.AUTH_FAILED
            def check_channel_request(self,kind,chanid):
                return paramiko.OPEN_SUCCEEDED if kind=="session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
            def check_channel_exec_request(self,ch,cmd):
                def serve():
                    try:respond(ch,cmd.decode())
                    except BaseException as exc:replies.append(exc)
                thread=threading.Thread(target=serve,daemon=True)
                thread.start()
                replies.append(thread)
                return True
        server.start_server(event=threading.Event(),server=Handler())
        try:
            with patch.object(ssh.socket,"create_connection",return_value=left):
                yield auth
        finally:
            for thread in list(replies):
                if isinstance(thread,threading.Thread):thread.join(timeout=6)
            server.close()
            right.close()
            left.close()
            for entry in replies:
                if isinstance(entry,BaseException):raise entry

    def test_challenge_and_pin_failure_before_auth(self):
        for fp in ("",FP):
            with self.channel() as logins:
                if fp:
                    with self.assertRaisesRegex(ssh.Error,"指纹不匹配"):ssh.Connection().probe(dict(self.endpoint,fingerprint=fp))
                else:
                    self.assertEqual(ssh.Connection().probe(dict(self.endpoint,fingerprint=""))["fingerprint"],self.host.fingerprint)
                self.assertFalse(logins)

    def test_pinned_auth_and_inventory(self):
        def probe(channel,cmd):
            self.assertEqual(shlex.split(cmd)[-1],"probe")
            channel.sendall(b"SG_INFO "+json.dumps(node()).encode()+b"\n")
        with self.channel(probe) as logins:
            info=ssh.Connection().probe(self.endpoint)
            self.assertEqual(logins,["user"])
            self.assertEqual(info["cards"][0]["gpu"],"H200")

    def test_encrypted_transfer(self):
        before=os.getcwd()
        os.chdir(self.root)
        src=os.urandom(1250000)
        reply=os.urandom(1100000)
        Path("input.zip").write_bytes(src)
        events=[]
        def respond(ch,cmd):
            self.assertEqual(shlex.split(cmd)[-1],"render")
            with ch.makefile("rb") as stream:
                request=json.loads(stream.readline())
                self.assertEqual(request["uuid"],UUID)
                self.assertEqual(request["digest"],hashlib.sha256(src).hexdigest())
                ch.sendall(b"SG_READY\n")
                self.assertEqual(stream.read(len(src)),src)
                ch.sendall(b"SG_STAGE step 1/6\nSG_PING\n")
                self.assertEqual(stream.read(1),b"+")
                ch.sendall(f"SG_RESULT {len(reply)} {hashlib.sha256(reply).hexdigest()}\n".encode())
                ch.sendall(reply+b"SG_DONE\n")
        try:
            with self.channel(respond) as logins:
                cfg=dict(config(),link=dict(target=self.endpoint,uuid=UUID))
                report={}
                ssh.Connection().transfer(cfg,lambda _:None,lambda *a:events.append(a),report)
                self.assertEqual(logins,["user"])
                self.assertEqual(Path("result.zip").read_bytes(),reply)
                self.assertEqual(events,[(b"SG_STAGE step 1/6","DeepInfra SSH")])
                self.assertEqual(report["remote_cleanup"],"confirmed")
        finally:os.chdir(before)


class MinimalUbuntu(unittest.TestCase):
    def test_h100_probe_without_ensurepip(self):
        row=f"0, NVIDIA H100 80GB HBM3, {UUID}, 81559, 81000, 580.82.07"
        # This is a simulated supported Linux node, not the macOS host's Python.
        with patch.object(ssh_runner.sys,"platform","linux"),patch.object(ssh_runner.sys,"version_info",(3,12,0)), \
             patch.object(ssh_runner.platform,"machine",return_value="x86_64"),patch.object(ssh_runner.platform,"python_version",return_value="3.12.0"), \
             patch.object(ssh_runner.tarfile,"data_filter",create=True), \
             patch.dict(sys.modules,{"ensurepip":None}),patch.object(ssh_runner.sp,"check_output",return_value=row):
            inventory=ssh_runner.inventory()
        target=profile.endpoint({"address":"192.0.2.1","fingerprint":FP},"hyperstack")
        info=profile.normalize(dict(inventory,target=target),"hyperstack")
        self.assertEqual(info["cards"][0]["gpu"],"H100")
        self.assertIs(info["venv"],False)
        self.assertEqual(info["target"]["address"],"ubuntu@192.0.2.1")
        self.assertNotEqual(info["id"],profile.normalize(info)["id"])

    def test_isolated_fallback(self):
        for tool in (None,"/usr/local/bin/uv"):
            with tempfile.TemporaryDirectory() as tmp,patch.object(ssh_runner,"has_venv",return_value=False), \
                 patch.object(ssh_runner.shutil,"which",return_value=tool):
                work=Path(tmp)
                calls=[]
                ssh_runner.create_environment(lambda argv,phase:calls.append((argv,phase)),work,work/"env")
                self.assertEqual([phase for _,phase in calls],["uv_venv"] if tool else ["uv_download","uv_venv"])
                args=calls[-1][0]
                self.assertEqual(args[0],tool or str(work/"sg-uv"))
                self.assertIn("--seed",args)
                self.assertEqual(args[-1],str(work/"env"))
                if not tool:compile(calls[0][0][-1],"uv_download","exec")

    def test_wheel_checksum_before_unpack(self):
        with tempfile.TemporaryDirectory() as tmp,patch("urllib.request.urlopen",return_value=io.BytesIO(b"incorrect")):
            with self.assertRaisesRegex(ValueError,"checksum"):
                exec(ssh_runner.UV_DOWNLOAD,{})

    def test_fallback_does_not_swallow_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(ssh_runner,"has_venv",return_value=True):
            def cancel(*args):raise ssh_runner.Stop("disconnect")
            with self.assertRaisesRegex(ssh_runner.Stop,"disconnect"):
                ssh_runner.create_environment(cancel,Path(tmp),Path(tmp)/"env")

    def test_native_tela_needs_no_environment(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(ssh_runner.threading.Thread,"start"), \
             patch.object(ssh_runner,"create_environment") as create,patch.object(ssh_runner,"launch") as run:
            ssh_runner.render({},dict(weights={},tela={"model":"workbench"}),Path(tmp),Path(tmp),dict(driver=580,uuid=UUID))
            create.assert_not_called()
            self.assertEqual(run.call_args.args[0],[sys.executable,"-Iu","worker.py"])


class Runner(unittest.TestCase):
    """Run the real remote lifecycle with a local Python executable and a fake GPU inventory."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.storage=self.home/".cache/stargate-ssh-v1"
        env=self.storage/f"h3-py{sys.version_info.major}{sys.version_info.minor}-cu130-291"
        self.storage.mkdir(parents=True,mode=0o700)
        (env/"bin").mkdir(parents=True)
        (env/".torch-ready").touch()
        (env/"bin/python").symlink_to(Path(sys.executable))
        self.command=[sys.executable,"-IBu","-c",
          "import sys;sys.path.insert(0,"+repr(str(Path(ssh_runner.__file__).parent))+");"
          "import ssh_runner as r;r.inventory=lambda:"+repr(node())+";"
          "exec('try: r.serve()\\nexcept r.Stop as e: print(\"SG_ERROR\",e)')"]
        self.worker=b"""
import os,time,zipfile
assert os.environ["CUDA_VISIBLE_DEVICES"] == os.environ["SG_GPU_UUID"]
assert os.environ["CUDA_VISIBLE_DEVICES"].endswith('12340000')
print('SG_STAGE step 1/2',flush=True)
if os.path.exists('input1.png'):time.sleep(40)
with zipfile.ZipFile('result.zip','w') as z:z.writestr('result0.mp4',b'rendered')
print('SG_STAGE complete',flush=True)
"""

    def start(self,stall=False,identifier=UUID):
        packet=io.BytesIO()
        with zipfile.ZipFile(packet,"w") as z:
            for name in ssh_runner.SCRIPTS:z.writestr(name,self.worker if name=="worker.py" else b"")
            if stall:z.writestr('input1.png',b'example')
            z.writestr("job.json",json.dumps(dict(schema=2,gpu="H200",weights={})))
        data=packet.getvalue()
        req=dict(digest=hashlib.sha256(data).hexdigest(),size=len(data),seconds=300,index=1,
                 gpu="H200",uuid=identifier,cache=True)
        p=subprocess.Popen(self.command,env=dict(os.environ,HOME=str(self.home)),cwd=self.home,stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def shutdown():
            if p.poll() is None:p.kill()
            p.wait(timeout=3)
            for f in [p.stdout,p.stderr,p.stdin]:f.close()
        self.addCleanup(shutdown)
        p.stdin.write(json.dumps(req).encode()+b"\n")
        p.stdin.flush()
        if identifier!=UUID:return p
        self.assertEqual(p.stdout.readline(),b"SG_READY\n")
        p.stdin.write(data);p.stdin.flush()
        self.assertEqual(p.stdout.readline(),b"SG_STAGE inference\n")
        self.assertEqual(p.stdout.readline(),b"SG_STAGE step 1/2\n")
        return p

    def test_worker_and_cleanup(self):
        p=self.start()
        self.assertEqual(p.stdout.readline(),b"SG_STAGE complete\n")
        tag,size,digest=p.stdout.readline().split()
        self.assertEqual(tag,b"SG_RESULT")
        data=p.stdout.read(int(size))
        self.assertEqual(hashlib.sha256(data).hexdigest().encode(),digest)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.read("result0.mp4"),b"rendered")
        self.assertEqual(p.stdout.readline(),b"SG_DONE\n")
        self.assertEqual(p.wait(timeout=5),0)
        self.assertFalse(list(self.storage.glob("job-*")))

    def test_failed_weight_worker_reports_cleanup_without_leaking_logs(self):
        self.worker=b"""import sys
print("SG_STAGE step 1/2",flush=True)
print("SG_STAGE failed XetRequired",flush=True)
sys.exit("do not forward worker diagnostics")
"""
        p=self.start()
        p.wait(timeout=10)
        self.assertEqual(p.stdout.read(),b"SG_STAGE failed XetRequired\nSG_CLEANED\nSG_ERROR xet\n")
        self.assertFalse(list(self.storage.glob("job-*")))

    def test_diagnostic_forwarded_once_before_cleanup_without_private_data(self):
        import cuda_diagnostics as d
        row=dict(v=1,phase="h3_sampling",kind="dtype",type="RuntimeError",
                 detail={"dtypes":["float32","bfloat16"]},frames=[["cuda_media","still",100]],memory={})
        safe=d.wire(row)
        bad=d.PREFIX+json.dumps(dict(row,detail={"message":"fixture private prompt /Users/example/photo.png"})).encode()
        self.worker=("import sys\nprint('SG_STAGE step 1/2',flush=True)\n"
                     "print("+repr(bad.decode())+",flush=True)\nprint("+repr(safe.decode())+",flush=True)\n"
                     "print("+repr(safe.decode())+",flush=True)\nprint('SG_STAGE failed RuntimeError',flush=True)\n"
                     "sys.exit('fixture private stderr')\n").encode()
        p=self.start();p.wait(timeout=10)
        result=p.stdout.read()
        self.assertEqual(result,safe+b"\nSG_STAGE failed RuntimeError\nSG_CLEANED\nSG_ERROR inference\n")
        self.assertFalse(list(self.storage.glob("job-*")))
        self.assertNotIn(b"private",result)

    def test_abrupt_worker_exit_has_safe_exit_and_phase_before_cleanup(self):
        import cuda_diagnostics as d
        self.worker=b"""import os,signal,sys
print('SG_STAGE step 1/2',flush=True)
print('SG_STAGE H3 sampler execute',flush=True)
print('private child stderr /Users/example/private.png',file=sys.stderr,flush=True)
os.kill(os.getpid(),signal.SIGKILL)
"""
        p=self.start();p.wait(timeout=10);result=p.stdout.read().splitlines()
        self.assertEqual(result[0],b"SG_STAGE H3 sampler execute")
        record=d.parse(result[1])
        self.assertEqual((record["phase"],record["kind"],record["detail"]),("h3_sampling","worker_exit",{"signal":9}))
        self.assertEqual(result[2:],[b"SG_CLEANED",b"SG_ERROR inference"])
        self.assertFalse(list(self.storage.glob("job-*")))
        self.assertNotIn(b"private",b" ".join(result))

    def test_disconnect_during_render(self):
        p=self.start(True)
        p.stdin.close()
        p.wait(timeout=10)
        self.assertIn(b"SG_CLEANED\nSG_ERROR disconnect",p.stdout.read())
        self.assertFalse(list(self.storage.glob("job-*")))

    def test_device_change_before_upload(self):
        p=self.start(identifier="another")
        p.wait(timeout=5)
        self.assertEqual(p.stdout.read(),b"SG_ERROR changed\n")

class SessionProfile(unittest.TestCase):
    def test_automatic_window_profiles_do_not_replace_default_or_other_window(self):
        import ssh_node as n
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);base=root/"hyperstack.json";deep=root/"deepinfra.json"
            initial=n.normalize(dict(target=dict(address="user@first.invalid",port=22,fingerprint=FP),python="3.12.1",disk=100<<30,
                cards=[dict(gpu="A6000",index=0,uuid=UUID,driver=580,total=46068,free=45000)]),"hyperstack")
            base.write_text(json.dumps(initial));base.chmod(0o600)
            with patch.object(n,"HYPERSTACK_PROFILE",base),patch.object(n,"PROFILE",deep),patch.dict(os.environ,{"STARGATE_HYPERSTACK_SESSION":"","STARGATE_DEEPINFRA_SESSION":""}),patch.dict(n.g.CLEAN,{},clear=False):
                a=n.session_profiles();path_a=n.profile_path("hyperstack")
                try:
                    self.assertEqual(n.saved("hyperstack"),initial);self.assertNotEqual(path_a,base)
                    changed=dict(initial,target=dict(initial["target"],address="user@other.invalid"))
                    changed=n.normalize(changed,"hyperstack");path_a.write_text(json.dumps(changed))
                    self.assertEqual(n.saved("hyperstack"),changed)
                    with patch.dict(os.environ,{"STARGATE_HYPERSTACK_SESSION":"","STARGATE_DEEPINFRA_SESSION":""}),patch.dict(n.g.CLEAN,{},clear=False):
                        b=n.session_profiles();path_b=n.profile_path("hyperstack")
                        try:
                            self.assertNotEqual(path_a,path_b);self.assertEqual(n.saved("hyperstack"),initial)
                            self.assertEqual(json.loads(path_a.read_text()),changed)
                        finally:n.close_session_profiles(b)
                    self.assertEqual(json.loads(base.read_text()),initial)
                    self.assertTrue(path_a.exists())
                finally:n.close_session_profiles(a)
                self.assertFalse(path_a.exists());self.assertTrue(base.exists())

    def test_session_cannot_overwrite_default_or_select_arbitrary_path(self):
        import os,tempfile
        from pathlib import Path
        import ssh_node as n
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as t:
            d=Path(t);base=d/"hyperstack-ssh.json";base.write_text("original")
            session=d/"hyperstack-sessions";session.mkdir(mode=0o700)
            key="a"*32
            with patch.object(n,"HYPERSTACK_PROFILE",base),patch.dict(os.environ,{"STARGATE_HYPERSTACK_SESSION":key}):
                f=n.profile_path("hyperstack")
                self.assertEqual(f,session/(key+".json"))
                f.write_text("{}");f.chmod(0o600)
                self.assertEqual(n.profile_path("hyperstack"),f)
                self.assertEqual(base.read_text(),"original")
                f.chmod(0o644)
                with self.assertRaises(ValueError):n.profile_path("hyperstack")
                self.assertIsNone(n.saved("hyperstack"))
                f.unlink();f.symlink_to(base)
                with self.assertRaises(ValueError):n.profile_path("hyperstack")
            with patch.object(n,"HYPERSTACK_PROFILE",base),patch.dict(os.environ,{"STARGATE_HYPERSTACK_SESSION":"../../private"}):
                with self.assertRaises(ValueError):n.profile_path("hyperstack")
            with patch.object(n,"HYPERSTACK_PROFILE",base),patch.dict(os.environ,{"STARGATE_HYPERSTACK_SESSION":""}):
                self.assertEqual(n.profile_path("hyperstack"),base)
