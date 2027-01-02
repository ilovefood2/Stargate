"""Paid paths use only synthetic frames and local doubles, with no login or GPU."""
import asyncio
import base64
import json
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud
import cloud_bridge as bridge
import cloud_payload
import colab_account
import colab_lease
import jobs
import pipeline
import studio_server as server


def request(mode="t2v",**params):
    p = dict(mode=mode,prompt="Two leaves.",width=192,height=128,seconds=1,seed=-1,
             steps=20,sampler_name="euler",quality="native",clip_name="local-only.gguf")
    return dict(params=dict(p,**params),model="local-only",cloud=dict(provider="colab",profile="ref4" if mode=="ref2v" else "pi4"))


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for p in [patch.multiple(server,HISTORY=self.root,tasks={},running={},source_of={},waiting=queue.Queue()),
                  patch.multiple(jobs,UPLOADS=self.root,HISTORY=self.root),
                  patch.object(pipeline,"RUNTIME",self.root),
                  patch.object(cloud,"PENDING",{}),
                  patch.object(cloud,"balance",return_value=dict(connected=True,eligible=["A100"],denied=["H100"])),
                  patch.object(cloud,"status",return_value={"installed":dict.fromkeys(cloud.PROVIDERS,True)})]:
            p.start()
            self.addCleanup(p.stop)

    def test_provider_limits(self):
        self.assertEqual(jobs.resolve(request())["cloud"]["profile"],"pi4")
        for provider in ("modal","runpod"):
            cfg = cloud.options(dict(provider=provider,gpu="H200",cache=True),"ref2v")
            self.assertEqual((cfg["profile"],cfg["gpu"]),("ref4","H200"))
        for forbidden in [dict(provider="colab",gpu="H200"),dict(provider="local"),
                          dict(provider="modal",cache="yes"),dict(provider="runpod",minutes=1000),
                          dict(provider="modal",rate=float("nan")),dict(provider="colab",profile="ref4"),
                          dict(provider="runpod",command="unsafe")]:
            with self.assertRaises(ValueError):
                cloud.options(forbidden,"t2v")
        for body in [request("viggle"),request("image"),request("i2v",image_path="../asset"),
                     request(seconds=20),request(longform=dict(follow=True)),request(control=True),
                     request("ref2v",refs=dict(videos=[{}],images=[]))]:
            with self.assertRaises(ValueError):
                jobs.resolve(body)

    def test_default_and_auto_resolve_before_review(self):
        default=cloud.options(dict(provider="colab"),"viggle")
        self.assertEqual(default["gpu"],"A100")
        self.assertEqual(default["minutes"],120)
        self.assertEqual(cloud.options(dict(provider="colab",minutes=65),"viggle")["minutes"],65)
        with self.assertRaises(ValueError):cloud.options(dict(provider="colab",minutes=121),"viggle")
        for provider in ("runpod","modal"):
            self.assertEqual(cloud.options(dict(provider=provider),"t2v")["minutes"],45)
        self.assertIs(default["high_ram"],True)
        self.assertNotIn("high_ram",cloud.options(dict(provider="runpod"),"t2v"))
        with self.assertRaises(ValueError):cloud.options(dict(provider="colab",high_ram=False),"viggle")
        body=request()
        body["cloud"]["gpu"]="auto"
        plan=cloud.prepare(body,jobs.media)
        self.assertEqual(plan["cloud"]["gpu"],"A100")
        self.assertEqual(cloud.consume(plan["ticket"])[0]["cloud"]["gpu"],"A100")
        body=request()
        body["cloud"]["gpu"]="H100"
        with self.assertRaisesRegex(ValueError,"H100.*A100"):cloud.prepare(body,jobs.media)
        self.assertFalse(cloud.PENDING)
        self.assertEqual(colab_account.choose("auto",dict(connected=True,eligible=["H100","A100"])),"A100")
        self.assertEqual(colab_account.choose("auto",dict(connected=True,eligible=["H100"])),"H100")
        for gpu in ["G4","L4"]:
            self.assertEqual(colab_account.choose("auto",dict(connected=True,eligible=[gpu])),gpu)
        for gpus in (None,[],["V5E1"],["T4"]):
            with self.assertRaises(ValueError):colab_account.choose("auto",dict(connected=True,eligible=gpus))

    def test_gpu_options_follow_client_and_account(self):
        from types import SimpleNamespace as NS
        import sys
        result=dict(currentBalance=199.84,consumptionRateHourly=0,assignmentsCount=0,
                    eligibleGpus=["T4","L4","A100","G4","H100","V5E1","other"],ineligibleGpus=["H100"])
        with patch.dict(sys.modules,{"colab_cli.client":NS(TUN_ENDPOINT="/tun/m")}):
            info=colab_account.query(NS(colab_domain="https://example.invalid",_issue_request=lambda *a,**kw:result))
        self.assertEqual(info["eligible"],["A100","G4","L4"])
        self.assertEqual(colab_account.choose("auto",info),"A100")
        with self.assertRaisesRegex(ValueError,"H100"):colab_account.choose("H100",info)
        for gpu in colab_account.SUPPORTED:
            cfg=cloud.options({"provider":"colab","gpu":gpu},"viggle")
            self.assertEqual(cfg["high_ram"],gpu=="A100")
            self.assertEqual(cloud.options(cfg,"viggle"),cfg)
            self.assertFalse(colab_account.valid_shape(gpu,None))
            self.assertFalse(colab_account.valid_shape(gpu,"UNKNOWN"))
        self.assertFalse(colab_account.valid_shape("T4","STANDARD"))
        for req in [dict(gpu="T4"),dict(gpu="T4",high_ram=True),dict(gpu="A100",fallback=True,backups=["T4"])]:
            with self.assertRaises(ValueError):cloud.options(dict(provider="colab",**req),"viggle")

    def test_shape_comes_from_the_correct_server_assignment(self):
        from types import SimpleNamespace as NS
        entry=lambda ep,shape:NS(endpoint=ep,accelerator=NS(value="A100"),machine_shape=NS(name=shape))
        state=NS(store=NS(get=lambda _:entry("my-vm","HIGH_RAM")),client=NS(
            list_assignments=lambda:[entry("other-vm","HIGH_RAM"),entry("my-vm","STANDARD")]))
        self.assertEqual(colab_account.runtime(state,"sg")["shape"],"STANDARD")
        state.client.list_assignments=lambda:[entry("other-vm","HIGH_RAM")]
        self.assertIsNone(colab_account.runtime(state,"sg")["shape"])

    def test_targeted_release_checks_endpoint_and_verifies_absence(self):
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        records=[NS(endpoint="other"),NS(endpoint="ours")]
        unassign=Mock(side_effect=lambda name:records.pop(1))
        state=NS(store=NS(get=Mock(return_value=records[1]),remove=Mock()),
                 client=NS(list_assignments=lambda:list(records),unassign=unassign))
        target=colab_account.identity("ours")
        self.assertTrue(colab_account.release(state,"sg",colab_account.identity("other"))["mismatch"])
        unassign.assert_not_called()
        self.assertTrue(colab_account.release(state,"sg",target)["released"])
        unassign.assert_called_once_with("ours")
        state.store.remove.assert_called_once_with("sg")
        state.store.get.return_value=None
        self.assertTrue(colab_account.release(state,"sg",target)["absent"])
        unassign.assert_called_once()
        self.assertEqual(records[0].endpoint,"other")
        unassign.side_effect=None
        with patch.object(colab_account.time,"sleep"):
            self.assertFalse(colab_account.release(state,"sg",colab_account.identity("other"))["released"])

    def test_manual_release_only_while_idle_and_confirmed(self):
        item=dict(name="sg"+"2"*12,identity="b"*64,gpu="A100",cache=False)
        colab_lease.save(item,"ready")
        body={"name":item["name"]}
        with patch.object(cloud,"colab_query",return_value={"connected":True,"released":False}) as query:
            for bad in [{"name":"sg"+"3"*12},dict(body,all=True),{}]:
                with self.assertRaises(ValueError):server.release_colab(bad)
            server.tasks["k"]=dict(colab=True,status="queued")
            with self.assertRaisesRegex(ValueError,"排队"):server.release_colab(body)
            server.tasks["k"]["status"]="cancelled"
            server.running["k"]=object()
            with self.assertRaisesRegex(ValueError,"排队"):server.release_colab(body)
            server.running.clear()
            with colab_lease.exclusive():
                with self.assertRaisesRegex(ValueError,"正在使用"):server.release_colab(body)
            query.assert_not_called()
            with self.assertRaisesRegex(ValueError,"未确认释放"):server.release_colab(body)
            self.assertEqual(colab_lease.read()["state"],"check")
            self.assertFalse(server.colab_busy())
            query.return_value={"connected":True,"released":True}
            self.assertTrue(server.release_colab(body)["ok"])
            query.assert_called_with("release",item["name"],item["identity"])
            self.assertIsNone(colab_lease.read())

    def test_read_only_web_probe_accepts_only_an_exact_supported_target(self):
        body=dict(ref="a"*64,gpu="A100")
        info=dict(body,shape="HIGH_RAM",endpoint="hidden",token="hidden")
        with patch.object(cloud,"web_query",return_value=dict(runtime=info)) as query:
            for invalid in (None,{},dict(body,gpu="T4"),dict(body,ref="invalid"),dict(body,exec="pass")):
                with self.assertRaises(ValueError):cloud.probe_web_runtime(invalid)
            query.assert_not_called()
            self.assertEqual(cloud.probe_web_runtime(body),dict(body,ready=True,shape="HIGH_RAM"))
            query.assert_called_once_with("probe",body["ref"],"A100")
            for changes in (dict(gpu="L4"),dict(ref="b"*64),dict(shape="UNKNOWN")):
                query.return_value=dict(runtime=dict(info,**changes))
                with self.assertRaises(ValueError):cloud.probe_web_runtime(body)

    def test_allocation_recovery_only_for_latest_colab_job_in_this_instance(self):
        with patch.object(server,"tasks",{}) as tasks:
            self.assertIsNone(server.failed_colab_allocation())
            tasks["failed"]=dict(colab=True,status="error",allocation_failed=True)
            tasks["local"]=dict(status="done")
            self.assertEqual(server.failed_colab_allocation(),"failed")
            tasks["new"]=dict(colab=True,status="queued")
            self.assertIsNone(server.failed_colab_allocation())
            tasks["new"].update(status="error",allocation_failed=False)
            self.assertIsNone(server.failed_colab_allocation())

    def test_web_options_and_inventory(self):
        import colab_web
        from types import SimpleNamespace as NS
        entry=lambda ep,gpu,shape:NS(endpoint=ep,accelerator=NS(value=gpu),machine_shape=NS(name=shape),
            runtime_proxy_info=NS(url="https://example.invalid",token="private"))
        pool=[entry("local","A100","HIGH_RAM"),entry("browser","L4","STANDARD"),
              entry("unusable","T4","STANDARD"),entry("cpu","NONE","STANDARD")]
        state=NS(client=NS(list_assignments=lambda:pool),store=NS(list=lambda:{"test":pool[0]}))
        result=colab_web.dispatch(state,["list"])
        self.assertNotIn("private",str(result))
        self.assertNotIn("example.invalid",str(result))
        self.assertEqual([(x["gpu"],x["compatible"]) for x in result["runtimes"]],[("L4",True),("T4",False)])
        ref=colab_account.identity("browser")
        self.assertEqual(colab_web.target(state,ref,"L4")[0]["ref"],ref)
        with self.assertRaises(colab_web.Unavailable):colab_web.target(state,ref,"G4")
        with self.assertRaises(colab_web.Unavailable):colab_web.target(state,colab_account.identity("local"),"A100")
        with self.assertRaises(colab_web.Unavailable):colab_web.target(state,colab_account.identity("unusable"),"T4")
        for cfg in [dict(provider="colab",web=ref,gpu="L4"),dict(provider="colab",keep=True,web=ref,gpu="auto"),
                    dict(provider="colab",keep=True,web="../test",gpu="G4"),
                    dict(provider="colab",keep=True,web=ref,gpu="L4",reuse="sg"+"0"*12),
                    dict(provider="modal",web=ref,gpu="H100")]:
            with self.assertRaises(ValueError):cloud.options(cfg,"t2v")

    def test_browser_a100_mismatch_exception_is_scoped(self):
        from types import SimpleNamespace as NS
        import colab_web
        card=NS(endpoint="example",accelerator=NS(value="A100"),machine_shape=NS(name="STANDARD"))
        state=NS(client=NS(list_assignments=lambda:[card]),store=NS(list=lambda:{}))
        info=colab_web.dispatch(state,["list"])["runtimes"][0]
        self.assertTrue(info["compatible"] and info["confirm_ram"])
        cfg=dict(provider="colab",gpu="A100",web=info["ref"],keep=True)
        self.assertFalse(colab_web.matches(cfg,info))
        cfg.update(web_ram_confirmed=True)
        self.assertTrue(colab_web.matches(cloud.options(cfg,"viggle"),info))
        self.assertFalse(colab_web.matches(cfg,dict(info,ref="3"*64)))
        self.assertFalse(colab_account.valid_shape("A100","STANDARD"))
        for invalid in [dict(provider="colab",gpu="A100",web_ram_confirmed=True),
                        dict(cfg,gpu="T4"),dict(cfg,web_ram_confirmed=1),dict(cfg,provider="modal")]:
            with self.assertRaises(ValueError):cloud.options(invalid,"viggle")

    def test_web_kernel_binding_keeps_browser_alive(self):
        import colab_web,sys,io
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        p=NS(url="https://runtime.invalid",token="private")
        item=NS(endpoint="browser",accelerator=NS(value="L4"),machine_shape=NS(name="STANDARD"),runtime_proxy_info=p)
        inventory=Mock(return_value=[item])
        state=NS(client=NS(list_assignments=inventory),store=NS(list=lambda:{}))
        args=[colab_account.identity("browser"),"L4"]
        manager=Mock()
        kernel=dict(id="existing",name="python3",execution_state="busy")
        manager.return_value.list_kernels.return_value=[kernel]
        run=Mock()
        run.return_value.execute_code.return_value=[]
        files=Mock()
        with patch.dict(sys.modules,{"jupyter_kernel_client.manager":NS(KernelHttpManager=manager),
                        "colab_cli.runtime":NS(ColabRuntime=run),"colab_cli.contents":NS(ContentsClient=files),
                        "colab_cli.state":NS(SessionState=NS)}),patch.object(sys,"stdin",io.StringIO("pass")):
            manager.return_value.list_kernels.side_effect=TimeoutError("private address")
            with self.assertRaisesRegex(colab_web.Unavailable,"^initializing$"):
                colab_web.dispatch(state,["probe",*args])
            manager.return_value.list_kernels.side_effect=None
            run.assert_not_called()
            files.assert_not_called()
            with self.assertRaisesRegex(colab_web.Unavailable,"busy"):
                colab_web.dispatch(state,["probe",*args])
            kernel["execution_state"]="idle"
            self.assertTrue(colab_web.dispatch(state,["probe",*args])["connected"])
            run.assert_not_called()
            colab_web.dispatch(state,["exec",*args,"--timeout","120"])
            run.assert_called_once_with(p.url,p.token,kernel_id="existing")
            run.return_value.stop.assert_called_once_with(shutdown_kernel=False)
            for bad in ("../unexpected","sg-work","source.mp4"):
                with self.assertRaises(colab_web.Unavailable):
                    colab_web.dispatch(state,["upload",*args,"transfer.bin",bad])
            files.return_value.upload.assert_not_called()
            name="sg-"+16*"f"+"-in-0.bin"
            colab_web.dispatch(state,["upload",*args,"transfer.bin",name])
            files.return_value.upload.assert_called_once_with("transfer.bin",name)
            inventory.return_value=[]
            with self.assertRaisesRegex(colab_web.Unavailable,"expired"):
                colab_web.dispatch(state,["upload",*args,"transfer.bin",name])
            self.assertEqual(files.return_value.upload.call_count,1)

    def test_runtime_option_scoped_to_workbench(self):
        self.assertFalse(cloud.options({"provider":"colab"},"t2v")["keep"])
        for invalid in [dict(provider="colab",keep=1),dict(provider="colab",keep=True,reuse="mine"),
                        dict(provider="runpod",keep=True),dict(provider="colab",keep=True,profile="pi4")]:
            with self.assertRaises(ValueError):cloud.options(invalid,"t2v")

    def test_review_is_single_use(self):
        with self.assertRaises(ValueError):
            server.submit(request())
        plan = cloud.prepare(request(),jobs.media)
        self.assertFalse(server.active())
        self.assertEqual(plan["cloud"]["gpu"],"A100")
        key = server.submit(None,ticket=plan["ticket"])["job_id"]
        self.assertTrue(server.tasks[key]["cloud"])
        with self.assertRaises(ValueError):
            server.submit(None,ticket=plan["ticket"])
        history = json.loads((self.root/key/"job.json").read_text())
        self.assertEqual(history["seed"],plan["seed"])
        self.assertEqual(history["cloud_render"]["steps"],4)
        self.assertNotIn("ticket",history)
        self.assertNotIn("cloud",history)
        self.assertTrue(server.cancel(key))
        self.assertEqual(server.active(),[])

    def test_expired_ticket(self):
        plan = cloud.prepare(request(),jobs.media)
        with patch.object(cloud.time,"monotonic",return_value=float("inf")):
            with self.assertRaises(ValueError):
                cloud.consume(plan["ticket"])

    @unittest.skipUnless(shutil.which("ffmpeg"),"needs FFmpeg")
    def test_packet_scope_and_changed_photo(self):
        key = "a"*32+".png"
        path = self.root/key
        pipeline.ff("-f","lavfi","-i","color=blue:s=192x128","-frames:v","1",path)
        raw = request("ref2v",refs=dict(images=[key],videos=[],audios=[]),ignored_file="/private/other.mov")
        plan = cloud.prepare(raw,jobs.media)
        body,_ = cloud.consume(plan["ticket"])
        spec = jobs.resolve(body)
        cloud.package(spec,body["_photos"],self.root)
        with zipfile.ZipFile(self.root/"input.zip") as z:
            self.assertEqual(set(z.namelist()),{"worker.py","cuda_diagnostics.py","job.json","ref0.png"})
            data = z.read("job.json").decode()
            for word in [key,".gguf","/private","token","other.mov"]:
                self.assertNotIn(word,data)
            self.assertEqual(json.loads(data)["profile"],"ref4")
        path.write_bytes(b"changed")
        tmp = self.root/"second"
        tmp.mkdir()
        with self.assertRaisesRegex(ValueError,"改变"):
            cloud.package(spec,body["_photos"],tmp)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs FFmpeg")
    def test_download_and_gallery(self):
        body = request()
        plan = cloud.prepare(body,jobs.media)
        key = server.submit(None,ticket=plan["ticket"])["job_id"]
        _,body = server.waiting.get_nowait()
        folder = self.root/key
        real = pipeline.run
        def fake(args,*a,**kw):
            if not any(str(x).endswith("cloud_bridge.py") for x in args):
                return real(args,*a,**kw)
            tmp = Path(args[-1])
            with zipfile.ZipFile(tmp/"input.zip") as z:
                job = json.loads(z.read("job.json"))
            self.assertEqual(job["frames"],39)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=192x128:rate=24",
                "-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","1.625","-c:v","libx264","-c:a","aac",
                str(tmp/"result.mp4")],check=True)
        with patch.object(pipeline,"run",side_effect=fake):
            jobs.work(body,folder)
        server.tasks[key]["status"]="done"
        server.release_holds(server.tasks[key])
        self.assertEqual(server.history()["items"][0]["name"],key+".mp4")
        video,duration,audio = pipeline.probe(folder/"video.mp4")
        self.assertTrue(audio)
        self.assertEqual((int(video["nb_frames"]),duration),(24,1.))
        self.assertFalse(list(folder.glob(".cloud-*")))

    def test_invalid_download_stays_out_of_gallery(self):
        spec = jobs.resolve(request())
        with patch.object(pipeline,"run"):
            with self.assertRaisesRegex(ValueError,"下载结果"):
                cloud.render(spec,{},self.root)
        self.assertFalse((self.root/"video.mp4").exists())

    def test_remote_packet_rejects_unexpected_files(self):
        path = self.root/"invalid.zip"
        with zipfile.ZipFile(path,"w") as z:
            z.writestr("../outside","bad")
        with self.assertRaises(ValueError):
            cloud_payload.render_packet(base64.b64encode(path.read_bytes()),False,10)


class ColabTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.identity="d"*64
        self.calls = []
        self.gpu = "A100"
        self.assigned = "A100"
        self.eligible = ["A100"]
        self.shape = "HIGH_RAM"
        self.error = "a secret which should be suppressed"
        self.fail = ""
        self.cfg = dict(gpu="A100",cache=False,provider="colab",rate=0,minutes=45)
        async def fake(cli,action,*args,**kw):
            if action=="-IB":
                action=args[1]
                if action=="new":
                    args=("-s",args[2],"--gpu",args[3])+(("--high-mem",) if args[3]=="A100" else ())
                if action in ("shape","release"):args=("-s",*args[2:])
            self.calls.append((action,args))
            if action=="new":
                if action==self.fail:return 0,json.dumps(self.error)
                return 0,json.dumps(dict(status="created",identity=self.identity))
            if action==self.fail:
                return 1,self.error
            if action=="usage":
                return 0,json.dumps(dict(balance=120.03,connected=True,eligible=self.eligible,hourly=1.32,assignments=1,active=["T4"]))
            if action=="shape":
                return 0,json.dumps(dict(connected=True,gpu=self.assigned,shape=self.shape,identity=self.identity))
            if action=="release":
                self.assertEqual(args[2],self.identity)
                return 0,json.dumps(dict(connected=True,released=True))
            if action=="exec":
                compile(kw["code"],"colab","exec")
                return 0,("SG_GPU NVIDIA "+self.gpu if "SG_GPU" in kw["code"] else "SG_RESULT_OK")
            return 0,""
        for item in [patch.object(pipeline,"RUNTIME",Path(self.tmp.name)),
                     patch.object(bridge,"command",side_effect=fake),
                     patch.object(bridge,"REPORT",dict(released=False)),patch.object(bridge,"stage")]:
            item.start()
            self.addCleanup(item.stop)

    async def test_reuse_requires_matching_identity_and_shape(self):
        cfg=dict(self.cfg,profile="workbench",keep=True)
        with patch("colab_transfer.transfer") as transfer:
            await bridge.colab(cfg)
            held=colab_lease.public()
            self.assertEqual(held["state"],"ready")
            self.assertNotIn("identity",held)
            self.assertEqual(colab_lease.path().stat().st_mode & 0o777,0o600)
            self.assertTrue(bridge.REPORT["retained"])
            self.eligible=[]  # A held GPU may be the only slot.
            cfg.update(reuse=held["name"])
            await bridge.colab(cfg)
            self.assertEqual(bridge.REPORT["allocation"],"reused")
            self.assertEqual(transfer.await_count,2)
            actions=[a for a,_ in self.calls]
            self.assertEqual(actions.count("new"),1)
            self.assertEqual(actions.count("shape"),2)
            self.assertEqual(actions.count("exec"),2)
            self.assertFalse(set(actions)&{"stop","release"})
            self.assertEqual({args[1] for action,args in self.calls if action!="usage"},{held["name"]})
            self.identity="c"*64
            with self.assertRaisesRegex(bridge.Failure,"标识已变化"):await bridge.colab(cfg)
            self.identity="d"*64
            self.shape="STANDARD"
            with self.assertRaisesRegex(bridge.Failure,"High-RAM"):await bridge.colab(cfg)
            self.assertEqual(transfer.await_count,2)
            self.assertFalse(set(a for a,_ in self.calls)&{"stop","release"})
            self.assertEqual(colab_lease.public(),held)
            colab_lease.clear(colab_lease.read())
            with self.assertRaisesRegex(bridge.Failure,"重新提交"):await bridge.colab(cfg)
            self.assertEqual([a for a,_ in self.calls].count("new"),1)

    async def test_keep_cancellation_and_error_release_only_our_environment(self):
        cfg=dict(self.cfg,profile="workbench",keep=True)
        for exc in [asyncio.CancelledError(),bridge.Failure("download failed")]:
            with patch("colab_transfer.transfer",side_effect=exc):
                with self.assertRaises(type(exc)):await bridge.colab(cfg)
            self.assertTrue(bridge.REPORT["released"])
            self.assertFalse(bridge.REPORT["retained"])
            self.assertIsNone(colab_lease.read())
            self.assertEqual(self.calls[-2],("release",("-s",bridge.REPORT["session"],self.identity)))

    async def test_keep_cleanup_failure_preserves_manual_control(self):
        self.fail="release"
        cfg=dict(self.cfg,profile="workbench",keep=True)
        with patch("colab_transfer.transfer",side_effect=bridge.Failure("cleanup")):
            with self.assertRaisesRegex(bridge.Failure,"cleanup"):await bridge.colab(cfg)
        self.assertFalse(bridge.REPORT["released"])
        self.assertEqual(colab_lease.public()["state"],"check")
        with self.assertRaisesRegex(bridge.Failure,"手动释放"):await bridge.colab(cfg)
        self.assertEqual([a for a,_ in self.calls].count("new"),1)

    async def test_allocation_uses_job_deadline_and_reports_wait(self):
        original=asyncio.wait
        steps=[]
        async def still_waiting(tasks,timeout):
            steps.append(timeout)
            if len(steps)<5:return set(),set(tasks)
            return await original(tasks,timeout=timeout)
        with patch("asyncio.wait",side_effect=still_waiting):
            await bridge.colab(self.cfg)
        self.assertEqual(steps,[30]*5)
        self.assertEqual([a for a,_ in self.calls].count("new"),1)
        self.assertEqual(sum("等待分配" in c.args[0] for c in bridge.stage.call_args_list),4)

    async def test_all_colab_cards_allocate_and_reuse(self):
        for gpu,device in [("G4","RTX PRO 6000 Blackwell Server Edition"),("L4","L4"),("H100","H100 80GB HBM3")]:
            with self.subTest(gpu=gpu),patch("colab_transfer.transfer") as transfer:
                self.calls.clear()
                self.assigned=gpu
                self.eligible=[gpu]
                self.gpu=device+"\nSG_MEMORY 24576 51200"
                self.shape="STANDARD"
                cfg=dict(self.cfg,gpu=gpu,profile="workbench",keep=True)
                await bridge.colab(cfg)
                held=colab_lease.read()
                self.assertEqual(held["gpu"],gpu)
                self.assertFalse(bridge.REPORT["high_ram_requested"])
                self.assertFalse(bridge.REPORT["high_ram_verified"])
                self.assertEqual(bridge.REPORT["vram_mib"],24576)
                self.assertEqual(bridge.REPORT["ram_mib"],51200)
                await bridge.colab(dict(cfg,reuse=held["name"]))
                self.assertEqual(transfer.await_count,2)
                flags=[args[2:] for action,args in self.calls if action=="new"]
                self.assertEqual(flags,[("--gpu",gpu)])
                colab_lease.clear(held)

    async def test_g4_rejects_wrong_device_before_upload(self):
        self.assigned="G4"
        self.eligible=["G4"]
        self.shape="STANDARD"
        self.gpu="RTX 6000 Ada Generation"
        with self.assertRaisesRegex(bridge.Failure,"型号与请求不符"):
            await bridge.colab(dict(self.cfg,gpu="G4"))
        self.assertNotIn("upload",[a for a,_ in self.calls])
        self.assertTrue(bridge.REPORT["released"])

    async def test_503_only_suggests_eligible_cards_never_substitutes(self):
        self.fail="new"
        self.eligible=["G4","T4","A100","L4"]
        self.error=dict(status="unavailable",http=503,phase="allocate",private="private details")
        with self.assertRaisesRegex(bridge.Failure,"HTTP 503.*G4 / L4") as captured:
            await bridge.colab(self.cfg)
        self.assertNotIn("private",str(captured.exception))
        self.assertEqual(bridge.REPORT["allocation_http"],503)
        self.assertEqual([a for a,_ in self.calls].count("new"),1)
        self.assertNotIn("upload",[a for a,_ in self.calls])

    async def test_three_503s_summarize_all_attempts_without_upload(self):
        self.fail="new"
        self.eligible=["A100","G4","L4","T4"]
        self.error=dict(status="unavailable",http=503,phase="allocate",api_status="UNAVAILABLE",private="hidden")
        cfg=dict(self.cfg,profile="workbench",fallback=True,backups=["G4","L4"])
        with patch("asyncio.sleep"),self.assertRaisesRegex(bridge.Failure,"A100 / G4 / L4.*HTTP 503.*网页连接"):
            await bridge.colab(cfg)
        attempts=bridge.REPORT["attempts"]
        self.assertEqual([a["gpu"] for a in attempts],["A100","G4","L4"])
        self.assertEqual([a["api_status"] for a in attempts],["UNAVAILABLE"]*3)
        self.assertNotIn("hidden",str(attempts))
        self.assertNotIn("upload",[a for a,_ in self.calls])
        self.assertIsNone(colab_lease.read())

    async def test_one_notebook_fallback_only_on_confirmed_nonallocation(self):
        cfg=dict(self.cfg,profile="workbench",fallback=True,backups=["G4","L4"],keep=True)
        self.eligible=["T4","A100","L4","G4"]
        self.gpu=self.assigned="L4"
        self.shape="STANDARD"
        old=bridge.command
        seen=[]
        async def attempt(*args,**kw):
            if args[1]=="-IB" and args[3]=="new":
                seen.append((args[4],args[5],args[6],args[7]))
                if args[5]!="L4":
                    return 0,json.dumps(dict(status="unavailable",http=503,phase="allocate"))
            return await old(*args,**kw)
        with patch.object(bridge,"command",side_effect=attempt),patch("colab_transfer.transfer") as transfer:
            await bridge.colab(cfg)
            self.assertEqual(transfer.await_args.args[1]["gpu"],"L4")
            self.assertEqual([r[1] for r in seen],["A100","G4","L4"])
            self.assertEqual(len({(r[0],r[2]) for r in seen}),1)
            self.assertEqual([r[3] for r in seen],["first","next","next"])
            self.assertEqual(bridge.REPORT["gpu"],"L4")
            self.assertEqual(colab_lease.read()["gpu"],"L4")
            await bridge.colab(cfg)
            self.assertEqual(len(seen),3)
            self.assertEqual(bridge.REPORT["allocation"],"reused")

    async def test_late_a100_found_by_g4_lookup_is_retained_as_a100(self):
        self.eligible=["A100","G4"]
        old=bridge.command
        async def late(*args,**kw):
            if args[1]=="-IB" and args[3]=="new":
                if args[5]=="A100":
                    return 0,json.dumps(dict(status="unavailable",phase="allocate",http=503,post_seconds=30.1))
                return 0,json.dumps(dict(status="created",gpu="A100",identity=self.identity,recovered=True))
            return await old(*args,**kw)
        with patch.object(bridge,"command",side_effect=late),patch("colab_transfer.transfer") as transfer,patch("asyncio.sleep"):
            await bridge.colab(dict(self.cfg,profile="workbench",fallback=True,backups=["G4"],keep=True))
            self.assertEqual(transfer.await_args.args[1]["gpu"],"A100")
            self.assertEqual(colab_lease.read()["gpu"],"A100")
            self.assertTrue(bridge.REPORT["high_ram_verified"])
            self.assertEqual(bridge.REPORT["attempts"][0]["post_seconds"],30.1)
            self.assertEqual(bridge.REPORT["attempts"][1]["recovered_gpu"],"A100")

    async def test_retry_after_and_unapproved_hardware_stop_without_upload(self):
        self.fail="new"
        self.eligible=["A100","G4"]
        for result in (dict(status="unavailable",phase="allocate",http=503,retry_after=60),
                       dict(status="created",gpu="T4",recovered=True,identity=self.identity),
                       dict(status="created",gpu="G4",recovered=False,identity=self.identity)):
            self.calls.clear()
            self.error=result
            with self.assertRaises(bridge.Failure):
                await bridge.colab(dict(self.cfg,profile="workbench",fallback=True,backups=["G4"]))
            actions=[a for a,_ in self.calls]
            self.assertEqual(actions.count("new"),1)
            self.assertNotIn("upload",actions)

    async def test_ambiguous_or_limited_attempt_never_tries_backup(self):
        self.eligible=["A100","G4"]
        self.fail="new"
        for status,code in (("unknown",503),("unknown",504),("rejected",412),("rejected",429)):
            self.calls.clear()
            self.error=dict(status=status,http=code,phase="allocate")
            with self.assertRaises(bridge.Failure):
                await bridge.colab(dict(self.cfg,profile="workbench",fallback=True,backups=["G4"]))
            self.assertEqual([a for a,_ in self.calls].count("new"),1)
            self.assertNotIn("upload",[a for a,_ in self.calls])

    async def test_web_binds_only_reviewed_runtime_never_creates_or_releases(self):
        cfg=dict(self.cfg,profile="workbench",web="a"*64,keep=True,gpu="L4")
        target=dict(ref=cfg["web"],gpu="L4",shape="STANDARD")
        original=bridge.command
        calls=[]
        async def fake(*args,**kw):
            if args[-1]=="usage":return await original(*args,**kw)
            self.assertTrue(str(args[2]).endswith("colab_web.py"))
            self.assertEqual(args[4:6],(cfg["web"],"L4"))
            calls.append(args[3])
            if args[3]=="probe":return 0,json.dumps(dict(runtime=target))
            if args[3]=="exec":return 0,"SG_GPU NVIDIA L4"
            raise AssertionError("Unexpected remote operation")
        with patch.object(bridge,"command",side_effect=fake),patch("colab_transfer.transfer") as transfer:
            await bridge.colab(cfg)
            self.assertEqual(bridge.REPORT["allocation"],"web_attached")
            self.assertIsNone(bridge.REPORT["released"])
            self.assertFalse(colab_lease.read())
            transfer.side_effect=asyncio.CancelledError()
            with self.assertRaises(asyncio.CancelledError):await bridge.colab(cfg)
            target["ref"]="f"*64
            with self.assertRaisesRegex(bridge.Failure,"网页环境"):await bridge.colab(cfg)
            self.assertEqual(transfer.await_count,2)
            self.assertEqual(calls,["probe","exec","probe","exec","probe"])
            self.assertIsNone(colab_lease.read())

    async def test_web_high_ram_confirmation_separate_from_api_verification(self):
        cfg=dict(self.cfg,profile="workbench",web="b"*64,keep=True)
        info=dict(ref=cfg["web"],gpu="A100",shape="STANDARD")
        original=bridge.command
        async def mock(*args,**kw):
            if args[-1]=="usage":return await original(*args,**kw)
            if args[3]=="probe":return 0,json.dumps(dict(runtime=info))
            if args[3]=="exec":return 0,"SG_GPU NVIDIA A100-SXM4-40GB\nSG_MEMORY 40960 85504"
            raise AssertionError("Unexpected command")
        with patch.object(bridge,"command",side_effect=mock),patch("colab_transfer.transfer") as transfer:
            with self.assertRaisesRegex(bridge.Failure,"网页环境"):await bridge.colab(cfg)
            transfer.assert_not_awaited()
            await bridge.colab(dict(cfg,web_ram_confirmed=True))
            transfer.assert_awaited_once()
            self.assertFalse(bridge.REPORT["high_ram_verified"])
            self.assertTrue(bridge.REPORT["web_ram_confirmed"])
            self.assertEqual(bridge.REPORT["machine_shape"],"STANDARD")
            self.assertEqual(bridge.REPORT["ram_mib"],85504)
            self.assertTrue(bridge.REPORT["retained"])

    async def test_scoped_session(self):
        await bridge.colab(self.cfg)
        self.assertEqual([a for a,b in self.calls],["usage","new","shape","exec","upload","exec","download","stop","usage"])
        ids = {args[1] for action,args in self.calls if action!="usage"}
        self.assertEqual(ids,{bridge.REPORT["session"]})
        self.assertTrue(bridge.REPORT["released"])

    async def test_high_ram_required_before_any_media_or_drive(self):
        self.shape="STANDARD"
        with self.assertRaisesRegex(bridge.Failure,"High-RAM"):
            await bridge.colab(dict(self.cfg,cache=True))
        self.assertEqual([a for a,_ in self.calls],["usage","new","shape","stop","usage"])
        self.assertIn("--high-mem",self.calls[1][1])
        self.assertEqual(bridge.REPORT["machine_shape"],"STANDARD")
        self.assertFalse(bridge.REPORT["high_ram_verified"])
        self.assertTrue(bridge.REPORT["released"])

    async def test_no_confirmation_of_ram_aborts_cleanly(self):
        self.shape=None
        from unittest.mock import AsyncMock
        with patch.object(bridge.asyncio,"sleep",new=AsyncMock()):
            with self.assertRaisesRegex(bridge.Failure,"High-RAM"):
                await bridge.colab(self.cfg)
        self.assertEqual([a for a,_ in self.calls],["usage","new","shape","shape","shape","stop","usage"])
        self.assertTrue(bridge.REPORT["released"])

    async def test_ineligible_before_allocation(self):
        with self.assertRaisesRegex(bridge.Failure,"H100.*A100"):
            await bridge.colab(dict(self.cfg,gpu="H100"))
        self.assertEqual([a for a,b in self.calls],["usage"])
        self.assertIsNone(bridge.REPORT["released"])
        self.assertEqual(bridge.REPORT["allocation"],"not_requested")

    async def test_known_rejections_never_stop(self):
        self.fail="new"
        for rc,error in [(400,"[colab] Backend rejected accelerator 'A100'. You may not have quota or entitlement"),
                         (412,"[colab] Allocation refused (precondition failed). This can mean too many active sessions.")]:
            self.calls.clear()
            self.error=dict(status="rejected",http=rc,private=error+" private endpoint")
            with self.assertRaisesRegex(bridge.Failure,"HTTP "+str(rc)) as message:
                await bridge.colab(self.cfg)
            self.assertNotIn("private",str(message.exception))
            if rc==412:self.assertIn("T4",str(message.exception))
            self.assertEqual([a for a,b in self.calls],["usage","new"])
            self.assertEqual(self.calls[-1][1][-3:],("--gpu","A100","--high-mem"))
            self.assertEqual(bridge.REPORT["allocation_http"],rc)
            self.assertIsNone(bridge.REPORT["released"])
            self.assertEqual(bridge.REPORT["allocation"],"rejected")

    async def test_ambiguous_failure_still_cleans_named_session(self):
        self.fail="new"
        self.error=dict(status="unknown",timeout=True,private="credential")
        with self.assertRaisesRegex(bridge.Failure,"超时"):
            await bridge.colab(self.cfg)
        self.assertEqual([a for a,b in self.calls],["usage","new","stop","usage"])
        self.assertEqual(self.calls[1][1][0:2],self.calls[2][1])
        self.assertEqual(bridge.REPORT["allocation"],"unknown")

    async def test_wrong_gpu_stops_before_upload(self):
        self.gpu="T4"
        with self.assertRaises(bridge.Failure):
            await bridge.colab(self.cfg)
        self.assertEqual([a for a,b in self.calls],["usage","new","shape","exec","stop","usage"])

    async def test_failure_and_credentials(self):
        self.fail="download"
        with self.assertRaises(bridge.Failure) as error:
            await bridge.colab(self.cfg)
        self.assertNotIn("secret",str(error.exception))
        self.assertTrue(bridge.REPORT["released"])

    async def test_cancellation_releases_own_session(self):
        original = bridge.command
        ready = asyncio.Event()
        async def wait(cli,action,*args,**kw):
            if action=="upload":
                ready.set()
                await asyncio.sleep(60)
            return await original(cli,action,*args,**kw)
        with patch.object(bridge,"command",side_effect=wait):
            task = asyncio.create_task(bridge.colab(self.cfg))
            await asyncio.wait_for(ready.wait(),1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(bridge.REPORT["released"])

    async def test_release_failure_is_visible(self):
        self.fail="stop"
        await bridge.colab(self.cfg)
        self.assertFalse(bridge.REPORT["released"])
        self.assertEqual([a for a,b in self.calls].count("stop"),2)

    async def test_timeout_waits_for_assignment_then_stops(self):
        original = bridge.command
        assigned = []
        async def slow(cli,action,*args,**kw):
            if action=="-IB" and args[1]=="new":
                await asyncio.sleep(.05)
                assigned.append(True)
            if action=="stop":
                self.assertTrue(assigned)
            return await original(cli,action,*args,**kw)
        with patch.object(bridge,"command",side_effect=slow):
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(bridge.colab(self.cfg),.025)
        self.assertTrue(bridge.REPORT["released"])
        self.assertNotIn("upload",[a for a,b in self.calls])

    async def test_runpod_cancel(self):
        from unittest.mock import MagicMock, AsyncMock
        job = MagicMock(pod_id="demo")
        job.wait.aio = AsyncMock(side_effect=asyncio.CancelledError)
        job.cancel.aio = AsyncMock()
        task = MagicMock()
        task.spawn.aio = AsyncMock(return_value=job)
        with patch.object(bridge,"pod_task",return_value=task),patch.object(bridge,"remote_input",return_value="test"):
            with self.assertRaises(asyncio.CancelledError):
                await bridge.runpod_job(dict(self.cfg,provider="runpod",gpu="H200"))
        job.cancel.aio.assert_awaited_once()
        self.assertTrue(bridge.REPORT["released"])

    async def test_modal_shutdown_on_timeout(self):
        from unittest.mock import MagicMock, AsyncMock
        app,fn = MagicMock(),MagicMock()
        call = MagicMock(object_id="demo")
        call.get.aio = AsyncMock(side_effect=asyncio.TimeoutError)
        call.cancel.aio = AsyncMock()
        fn.spawn.aio = AsyncMock(return_value=call)
        with patch.object(bridge,"modal_task",return_value=(app,fn)),patch.object(bridge,"remote_input",return_value="test"):
            with self.assertRaises(asyncio.TimeoutError):
                await bridge.modal_job(dict(self.cfg,provider="modal",gpu="H200"))
        call.cancel.aio.assert_awaited_once_with(terminate_containers=True)
        app.run.aio.return_value.__aexit__.assert_awaited_once()
        self.assertTrue(bridge.REPORT["released"])
