"""Read-only capacity admission and scratch/cache routing; no GPU or network."""
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import types
import unittest
from unittest.mock import Mock,patch

import cloud, colab_workbench as wb, cuda_weights as weights, deepinfra_ssh as transport
import ssh_node, ssh_runner as runner

REV="a"*40
SHA=hashlib.sha256(b"abc").hexdigest()
ITEM=dict(repo="public/fixture",revision=REV,file="weights/base.safetensors",size=3,sha256=SHA)


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        mask=os.umask(0o077);os.umask(mask);self.addCleanup(os.umask,mask)
        self.mount=self.root/"mount";self.mount.mkdir(mode=0o700)
        self.data=self.mount/"data";self.data.mkdir(mode=0o700)
        self.home=self.root/"home";self.home.mkdir(mode=0o700)
        self.legacy=self.home/".cache/stargate-ssh-v1/models"
        self.legacy.mkdir(parents=True,mode=0o700)
        self.legacy.parent.chmod(0o700)
        self.workspace=self.data/"stargate-ssh-v1"
        self.rows=runner.capacity_manifest({"base":ITEM})
        for p in (patch.object(runner,"EPHEMERAL",self.mount),patch.object(Path,"home",return_value=self.home)):
            p.start();self.addCleanup(p.stop)

    @contextlib.contextmanager
    def mounted(self):
        # Only a synthetic directory, genuine directory-fd operations.
        def opened():return os.open(self.mount,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW),"/dev/fixture",self.mount.stat().st_dev
        with patch.object(runner,"mounted_ephemeral",side_effect=opened),patch.object(runner.os.path,"ismount",return_value=True):
            yield

    def test_manifest_counts_model_vae_and_derived_encoder_and_validates_paths(self):
        catalog=wb.CATALOG
        chosen={key:catalog[name] for key,name in {"base":"h3_still","video":"h3_still_vae","clip":"vision_iq2","text_iq2":"text_iq2","default_clip":"default_clip"}.items()}
        rows=runner.capacity_manifest(chosen)
        self.assertEqual(sum(r["size"] for r in rows),sum(x["size"] for x in chosen.values()))
        self.assertEqual(len(rows),5)
        self.assertEqual(runner.capacity_manifest({"one":ITEM,"two":ITEM}),self.rows)
        for bad in ([dict(path="../escape",size=1)],[dict(path="/system",size=1)],
                    [dict(path=REV+"/a",size=-1)],[dict(path=REV,size=1,members=["../x"])]):
            with self.assertRaisesRegex(runner.Stop,"packet"):runner.validate_capacity(bad)

    def test_routes_hyperstack_standard_not_deepinfra_or_native(self):
        for provider,expected in (("hyperstack","workspace"),("deepinfra_ssh","")):
            spec=dict(cloud={"provider":provider},weights={"base":ITEM})
            self.assertEqual(ssh_node.storage_kind(spec),expected)
        self.assertEqual(ssh_node.storage_kind(dict(cloud={"provider":"hyperstack"},weights={"base":ITEM},tela={"model":"native"})),"")
        self.assertEqual(ssh_node.storage_kind(dict(cloud={"provider":"hyperstack"},magi=True)), "magi")

    def test_readonly_preflight_legacy_complete_sizes_and_cache_off(self):
        old=self.legacy/self.rows[0]["path"];old.parent.mkdir(parents=True,mode=0o700);old.write_bytes(b"abc")
        with self.mounted():
            info,where=runner.workspace_status(self.rows,True,1024)
            self.assertEqual(info["reusable"],3)
            self.assertEqual(info["required"],29*(1<<30)+2048)
            self.assertEqual(where,self.workspace)
            self.assertFalse(where.exists())
            cold,_=runner.workspace_status(self.rows,False,1024)
            self.assertEqual(cold["required"],info["required"]+3)
            self.assertTrue(old.is_file());self.assertEqual(old.read_bytes(),b"abc")

    def test_root_disk_only_diagnostic_does_not_choose_or_create_volume(self):
        from deepinfra_ssh import ERRORS
        data={"blockdevices":[{"name":"vda","type":"disk","mountpoints":[None],"children":[
            {"name":"vda1","type":"part","mountpoints":["/"]}]}]}
        with patch.object(runner.sp,"check_output",return_value=json.dumps(data)),patch.object(runner.os.path,"ismount",return_value=False),patch.object(runner.os,"mkdir") as make:
            with self.assertRaisesRegex(runner.Stop,"ephemeral_no_device"):runner.workspace_status(self.rows,True)
            make.assert_not_called()
        data["blockdevices"].append({"name":"vdb","type":"disk","mountpoints":[None]})
        with patch.object(runner.sp,"check_output",return_value=json.dumps(data)):
            self.assertEqual(runner.missing_ephemeral_reason(),"ephemeral_mount")
        with patch.object(runner.sp,"check_output",side_effect=OSError("unavailable")):
            self.assertEqual(runner.missing_ephemeral_reason(),"ephemeral_mount")
        self.assertIn("没有独立临时盘",ERRORS["ephemeral_no_device"])

    def test_missing_mount_wrong_owner_or_link_never_creates_cache(self):
        with patch.object(runner.os.path,"ismount",return_value=False):
            with self.assertRaisesRegex(runner.Stop,"ephemeral_mount"):runner.workspace_status(self.rows,True)
        self.assertFalse(self.workspace.exists())
        self.workspace.symlink_to(self.legacy,target_is_directory=True)
        with self.mounted(),patch.object(runner.os,"mkdir") as make:
            with self.assertRaisesRegex(runner.Stop,"ephemeral_dir"):runner.workspace_status(self.rows,True,prepare=True)
            make.assert_not_called()
        self.assertTrue(self.workspace.is_symlink())

    def test_insufficient_space_prevents_upload_and_is_actionable(self):
        with self.mounted(),patch.object(runner.os,"fstatvfs",return_value=types.SimpleNamespace(f_bavail=5,f_frsize=1<<30)),patch.object(runner,"send") as send:
            info,_=runner.workspace_status(self.rows,True)
            self.assertGreater(info["required"],info["free"])
            self.assertFalse(self.workspace.exists())
            with self.assertRaisesRegex(runner.Stop,"workspace_space"):runner.check_workspace(self.rows,True,1)
            self.assertTrue(any("disk need " in str(c) and "free 5.0 GiB" in str(c) for c in send.call_args_list))

    def test_render_workspace_under_lock_no_home_packet_cache_or_migration(self):
        card={"gpu":"A100","uuid":"fixture","index":0,"driver":570}
        req=dict(storage="workspace",capacity=self.rows,size=3,seconds=300,index=0,uuid="fixture",gpu="A100",cache=True)
        self.workspace.mkdir(mode=0o700)
        self.workspace.joinpath("models").mkdir(mode=0o700)
        locations=[]
        def render(req,job,work,storage,card,**kw):
            locations.append((work,storage,kw))
            self.assertEqual(work.parent,self.workspace)
            self.assertEqual(storage,self.workspace if req["cache"] else work)
            self.assertEqual(kw["legacy_cache"],self.legacy)
            self.assertEqual(kw["legacy_env"],self.legacy.parent)
        with patch.object(runner,"read_request",return_value=req),patch.object(runner,"inventory",return_value={"cards":[card]}), \
             patch.object(runner.signal,"signal"),patch.object(runner.signal,"alarm"),patch.object(runner,"check_workspace",return_value=self.workspace), \
             patch.object(runner,"workspace_capacity",return_value={"free":100,"required":10}),patch.object(runner.os.path,"ismount",return_value=True), \
             patch.object(runner,"receive_job",return_value={"weights":{"base":ITEM}}),patch.object(runner,"retire"),patch.object(runner,"render",side_effect=render), \
             patch.object(runner,"send_result"),patch.object(runner,"send"):
            runner.serve()
            req["cache"]=False
            runner.serve()
        self.assertEqual(len(locations),2)
        self.assertFalse(list(self.workspace.glob("job-*")))
        self.assertFalse(list(self.legacy.parent.glob("job-*")))

    def test_disk_limited_legacy_venv_not_reinstalled_and_new_caches_stay_on_scratch(self):
        import sys
        self.workspace.mkdir(mode=0o700)
        work=self.workspace/"job-fixture";work.mkdir(mode=0o700)
        envname=f"h3-py{sys.version_info.major}{sys.version_info.minor}-cu128-291"
        old=self.legacy.parent/envname;old.mkdir(mode=0o700)
        (old/"bin").mkdir(mode=0o700)
        (old/"bin/python").write_bytes(b"verified fixture")
        (old/".torch-ready").touch()
        req=dict(storage="workspace",cache=True)
        calls=[]
        def create(run,work,envdir):
            self.assertEqual(envdir,self.workspace/envname)
            (envdir/"bin").mkdir(mode=0o700);(envdir/"bin/python").touch()
        def launch(args,cwd,env,abort,phase):
            calls.append(phase)
            self.assertEqual(Path(env["SG_MODEL_DIR"]),self.workspace/"models")
            self.assertEqual(Path(env["HF_HOME"]),work/"hf")
            self.assertEqual(Path(env["HF_XET_CACHE"]),work/"xet")
            self.assertEqual(Path(env["SG_LEGACY_MODEL_DIR"]),self.legacy)
        with patch.object(runner.os.path,"ismount",return_value=True),patch.object(runner,"monitor"), \
             patch.object(runner.shutil,"disk_usage",return_value=types.SimpleNamespace(free=6<<30)), \
             patch.object(runner,"create_environment",side_effect=create) as made,patch.object(runner,"launch",side_effect=launch):
            runner.render(req,{"weights":{"base":ITEM}},work,self.workspace,
                          {"driver":570,"uuid":"fixture"},legacy_cache=self.legacy,legacy_env=self.legacy.parent)
            made.assert_called_once()
        self.assertIn("inference",calls)
        self.assertEqual((old/"bin/python").read_bytes(),b"verified fixture")
        self.assertTrue((old/".torch-ready").is_file())
        self.assertTrue((self.workspace/envname/".torch-ready").is_file())

    def test_existing_remote_job_lock_prevents_directory_preparation(self):
        lock=self.legacy.parent/"render.lock"
        req=dict(storage="workspace",capacity=self.rows,size=3,seconds=300,index=0,uuid="fixture",gpu="A100",cache=True)
        card={"gpu":"A100","uuid":"fixture","index":0,"driver":570}
        with lock.open("w") as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch.object(runner,"read_request",return_value=req),patch.object(runner,"inventory",return_value={"cards":[card]}), \
                 patch.object(runner.signal,"signal"),patch.object(runner.signal,"alarm"),patch.object(runner,"check_workspace") as plan,patch.object(runner,"receive_job") as receive:
                with self.assertRaisesRegex(runner.Stop,"busy"):runner.serve()
                plan.assert_not_called();receive.assert_not_called()

    def test_capacity_failure_before_paid_confirmation(self):
        cfg={"provider":"hyperstack","cache":True}
        spec={"cloud":cfg,"weights":{"base":ITEM},"local_files":{}}
        result=types.SimpleNamespace(stdout=json.dumps({"ready":True,"free":5*(1<<30),"required":49*(1<<30),"total":40*(1<<30),"reusable":0,"reserve":9*(1<<30)}))
        with patch.object(ssh_node,"lookup",return_value={"target":{"address":"fixture.invalid","fingerprint":"fixture"}}),patch.object(ssh_node.subprocess,"run",return_value=result) as call:
            with self.assertRaisesRegex(ValueError,"剩余 5.0 GiB.*49.0 GiB"):ssh_node.storage_preflight(cfg,spec)
            payload=json.loads(call.call_args.kwargs["input"])
            self.assertEqual(payload["plan"]["kind"],"workspace");self.assertEqual(payload["plan"]["weights"],self.rows)
            self.assertNotIn("repo",str(payload["plan"]));self.assertNotIn("prompt",str(payload["plan"]))


