"""Only disposable media, with no cloud or real Trash calls."""
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch,Mock
import json,tempfile,threading,queue,unittest,time
import batch_jobs as jobs
import studio_server as s
import work_hold

class BatchTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        root=Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.path=root/"outputs/Stargate"
        self.path.mkdir(parents=True)
        self.stack.enter_context(patch.multiple(s,ROOT=root,HISTORY=self.path,tasks={},running={},source_of={},queue_paused=False,waiting=queue.Queue()))
        self.stack.enter_context(patch.object(s.j,"HISTORY",self.path))
        self.stack.enter_context(patch.multiple(s.j.g,HISTORY=self.path,BIN=root/"tool"))
        self.stack.enter_context(patch.object(work_hold,"legacy_busy",return_value=False))
        (root/"StargateTrash").touch()
    def make(self,i,mode="ref2v"):
        p=self.path/f"20261231-012345-{i:08x}";p.mkdir()
        (p/"job.json").write_text(json.dumps(dict(mode=mode,prompt="a scene",seed=123,
            model="weights",backend="cloud",cloud_render=dict(provider="hyperstack",gpu="H100",node_id="private"),encoder_path="/x",_photos="private")))
        return p
    def call(self,op,*items):
        return jobs.command(s,dict(action=op,items=[dict(id=k,status=status) for k,status in items]))["results"]
    def test_history(self):
        done,bad,stop,working,incomplete=[self.make(i) for i in range(5)]
        (done/"video.mp4").write_bytes(b"video")
        (bad/"render.log").write_text("STAGE test\nERROR interrupted\n")
        (stop/".cancelled").touch()
        with work_hold.hold(working,exclusive=True):
            items=jobs.listing(s)["items"]
            self.assertEqual({x["status"] for x in items},{"other","done","cancelled","error","unfinished"})
            self.assertNotIn("private",json.dumps(items))
            row=next(x for x in items if x["id"]==bad.name)
            self.assertEqual(row["error"],"interrupted")
            self.assertFalse(self.call("trash",(working.name,"other"))[0]["ok"])
            self.assertRaises(ValueError,jobs.retry_recipe,s,working.name)
        recipe=jobs.retry_recipe(s,bad.name)
        self.assertEqual(recipe["body"]["params"]["seed"],123)
        self.assertEqual(recipe["provider"],"hyperstack")
        self.assertNotIn("private",json.dumps(recipe))
        self.assertNotIn("encoder_path",json.dumps(recipe))
    def test_cancel_selected_and_reject_started_since_snapshot(self):
        x,y,z=[self.make(i).name for i in range(3)]
        s.tasks.update({x:dict(status="queued",image=False),y:dict(status="running",image=False,note="test"),z:dict(status="queued",image=False)})
        results=self.call("cancel",(x,"queued"),(y,"queued"))
        self.assertEqual([r["ok"] for r in results],[True,False])
        self.assertEqual(s.active(),[y,z])
        self.assertTrue((self.path/x/".cancelled").exists())
        self.assertFalse((self.path/z/".cancelled").exists())
    def test_trash_guard(self):
        bad=self.make(3);complete=self.make(4)
        (bad/"render.log").write_text("ERROR bad")
        (complete/"video.mp4").write_bytes(b"ok")
        with patch.object(s.sp,"run",return_value=SimpleNamespace(returncode=0,stderr="")) as run:
            r=self.call("trash",(bad.name,"error"),(complete.name,"error"))
            self.assertEqual([i["ok"] for i in r],[True,False])
            self.assertEqual(run.call_args.args[0][1:],["--record",bad.name])
            with work_hold.hold(complete):
                self.assertFalse(self.call("trash",(complete.name,"done"))[0]["ok"])
            self.assertEqual(run.call_count,1)
            self.assertTrue(self.call("trash",(complete.name,"done"))[0]["ok"])
            self.assertEqual(run.call_args.args[0][1:],[complete.name])
    def test_invalid_and_duplicate_ids(self):
        k=self.make(1).name
        s.tasks[k]=dict(status="queued",image=False)
        for bad in ("../foo",k,"x",k+"/"):
            self.assertRaises(ValueError,self.call,"cancel",(k,"queued"),(bad,"queued"))
        self.assertEqual(s.tasks[k]["status"],"queued")
        link=self.path/"20261231-012345-11111111";link.symlink_to(self.path/k)
        self.assertRaises(ValueError,jobs.retry_recipe,s,link.name)
    def test_dispatch_pauses_between_jobs(self):
        k=self.make(1).name
        s.tasks[k]=dict(status="queued",image=False)
        jobs.command(s,dict(action="pause",paused=True))
        self.assertIn("暂停",s.job_status(k)["waiting_for"])
        taken=threading.Event();started=threading.Event()
        def prepare(body):
            started.set()
            raise ValueError("test stop")
        class EndWorker(Exception):pass
        def get(**kw):
            if taken.is_set():raise EndWorker()
            taken.set()
            return k,{}
        def work():
            try:s.worker()
            except EndWorker:pass
        with patch.object(s.waiting,"get",side_effect=get),patch.object(s.waiting,"task_done"),patch.object(s.queue_renderer,"prepare",side_effect=prepare),patch.object(s.queue_renderer,"close"):
            t=threading.Thread(target=work,daemon=True);t.start()
            self.assertTrue(taken.wait(1));self.assertFalse(started.wait(.05))
            jobs.command(s,dict(action="pause",paused=False))
            t.join(2);self.assertFalse(t.is_alive())
            self.assertTrue(started.is_set())
            self.assertEqual(s.tasks[k]["status"],"error")
