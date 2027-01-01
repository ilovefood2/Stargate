import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
import pipeline
import contextlib

from unittest.mock import patch

class Pipeline(unittest.TestCase):
    def test_lock(self):
        with tempfile.TemporaryDirectory() as work,patch.object(pipeline,"MODELS",Path(work)), \
                patch.object(pipeline,"host_model_lock_path",return_value=Path(work)/"host.lock"):
            def legacy():
                return subprocess.run(["/bin/zsh","-c","zmodload zsh/system; zsystem flock -t 0 -f lock .pih3.lock"],
                                      cwd=work,capture_output=True).returncode
            with pipeline.model_lock():
                self.assertNotEqual(legacy(),0)
            self.assertEqual(legacy(),0)

    @staticmethod
    def lock_process(root,home,legacy=None):
        env={**os.environ,"HOME":str(home)}
        env.pop("STARGATE_LEGACY_MODELS",None)
        if legacy is not None:env["STARGATE_LEGACY_MODELS"]=str(legacy)
        return subprocess.run([sys.executable,"-ISB","-c",
            "import sys;sys.path.insert(0,sys.argv[1]);import pipeline as g\n"
            "try:\n with g.model_lock(): print('ACQUIRED')\n"
            "except ValueError as e:\n print(str(e));sys.exit(2)",
            str(Path(pipeline.__file__).resolve().parent)],cwd=root,
            env=env,capture_output=True,text=True,timeout=10)

    def test_fresh_project_and_global_cross_project_contention(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work); a=root/"project-a"; b=root/"project-b"; home=root/"home"
            for d in (a,b,home):d.mkdir()
            host=home/"Library/Application Support/Stargate/.model-resource.lock"
            with patch.object(pipeline,"MODELS",a/"models"),patch.object(pipeline,"host_model_lock_path",return_value=host):
                self.assertFalse((a/"models").exists())
                with pipeline.model_lock():
                    self.assertTrue((a/"models/.pih3.lock").is_file())
                    self.assertTrue(host.is_file())
                    blocked=self.lock_process(b,home)
                    self.assertEqual(blocked.returncode,2,blocked.stderr)
                    self.assertIn("另一个 Pi-H3 任务正在运行",blocked.stdout)
                    # The rejected second project must not retain its own legacy lock.
                    self.assertEqual(subprocess.run(["/bin/zsh","-c","zmodload zsh/system; zsystem flock -t 0 -f lock .pih3.lock"],cwd=b/"models",capture_output=True).returncode,0)
                result=self.lock_process(b,home)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn("ACQUIRED",result.stdout)

    def test_legacy_running_blocks_new_version(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work); (root/"models").mkdir(); home=root/"home"; home.mkdir()
            path=root/"models/.pih3.lock";path.touch()
            proc=subprocess.Popen(["/bin/zsh","-c","zmodload zsh/system; zsystem flock -t 0 -f lock .pih3.lock || exit 2; print READY; read -r line"],
                                  cwd=path.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                import select
                self.assertTrue(select.select([proc.stdout],[],[],5)[0])
                self.assertEqual(proc.stdout.readline().strip(),"READY")
                before=path.stat().st_ino
                result=self.lock_process(root,home)
                self.assertEqual(result.returncode,2,result.stderr)
                self.assertIn("另一个 Pi-H3 任务正在运行",result.stdout)
                self.assertEqual(path.stat().st_ino,before)
                self.assertFalse((home/"Library/Application Support/Stargate/.model-resource.lock").exists())
            finally:
                proc.stdin.close()
                proc.wait(timeout=5)
                proc.stdout.close();proc.stderr.close()
            self.assertEqual(self.lock_process(root,home).returncode,0)

    def test_legacy_anchor_blocks_a_separately_chosen_project(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work); old=root/"old";(old/"models").mkdir(parents=True)
            fresh=root/"fresh";fresh.mkdir();home=root/"home";home.mkdir()
            path=old/"models/.pih3.lock";path.touch()
            # Simulate an old version which only knows its original model lock.
            with path.open("r+") as fp:
                import fcntl
                fcntl.lockf(fp,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=self.lock_process(fresh,home,old/"models")
                self.assertEqual(result.returncode,2,result.stderr)
                self.assertIn("另一个 Pi-H3 任务正在运行",result.stdout)
                self.assertFalse((fresh/"models").exists())
            self.assertEqual(self.lock_process(fresh,home,old/"models").returncode,0)
            # If the same project is chosen, locking twice must not release it.
            self.assertEqual(self.lock_process(old,home,old/"models").returncode,0)

    def test_source_worktree_does_not_create_independent_lock(self):
        with tempfile.TemporaryDirectory() as work:
            project=Path(work); (project/"models").mkdir()
            source=project/"source"; (source/"app").mkdir(parents=True)
            (source/".git").write_text("gitdir: fixture")
            (source/"app/pipeline.py").touch()
            home=project/"test-home";home.mkdir()
            result=self.lock_process(source,home)
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertIn("源码工作目录",result.stdout)
            self.assertFalse((source/"models").exists())

    def test_unmounted_model_directory_does_not_create_fallback_lock(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work); project=root/"project";project.mkdir();home=root/"home";home.mkdir()
            absent=root/"offline-drive"/"models"
            (project/"models").symlink_to(absent,target_is_directory=True)
            result=self.lock_process(project,home)
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertIn("无法访问模型锁目录",result.stdout)
            self.assertFalse(absent.exists())
            self.assertTrue((project/"models").is_symlink())

    def test_lock_file_symlink_is_not_replaced_or_followed(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);project=root/"project";(project/"models").mkdir(parents=True);home=root/"home";home.mkdir()
            target=root/"fixture.txt";target.write_text("untouched")
            (project/"models/.pih3.lock").symlink_to(target)
            self.assertEqual(self.lock_process(project,home).returncode,2)
            self.assertEqual(target.read_text(),"untouched")
            self.assertTrue((project/"models/.pih3.lock").is_symlink())

    def test_split(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("models/diffusion_models/test.gguf",bytes(range(256))*25)
        with tempfile.TemporaryDirectory() as t,contextlib.ExitStack() as s:
            chunks=b.getvalue()
            for i,j in enumerate(range(0,len(chunks),53),1):
                (Path(t)/f"models.zip.{i:03d}").write_bytes(chunks[j:j+53])
            pipeline.FLASH["test"]=("test.gguf",6400)
            stream=pipeline.archive_entry(s,Path(t)/"models.zip.001","test")
            self.assertEqual(stream.read(),bytes(range(256))*25)

    def test_timed_export_keeps_indices_and_final_native_anchor(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            src=Path(temp)/"native.mp4";out=Path(temp)/"timed.mp4"
            pipeline.ff("-f","lavfi","-i","nullsrc=s=32x32:r=24,geq=lum=16+3*N:cb=128:cr=128","-frames:v","69",
                        "-c:v","libx264","-crf","0","-pix_fmt","yuv420p",src)
            pipeline.export(src,out,"native",65/24,mute=True,crf=0,keep_end=True,timeline=True)
            info,_,audio=pipeline.probe(out)
            self.assertEqual((int(info["nb_frames"]),info["avg_frame_rate"],audio),(65,"24/1",False))
            def luma(path):
                result=subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-pix_fmt","yuv420p","-f","rawvideo","-"])
                return list(result[::32*32*3//2])
            original=luma(src);actual=luma(out)
            self.assertEqual(actual,original[:64]+original[-1:])

    @patch.object(pipeline,"BIN",pipeline.ROOT/"Stargate.app/Contents/MacOS/StargateRender")
    def test_media(self):
        with tempfile.TemporaryDirectory() as temp:
            td=Path(temp)
            source=td/"素材 1.mp4"
            pipeline.ff("-f","lavfi","-i","testsrc2=s=192x128:r=24:d=2.375","-f","lavfi","-i",
                  "anullsrc=r=48000:cl=stereo:d=2.375","-c:v","libx264","-c:a","aac",source)
            for fmt in ["native","2x","1080","60","4k"]:
                dest=td/(fmt+".mp4")
                pipeline.export(source,dest,fmt,None if fmt=="2x" else 1)
                video,sec,audio=pipeline.probe(dest)
                self.assertTrue(audio)
                self.assertEqual(int(video["nb_frames"]),{"2x":57,"60":60,"4k":60}.get(fmt,24))
            pipeline.export(source,td/"mute.mp4","native",1,mute=True)
            self.assertFalse(pipeline.probe(td/"mute.mp4")[2])
            still=td/"frame.png"
            pipeline.ff("-i",source,"-frames:v","1",still)
            if not (pipeline.MODELS/"FL2VA/transformer/model.gguf").is_file():
                return  # Only the integration checks below use installed model files.
            # The app resolves the duration in the local service and builds the
            # render command in jobs.metal. Only the GPU render is mocked.
            import duration
            import jobs
            for mode in ("t2v","i2v","flf2v","ref2v"):
                ref=mode=="ref2v"
                params=dict(mode=mode,seed=42,prompt="跟随视频" if ref else "总时长 1 秒",
                            duration_mode="auto",steps=20 if ref else 4,sampler_name="euler",
                            width=384,height=672,image_path=str(still),last_image_path=str(still),
                            refs=dict(images=[str(still)],videos=[dict(video=str(source),audio=str(source))],audios=[]))
                if not ref:params["lora_name"]=jobs.PI4
                work=td/mode
                work.mkdir()
                with patch.object(jobs,"media",side_effect=lambda item:item):
                    estimate=duration.apply(params,jobs.media)
                    spec=jobs.resolve(dict(model=jobs.REF if ref else jobs.FL,params=params))
                self.assertEqual(estimate["seconds"],2.375 if ref else 1)
                self.assertEqual(spec["seconds"],estimate["seconds"])
                self.assertEqual(params["length"],spec["frames"])
                real=pipeline.run
                with patch.object(pipeline,"run") as run:
                    # Convert the reference streams with ffmpeg and inspect
                    # the final Metal inputs without generating a new work.
                    run.side_effect=lambda cmd,*a,**k:None if cmd[0]==pipeline.BIN else real(cmd,*a,**k)
                    jobs.metal(spec,td,work)
                cmd,env=run.call_args.args
                self.assertEqual(cmd[0],pipeline.BIN)
                self.assertEqual((env["STARGATE_RENDER_WIDTH"],env["STARGATE_RENDER_FRAMES"]),("384","73" if ref else "39"))
                if ref:
                    self.assertTrue(Path(env["STARGATE_RENDER_BOUND0"]).is_file())
                    self.assertTrue(Path(env["STARGATE_RENDER_VIDEO0"]).is_file())
                    self.assertTrue((work/"Ref2VA/tokenizer/tokenizer.json").is_file())
                    self.assertEqual(cmd[-1],str(still))
                else:
                    pipeline.run([pipeline.BIN,"inspect",env["STARGATE_RENDER_LORA"]])
            with self.assertRaises(ValueError):
                jobs.resolve(dict(model=jobs.FL,params=params))
            with self.assertRaises(ValueError):
                jobs.resolve(dict(model=jobs.REF,params=dict(params,seconds=30)))
            with self.assertRaises(ValueError):
                pipeline.room(td,10**16)

if __name__=="__main__":
    unittest.main(verbosity=2)