class Cache(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.lower=self.root/"legacy";self.cache=self.root/"scratch"
        for path in (self.lower,self.cache):path.mkdir(mode=0o700)
        self.old=self.lower/REV/ITEM["file"];self.old.parent.mkdir(parents=True,mode=0o700)
        # mkdir(parents=True) may create the intermediate with 0755, still
        # user-owned, non-shared-writable and contained under the private root.
        self.old.write_bytes(b"abc")
        self.new=self.cache/REV/ITEM["file"]
        self.env=patch.dict(os.environ,{"SG_LEGACY_MODEL_DIR":str(self.lower),"SG_WORKSPACE_CACHE":"1","SG_CHECK_WEIGHT_SPACE":"1"})
        self.env.start();self.addCleanup(self.env.stop)
        self.download=Mock()
        def fetch(**kw):
            self.new.parent.mkdir(parents=True,exist_ok=True);self.new.write_bytes(b"abc")
        self.download.side_effect=fetch
        hub=types.SimpleNamespace(hf_hub_download=self.download,snapshot_download=Mock())
        p=patch.dict("sys.modules",huggingface_hub=hub);p.start();self.addCleanup(p.stop)
        p=patch.object(weights.shutil,"disk_usage",return_value=types.SimpleNamespace(free=100<<30));p.start();self.addCleanup(p.stop)

    def test_verified_legacy_reused_readonly_no_copy(self):
        self.assertEqual(weights.fetch({"base":ITEM},self.cache)["base"],str(self.old))
        self.download.assert_not_called();self.assertFalse(self.new.exists())
        self.assertEqual(self.old.read_bytes(),b"abc")

    def test_bad_checksum_legacy_does_not_overwrite_and_downloads_new_cache(self):
        self.old.write_bytes(b"bad")
        self.assertEqual(weights.fetch({"base":ITEM},self.cache)["base"],str(self.new))
        self.download.assert_called_once()
        self.assertFalse(self.download.call_args.kwargs["force_download"])
        self.assertEqual(self.old.read_bytes(),b"bad")
        self.assertEqual(self.new.read_bytes(),b"abc")

    def test_symlink_legacy_not_reused(self):
        external=self.root/"external";external.write_bytes(b"abc")
        self.old.unlink();self.old.symlink_to(external)
        self.assertEqual(weights.fetch({"base":ITEM},self.cache)["base"],str(self.new))
        self.download.assert_called_once();self.assertEqual(external.read_bytes(),b"abc")

    def test_insufficient_disk_precise_and_preserves_partial(self):
        self.old.unlink()
        partial=self.cache/"partial.incomplete";partial.write_bytes(b"prefix")
        with patch.object(weights.shutil,"disk_usage",return_value=types.SimpleNamespace(free=1)),patch.object(weights,"stage") as stage:
            with self.assertRaises(weights.WeightStorageError):weights.fetch({"base":ITEM},self.cache)
            self.download.assert_not_called()
            self.assertIn("disk need",str(stage.call_args_list))
        self.assertEqual(partial.read_bytes(),b"prefix")

    def test_download_failures_do_not_disclose_raw_exception_and_resume(self):
        self.old.unlink();partial=self.cache/"partial.incomplete";partial.write_bytes(b"prefix")
        for exc,kind in [(OSError(errno.ENOSPC,"private"),weights.WeightStorageError),
                         (TimeoutError("private"),weights.WeightNetworkError),
                         (RuntimeError("private diagnostic"),weights.WeightDownloadError)]:
            self.download.side_effect=exc
            with self.assertRaises(kind) as result:weights.fetch({"base":ITEM},self.cache)
            self.assertNotIn("private",str(result.exception))
            self.assertFalse(self.download.call_args.kwargs["force_download"])
            self.assertEqual(partial.read_bytes(),b"prefix")
        e=RuntimeError("private endpoint");e.response=types.SimpleNamespace(status_code=403)
        self.assertIsInstance(weights.download_error(e,self.cache,3),weights.WeightAccessError)
        e.response.status_code=404
        self.assertIsInstance(weights.download_error(e,self.cache,3),weights.WeightSourceError)


class Transport(unittest.TestCase):
    def test_preupload_capacity_stage_then_cleaned_reason_no_upload(self):
        class Channel:
            contents=io.BytesIO(b"SG_STAGE disk need 49.0 free 5.0 GiB\nSG_CLEANED\nSG_ERROR workspace_space\n")
            def exec_command(self,cmd):pass
            def sendall(self,buf):self.header=json.loads(buf)
            def makefile(self,*a):return self.contents
        with tempfile.TemporaryDirectory() as tmp:
            before=os.getcwd();os.chdir(tmp)
            try:
                Path("input.zip").write_bytes(b"fixture")
                c=transport.Connection("hyperstack");c.channel=Channel();report={};events=[]
                with patch.object(c,"connect",return_value=contextlib.nullcontext()),patch.object(c,"exchange") as upload:
                    with self.assertRaisesRegex(transport.Error,"剩余空间不足"):
                        c.transfer(dict(link={"target":{"fingerprint":"pinned"},"uuid":"id"},cache=True,minutes=5,index=0,gpu="A100",
                                        storage="workspace",capacity=runner.capacity_manifest({"base":ITEM})),lambda _:None,lambda *a:events.append(a),report)
                    upload.assert_not_called()
                self.assertEqual(report["remote_cleanup"],"confirmed")
                self.assertIn(b"disk need 49.0 free 5.0 GiB",events[0][0])
            finally:os.chdir(before)
