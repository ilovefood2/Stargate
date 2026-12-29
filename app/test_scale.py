"""Check scaler preflight and temporal frame plumbing without weights or GPU."""
import contextlib
import io
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

import pipeline as g
import scale


class ScaleTests(unittest.TestCase):
    def test_validation(self):
        info = {"width": 960, "height": 544, "avg_frame_rate": "24/1", "nb_frames": "48"}
        data = dict(scale_model="seedvr2", source_video="sample.mp4")
        with patch.object(scale.mp,"read",return_value={}), patch.object(scale.mp,"inspect"), \
                patch.object(g,"probe",return_value=(info,2,True)):
            s = scale.resolve(data, str)
            self.assertEqual((s["width"],s["height"],s["frames"]),(1920,1088,48))
            self.assertEqual(data["sources"],["sample.mp4"])
            for opts in (dict(scale_model="relay"),dict(scale_window=7),dict(factor=0),dict(factor="2")):
                with self.assertRaises(ValueError):
                    scale.resolve(dict(data,**opts), str)
            info.update(width=1920,height=1080)
            with self.assertRaises(ValueError):
                scale.resolve(dict(data,factor=3),str)

    @unittest.skipUnless(sys.platform=="darwin" and shutil.which("clang") and
                        shutil.which("ffmpeg",path=g.CLEAN["PATH"]), "needs macOS toolchain")
    def test_temporal_session_and_audio(self):
        app = Path(__file__).resolve().parent
        engine = app.parent/"engine"
        libs = [engine/"build"/name for name in ("libh3.a","libh3upscale.a")]
        if not all(p.exists() for p in libs):
            self.skipTest("build native libraries first")
        frameworks = ["Foundation","Metal","MetalPerformanceShaders","MetalPerformanceShadersGraph",
                      "Accelerate","AVFoundation","CoreMedia","CoreVideo","CoreAudio","CoreGraphics","ImageIO"]
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)
            exe=tmp/"StargateScale"
            sp.run(["clang","-std=c11","-Wall","-Werror","-DSTARGATE_SCALE_TEST","-I",engine/"include",
                    app/"scale.c",*libs,*[i for f in frameworks for i in ("-framework",f)],
                    "-licucore","-lm","-o",exe],check=True)
            src=tmp/"input.mp4"
            sp.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=128x96:r=24:d=1.25",
                    "-f","lavfi","-i","sine=d=1.25","-c:a","aac","-c:v","libx264",src], env=g.CLEAN,check=True)
            for window in (5,9,17):
                with self.subTest(window=window), patch.object(scale.mp,"read",return_value={}), \
                        patch.object(scale.mp,"inspect"), patch.object(g,"BIN",exe), \
                        patch.object(scale,"_guard"), patch.object(g,"room"), patch.object(g,"model_lock",return_value=contextlib.nullcontext()):
                    dest=tmp/str(window)
                    dest.mkdir()
                    s=scale.resolve(dict(scale_model="seedvr2",scale_window=window,source_video=str(src)),str)
                    with contextlib.redirect_stdout(io.StringIO()) as log:
                        scale.render(s,dest)
                    self.assertIn("PROGRESS SeedVR2 30/30",log.getvalue())
                    info,duration,audio=g.probe(dest/"video.mp4")
                    self.assertEqual((info["width"],info["height"],info["nb_frames"]),(256,192,"30"))
                    self.assertEqual(duration,1.25)
                    self.assertTrue(audio)
