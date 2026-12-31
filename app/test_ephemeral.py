"""Synthetic mounts and SSH jobs only: no remote host, sudo, GPU or downloads."""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import ssh_runner as r
import ssh_node, deepinfra_ssh as transport


class Storage(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        mask=os.umask(0o077);os.umask(mask);self.addCleanup(os.umask,mask)
        self.mount=Path(temp.name).resolve()
        self.mount.chmod(0o700)
        self.dev=self.mount.stat().st_dev
        self.data=self.mount/"data"
        p=patch.object(r,"EPHEMERAL",self.mount);p.start();self.addCleanup(p.stop)

    @contextlib.contextmanager
    def mounted(self):
        # Exercise real directory-fd I/O on synthetic data, not /ephemeral
        # or a real block device. Mount validation has separate tests.
        def opened():return os.open(self.mount,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW),"/dev/test-fixture",self.dev
        with patch.object(r,"mounted_ephemeral",side_effect=opened),patch.object(r.os.path,"ismount",return_value=True):
            yield

    def test_missing_mount_never_creates_root_directory(self):
        with patch.object(r.os.path,"ismount",return_value=False),patch.object(r.os,"mkdir") as mkdir:
            with self.assertRaisesRegex(r.Stop,"ephemeral_mount"):r.ephemeral_status(True)
            mkdir.assert_not_called()
        self.assertFalse(self.data.exists())

    def test_wrong_device_or_bind_mount_fail_closed(self):
        for result in ("/dev/fixture "+str(self.mount)+" /wrong", "/not-a-block "+str(self.mount)+" /"):
            with patch.object(r.os.path,"ismount",return_value=True),patch.object(r.sp,"check_output",return_value=result):
                with self.assertRaisesRegex(r.Stop,"ephemeral_volume"):r.ephemeral_status(True)
        self.assertFalse(self.data.exists())

    def test_fresh_user_mount_preflight_is_readonly_and_setup_idempotent(self):
        with self.mounted(),patch.object(r.sp,"run") as sudo:
            before=r.ephemeral_status()
            self.assertFalse(before["ready"])
            self.assertFalse(self.data.exists())
            self.assertTrue(r.ephemeral_status(True)["ready"])
            self.assertEqual(stat.S_IMODE(self.data.stat().st_mode),0o700)
            file=self.data/"fixture";file.write_text("retain")
            inode=self.data.stat().st_ino
            self.assertTrue(r.ephemeral_status(True)["ready"])
            self.assertEqual(self.data.stat().st_ino,inode)
            self.assertEqual(file.read_text(),"retain")
            sudo.assert_not_called()

    def test_reject_symlink_not_private_and_unwritable_without_fix(self):
        other=self.mount/"other";other.mkdir(mode=0o700)
        self.data.symlink_to(other,target_is_directory=True)
        with self.mounted(),patch.object(r.sp,"run") as sudo:
            with self.assertRaisesRegex(r.Stop,"ephemeral_dir"):r.ephemeral_status(True)
            self.assertTrue(self.data.is_symlink())
            self.data.unlink()
            self.data.mkdir(mode=0o755);self.data.chmod(0o755)
            with self.assertRaisesRegex(r.Stop,"ephemeral_dir"):r.ephemeral_status(True)
            self.assertEqual(stat.S_IMODE(self.data.stat().st_mode),0o755)
            self.data.chmod(0o700)
            real_access=os.access
            with patch.object(r.os,"access",side_effect=lambda p,*a,**kw:False if Path(p)==self.data else real_access(p,*a,**kw)):
                with self.assertRaisesRegex(r.Stop,"ephemeral_dir"):r.ephemeral_status(True)
            sudo.assert_not_called()

    def test_wrong_owner_no_chown(self):
        self.data.mkdir(mode=0o700)
        real_stat=os.stat
        def other_owner(path,*args,**kwargs):
            s=real_stat(path,*args,**kwargs)
            if path=="data" and kwargs.get("dir_fd") is not None:
                return SimpleNamespace(st_mode=s.st_mode,st_uid=os.getuid()+1,st_dev=s.st_dev)
            return s
        with self.mounted(),patch.object(r.os,"stat",side_effect=other_owner),patch.object(r.sp,"run") as sudo:
            with self.assertRaisesRegex(r.Stop,"ephemeral_dir"):r.ephemeral_status(True)
            sudo.assert_not_called()
        self.assertEqual(self.data.stat().st_uid,os.getuid())

    def test_admin_owned_mount_missing_dir_sudo_check_only_until_confirmed(self):
        real_access=os.access
        def access(path,*args,**kw):return False if Path(path)==self.mount else real_access(path,*args,**kw)
        calls=[]
        def fake_sudo(argv,**kw):
            calls.append(argv)
            self.assertEqual(argv[0:2],["/usr/bin/sudo","-n"])
            self.assertTrue(any("SUDO_UID" in x for x in argv))
            if "-l" not in argv:self.data.mkdir(mode=0o700)
            return SimpleNamespace(returncode=0)
        # Fake the readonly parent; any attempted privileged setup is mocked,
        # never run sudo during a test.
        with self.mounted(),patch.object(r.os,"access",side_effect=access),patch.object(r.sp,"run",side_effect=fake_sudo):
            with patch.object(r.sp,"run",return_value=SimpleNamespace(returncode=1)):
                with self.assertRaisesRegex(r.Stop,"ephemeral_setup"):r.ephemeral_status()
                self.assertFalse(self.data.exists())
            self.assertFalse(r.ephemeral_status()["ready"])
            self.assertEqual(calls[0][:4],["/usr/bin/sudo","-n","-l","--"])
            self.assertFalse(self.data.exists())
            self.assertTrue(r.ephemeral_status(True)["ready"])
            self.assertEqual(calls[1][:3],["/usr/bin/sudo","-n","--"])

    def test_no_disk_after_preflight_blocks_before_upload(self):
        home=self.mount/"home";home.mkdir(mode=0o700)
        req=dict(size=1,seconds=300,index=0,uuid="gpu",gpu="A100",cache=True,storage="magi")
        card=dict(uuid="gpu",index=0,gpu="A100",driver=580)
        messages=[]
        with patch.object(r,"read_request",return_value=req),patch.object(r,"inventory",return_value={"cards":[card]}), \
             patch.object(r.Path,"home",return_value=home),patch.object(r.signal,"signal"),patch.object(r.signal,"alarm"), \
             patch.object(r,"ephemeral_status",side_effect=r.Stop("ephemeral_mount")) as check, \
             patch.object(r,"receive_job") as receive,patch.object(r,"send",side_effect=messages.append):
            with self.assertRaisesRegex(r.Stop,"ephemeral_mount"):r.serve()
            check.assert_called_once_with(prepare=True)
            receive.assert_not_called()
            self.assertEqual(messages,["SG_CLEANED"])
        self.assertFalse(list((home/".cache/stargate-ssh-v1").glob("job-*")))

    def test_concurrent_remote_job_blocks_setup(self):
        home=self.mount/"home";home.mkdir(mode=0o700)
        cache=home/".cache/stargate-ssh-v1";cache.mkdir(parents=True,mode=0o700)
        req=dict(size=1,seconds=300,index=0,uuid="gpu",gpu="A100",cache=True,storage="magi")
        card=dict(uuid="gpu",index=0,gpu="A100",driver=580)
        with (cache/"render.lock").open("w") as locked:
            fcntl.flock(locked,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch.object(r,"read_request",return_value=req),patch.object(r,"inventory",return_value={"cards":[card]}), \
                 patch.object(r.Path,"home",return_value=home),patch.object(r.signal,"signal"),patch.object(r.signal,"alarm"), \
                 patch.object(r,"ephemeral_status") as check,patch.object(r,"receive_job") as receive:
                with self.assertRaisesRegex(r.Stop,"busy"):r.serve()
                check.assert_not_called();receive.assert_not_called()


class Protocol(unittest.TestCase):
    def test_packet_and_review_select_storage_without_user_path(self):
        bf16={"base":{"file":"diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors"}}
        for spec,packet,kind in (({"magi":True},{"magi2":True},"magi"),
                                 ({"magi_refine":.2},{"parts":[{"magi_input":"input0.mp4"}]},"magi"),
                                 ({"weights":bf16},{"weights":bf16},"bf16"),({},{},"")):
            self.assertEqual(ssh_node.storage_kind(spec),kind)
            self.assertEqual(r.packet_storage(packet),kind)

    def test_storage_error_and_cleanup_before_any_upload(self):
        class MockChannel:
            contents=io.BytesIO(b"SG_CLEANED\nSG_ERROR ephemeral_mount\n")
            def exec_command(self,cmd):pass
            def sendall(self,buf):self.header=json.loads(buf)
            def makefile(self,*a):return self.contents
        with tempfile.TemporaryDirectory() as tmp:
            before=os.getcwd();os.chdir(tmp)
            try:
                Path("input.zip").write_bytes(b"fixture")
                c=transport.Connection("hyperstack")
                c.channel=MockChannel();report={}
                with patch.object(c,"connect",return_value=contextlib.nullcontext()),patch.object(c,"exchange") as upload:
                    with self.assertRaisesRegex(transport.Error,"未挂载"):
                        c.transfer(dict(link={"target":{"fingerprint":"pinned"},"uuid":"id"},cache=True,minutes=5,
                                        index=0,gpu="A100",storage="magi"),lambda _:None,None,report)
                    upload.assert_not_called()
                    self.assertEqual(c.channel.header["storage"],"magi")
                    self.assertEqual(report["remote_cleanup"],"confirmed")
            finally:os.chdir(before)

    def test_setup_errors_only_forward_fixed_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            import sys,threading
            script="print('SG_STAGE failed MAGI2_CODE',flush=True);raise SystemExit('private remote diagnostic')"
            with patch.object(r,"send") as send:
                with self.assertRaisesRegex(r.Stop,"magi_setup_code"):
                    r.launch([sys.executable,"-c",script],Path(tmp),os.environ.copy(),threading.Event(),"magi_setup")
                self.assertNotIn("private remote diagnostic",str(send.call_args_list))


class Installer(unittest.TestCase):
    def test_partial_environment_no_ready_marker_and_cached_verify_no_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            data=base/"data";runtime=data/"stargate-magi2";models=data/"models/MAGI-2"
            runtime.mkdir(parents=True,mode=0o700);models.mkdir(parents=True,mode=0o700)
            (runtime/"ComfyUI/.git").mkdir(parents=True)
            (runtime/"ComfyUI/custom_nodes/EasyMAGI2/.git").mkdir(parents=True)
            (runtime/"ComfyUI/requirements.txt").write_text("fixture\n")
            (runtime/"ComfyUI/custom_nodes/EasyMAGI2/requirements.txt").write_text("fixture2\n")
            # Only this disposable fixture rewrites the fixed Linux path.
            script=base/"magi_install.sh"
            script.write_text(Path(r.__file__).with_name("magi_install.sh").read_text().replace("/ephemeral/data",str(data)))
            binpath=base/"bin";binpath.mkdir()
            py=runtime/"env/bin/python";py.parent.mkdir(parents=True)
            calls=base/"python-calls"
            py.write_text("""#!/bin/bash
printf '%s\\n' "$*" >> "$FIXTURE_CALLS"
if [[ "$*" = *"pip install"* && "$FAIL_REQUIREMENTS" = yes ]]; then
 exit 1
fi
if [[ "$*" = *"pip freeze"* ]];then echo fixture==1;fi
exit 0
""");py.chmod(0o700)
            git=binpath/"git"
            git.write_text("""#!/bin/bash
dest="$2";shift 2
if [[ "$dest" = *EasyMAGI2 ]];then
 url=https://github.com/FX-FeiHou/ComfyUI-FeiHou-Easy-MAGI2.git
 sha=8e9e5071d0f1359a78bb9d9f0d9f6d7134fe6cba
else
 url=https://github.com/Comfy-Org/ComfyUI.git
 sha=efec4b05cdedf766eaa4cb76135dc22fc35a6a48
fi
case "$1" in
 remote) echo "$url";;
 rev-parse) if [[ "$BAD_SHA" = yes ]];then echo bad;else echo "$sha";fi;;
 diff) exit 0;;
 *) exit 99;; # never fetch or initialize a repository in this fixture
esac
""");git.chmod(0o700)
            env=dict(os.environ,PATH=str(binpath)+":"+os.environ["PATH"],FIXTURE_CALLS=str(calls),
                     FAIL_REQUIREMENTS="yes",BAD_SHA="no")
            def run(*args):
                return subprocess.run(["/bin/bash",str(script),*args],env=env,capture_output=True,text=True,timeout=8)
            failed=run()
            self.assertNotEqual(failed.returncode,0)
            self.assertIn("SG_STAGE failed MAGI2_REQUIREMENTS",failed.stdout)
            self.assertFalse((runtime/"requirements-installed.txt").exists())
            models.rmdir()
            missing=run("--verify")
            self.assertNotEqual(missing.returncode,0)
            self.assertIn("SG_STAGE failed MAGI2_PATHS",missing.stdout)
            models.mkdir(mode=0o700)
            env["FAIL_REQUIREMENTS"]="no"
            done=run()
            self.assertEqual(done.returncode,0,done.stdout+done.stderr)
            self.assertTrue((runtime/"requirements-installed.txt").is_file())
            calls.write_text("")
            self.assertEqual(run("--verify").returncode,0)
            self.assertNotIn("pip install",calls.read_text())
            env["BAD_SHA"]="yes"
            self.assertNotEqual(run("--verify").returncode,0)
            self.assertNotEqual(run().returncode,0) # refuses to overwrite changed checkout
            self.assertTrue((runtime/"requirements-installed.txt").is_file())
