import io
import tempfile
import unittest
import zipfile
from pathlib import Path
import pipeline
import contextlib

from unittest.mock import patch

class Pipeline(unittest.TestCase):
    def test_lock(self):
        import subprocess
        with tempfile.TemporaryDirectory() as work,patch.object(pipeline,"MODELS",Path(work)):
            def legacy():
                return subprocess.run(["/bin/zsh","-c","zmodload zsh/system; zsystem flock -t 0 -f lock .pih3.lock"],
                                      cwd=work,capture_output=True).returncode
            with pipeline.model_lock():
                self.assertNotEqual(legacy(),0)
            self.assertEqual(legacy(),0)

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
