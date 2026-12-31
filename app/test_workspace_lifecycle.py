"""Real filesystem locks; disposable media and mocked cloud/Trash calls."""
import base64
import io
import json
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import image_models
import jobs
import materials
import pipeline
import studio_server as server
import work_hold


class Workspace(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.history=self.root/"outputs/Stargate"
        self.history.mkdir(parents=True)
        self.source="20261231-000001-00000001.mp4"
        self.work=self.history/self.source[:-4]
        self.work.mkdir()
        (self.work/"video.mp4").write_bytes(b"preview")
        (self.work/"job.json").write_text('{"mode":"t2v"}')
        (self.root/"StargateTrash").touch()
        for p in (patch.multiple(server,ROOT=self.root,HISTORY=self.history,tasks={},running={},source_of={},waiting=queue.Queue()),
                  patch.multiple(pipeline,HISTORY=self.history,BIN=self.root/"renderer"),
                  patch.object(jobs,"HISTORY",self.history),patch.object(image_models,"HISTORY",self.history)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda:[server.release_holds(t) for t in server.tasks.values()])

    def submit(self):
        with patch.object(jobs,"resolve",return_value=dict(mode="metal_scale",backend="metal_scale")):
            return server.submit(dict(params=dict(mode="metal_scale",source_video=self.source)))["job_id"]

    def test_queue_protects_source_from_second_window_without_shared_python_state(self):
        job=self.submit()
        self.assertTrue(work_hold.writing(self.history/job))
        with patch.multiple(server,tasks={},running={},source_of={}), \
             patch.object(work_hold,"legacy_busy",return_value=False),patch.object(server.sp,"run") as trash:
            with self.assertRaisesRegex(ValueError,"被使用"):server.trash_work(self.source)
            trash.assert_not_called()
        self.assertTrue(server.cancel(job))
        self.assertFalse(work_hold.writing(self.history/job))
        with work_hold.hold(self.work,exclusive=True):pass

    def test_process_exit_releases_claim_and_does_not_leave_stale_markers(self):
        script="""import sys
from pathlib import Path
import work_hold
with work_hold.hold(Path(sys.argv[1]),exclusive=True):
    print("ready",flush=True)
    sys.stdin.read()
"""
        with subprocess.Popen([sys.executable,"-B","-c",script,self.work],cwd=Path(__file__).parent,
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
            try:
                self.assertEqual(p.stdout.readline(),b"ready\n")
                self.assertTrue(work_hold.writing(self.work))
                with self.assertRaises(ValueError):self.submit()
            finally:p.stdin.close()
        self.assertFalse(work_hold.writing(self.work))
        self.assertFalse(server.tasks)

    def test_locked_image_not_considered_interrupted(self):
        (self.work/"job.json").write_text('{"mode":"image","prompt":"test"}')
        with patch.object(work_hold,"legacy_busy",return_value=False):
            with work_hold.hold(self.work,exclusive=True):
                self.assertIsNone(image_models.unfinished())
            self.assertEqual(image_models.unfinished()["job_id"],self.work.name)

    def test_cancel_pending_through_cleanup_and_status_is_serializable(self):
        job=self.submit()
        server.tasks[job].update(status="running",cloud=True,provider="hyperstack")
        process=server.running[job]=Mock()
        process.poll.return_value=None
        with patch.object(threading,"Timer"):
            reply=server.Handler.api(NS(command="POST",headers={}),"cancel/"+job,{})
        self.assertEqual(reply,dict(ok=True,pending=True))
        process.terminate.assert_called_once()
        self.assertEqual(server.job_status(job)["status"],"cancelling")
        self.assertIn(job,server.active())
        self.assertEqual(server.log_focus()["status"],"cancelling")
        self.assertNotIn("_hold",json.dumps(server.job_status(job)))
        with self.assertRaises(ValueError),work_hold.hold(self.work,exclusive=True):pass
        server.running.pop(job)
        server.release_holds(server.tasks[job])
        self.assertEqual(server.job_status(job)["status"],"cancelled")

    def test_unknown_job_status_is_not_an_owned_generation_failure(self):
        missing=server.job_status("20261231-123456-f00dbabe")
        self.assertEqual(missing["status"],"unavailable")
        self.assertIs(missing["owned"],False)
        self.assertFalse(server.tasks)
        key=self.submit()
        self.assertIs(server.job_status(key)["owned"],True)
        self.assertEqual(server.job_status(key)["status"],"queued")

    def test_legacy_worker_guard_is_scoped_to_project(self):
        cmd=f"124 Python -ISBu {self.root}/old.app/Contents/Resources/jobs.py {self.history}/20261231-000002-00000002"
        with patch.object(work_hold.sys,"platform","darwin"),patch.object(work_hold.subprocess,"run",return_value=NS(stdout=cmd)):
            self.assertTrue(work_hold.legacy_busy(self.history,self.work.name,source=True))
            self.assertFalse(work_hold.legacy_busy(self.root/"other",self.work.name,source=True))

    def test_slow_planning_does_not_own_status_lock(self):
        def resolve(body):
            result=[]
            def try_guard():
                acquired=server.guard.acquire(timeout=.2)
                result.append(acquired)
                if acquired:server.guard.release()
            thread=threading.Thread(target=try_guard)
            thread.start()
            thread.join()
            self.assertEqual(result,[True])
            raise ValueError("test plan")
        with patch.object(jobs,"resolve",side_effect=resolve),self.assertRaisesRegex(ValueError,"test plan"):
            server.submit(dict(params=dict(mode="t2v")))

    def test_import_twenty_indexed_files_and_removed_duplicate(self):
        folder=self.root/"uploads"
        folder.mkdir()
        lib=materials.Library(folder)
        def add(n):return lib.receive(io.BytesIO(bytes([n])),1,"png")
        with patch.object(materials,"room"),patch.object(lib,"sync",wraps=lib.sync) as sync:
            rows=[add(i) for i in range(20)]
            self.assertEqual(len(lib.list()["items"]),20)
            self.assertLessEqual(sync.call_count,2)
            self.assertTrue(add(1)["duplicate"])
            (folder/rows[1]["path"]).unlink()
            self.assertFalse(add(1)["duplicate"])
            self.assertEqual(len(lib.list()["items"]),20)

    @unittest.skipUnless(shutil.which("ffmpeg",path=pipeline.CLEAN["PATH"]),"Needs FFmpeg")
    def test_thumbnail_routes_are_scoped_and_do_not_return_the_full_file(self):
        name="1"*32+".png"
        art=self.work/"image.png"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc=s=1024x768","-frames:v","1",art],
                       env=pipeline.CLEAN,check=True)
        shutil.copyfile(art,self.root/name)
        def get(key):return server.Handler.api(NS(command="GET"),key,{})
        with patch.object(jobs,"UPLOADS",self.root):
            for key in ("asset-cover/"+name,"still-cover/"+self.work.name+".png"):
                thumb=get(key)
                self.assertTrue(base64.b64decode(thumb["jpeg"]).startswith(b"\xff\xd8"))
            for bad in ("asset-cover/../../a.png","still-cover/../"+name):
                with self.assertRaises(ValueError):get(bad)
            self.assertEqual(art.read_bytes(),(self.root/name).read_bytes())
