"""Synthetic worker and poll loop: no models, media, GPU, or host queue."""
import io
import json
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import studio_server as server


class StepQueue(queue.Queue):
    """Run one loop of the real worker, leaving follow-ups queued."""
    def get(self,*args,**kwargs):
        if getattr(self,"paused",False):raise StopIteration
        self.paused=True
        return super().get(*args,**kwargs)


class Done:
    def __init__(self,cmd,**kwargs):
        self.stdin=io.StringIO()
        self.stdout=io.StringIO("STAGE 二采\n")
        self.returncode=0
        (Path(cmd[-1])/"video.mp4").write_bytes(b"original")
    def __enter__(self):return self
    def __exit__(self,*args):pass


class Relay(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.root=Path(tmp.name)
        self.addCleanup(tmp.cleanup)
        def resolve(request):
            p=request["params"]
            if p["mode"]=="viggle_2x":
                self.assertTrue((self.root/p["source_video"][:-4]/"video.mp4").is_file())
                return dict(mode="viggle_2x",backend="mps")
            return dict(mode="t2v",backend="metal",refine=p.get("refine"))
        for item in (patch.multiple(server,HISTORY=self.root,tasks={},running={},source_of={},waiting=StepQueue()),
                     patch.object(server.sp,"Popen",Done),
                     patch.object(server.j,"PY",Path(__file__)),
                     patch.object(server.j,"resolve",side_effect=resolve)):
            item.start()
            self.addCleanup(item.stop)

    def submit(self,enabled=True):
        body=dict(params=dict(mode="t2v",prompt="abc",refine=dict(ratio=2,strength=.3)))
        if enabled is not None:body["auto_relay"]=enabled
        return server.submit(body)["job_id"]

    def work(self):
        with self.assertRaises(StopIteration):server.worker()

    def test_once_at_tail_with_protected_source(self):
        parent=self.submit()
        others=[self.submit(False) for _ in range(7)]
        self.work()
        status=server.job_status(parent)
        self.assertEqual(status["status"],"done")
        child=status["relay_job"]
        server.queue_relay(parent)
        self.assertEqual(server.active(),others+[child])
        self.assertEqual(server.job_status(child)["ahead"],7)
        self.assertEqual(server.source_of[child],parent+".mp4")
        self.assertEqual(server.job_status(child)["relay_source"],parent)
        self.assertNotIn("auto_relay",json.loads((self.root/parent/"job.json").read_text()))
        self.assertEqual(json.loads((self.root/child/"job.json").read_text())["mode"],"viggle_2x")
        self.assertTrue(server.cancel(child))
        self.assertEqual(server.active(),others)
        self.assertEqual((self.root/parent/"video.mp4").read_bytes(),b"original")

    def test_automatic_face_repair_only_once(self):
        with patch.object(server.j,"resolve",return_value=dict(mode="ref2v",backend="metal",seconds=3)), \
             patch.object(server.assets,"receive",return_value=dict(path="guide.mp4")) as upload:
            body=dict(model="ref2va",auto_face=True,params=dict(mode="ref2v",refs=dict(images=["id.png"]),seed=42))
            parent=server.submit(body)["job_id"]
            self.assertNotIn("face_plan",server.job_status(parent))
            self.work()
            child=server.job_status(parent)["face_job"]
            server.queue_face(parent)
            upload.assert_called_once()
            self.assertEqual(server.active(),[child])
            record=json.loads((self.root/child/"job.json").read_text())
            self.assertEqual(record["ref_images"],["id.png"])
            self.assertEqual(record["face_target"],"largest")
            self.assertTrue(record["face_crop"])
            self.assertFalse("auto_face" in record)
            self.assertEqual((self.root/parent/"video.mp4").read_bytes(),b"original")

    def test_opt_in_required(self):
        k=self.submit(None)
        self.work()
        self.assertEqual(server.active(),[])
        self.assertNotIn("relay_job",server.job_status(k))
        for bad in (True,"yes",1):
            with self.subTest(flag=bad),self.assertRaises(ValueError):
                server.submit(dict(auto_relay=bad,params=dict(mode="t2v")))

    def test_failure_to_admit_keeps_parent_done_and_logs(self):
        k=self.submit()
        with patch.object(server.j,"PY",self.root/"not-installed"):self.work()
        result=server.job_status(k)
        self.assertEqual(result["status"],"done")
        self.assertIn("PyTorch",result["relay_error"])
        self.assertIn(result["relay_error"],(self.root/k/"render.log").read_text())
        self.assertEqual(server.active(),[])
        self.assertTrue((self.root/k/"video.mp4").exists())

    def test_cancel_no_relay(self):
        k=self.submit()
        server.cancel(k)
        self.work()
        self.assertEqual(server.job_status(k)["status"],"cancelled")
        self.assertEqual(list(server.tasks),[k])

    def test_failed_parent_no_relay(self):
        k=self.submit()
        with patch.object(server.sp,"Popen",side_effect=OSError("startup failed")):self.work()
        self.assertEqual(server.job_status(k)["status"],"error")
        self.assertEqual(list(server.tasks),[k])


class Client(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"node unavailable")
    def test_poll_and_opt_in(self):
        ui=Path(__file__).parent/"ui"
        workbench=(ui/"workbench.js").read_text()
        advanced=(ui/"advanced.js").read_text()
        poll=workbench[workbench.index("async function pollActiveJobs()"):workbench.index("function handleResult(")]
        request=advanced[advanced.index("  function requestRelay("):advanced.index("  function restore(")]
        script=request+poll+"""
        const state={activeJobs:['parent'],expertMode:true},relay={checked:true},$=()=>({hidden:false});
        const workspaceTools={progress(){}},document={getElementById(){return null}};
        const forgetVideoJob=id=>state.activeJobs.splice(state.activeJobs.indexOf(id),1);
        let labels=0;
        const addGenPlaceholder=()=>labels++,syncGenerateButton=()=>{},handleResult=()=>{},toast=()=>{};
        const api=async()=>({status:"done",relay_job:"child"});
        const p={refine:{ratio:2}};
        const first=requestRelay(p),second=requestRelay(p);
        Promise.all([pollActiveJobs(),pollActiveJobs()]).then(()=>
          console.log(JSON.stringify([first,second,labels,state.activeJobs])));
        """
        out=subprocess.check_output(["node"],input=script,text=True)
        self.assertEqual(json.loads(out),[True,False,1,["child"]])
