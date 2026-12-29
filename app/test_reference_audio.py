"""Guard the Metal audio contract before expensive first-window sampling."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import jobs
import longform
import pipeline as g
import refmods


class ReferenceAudio(unittest.TestCase):
    def setUp(self):
        self.spec=dict(frames=362,videos=[],sounds=[])

    def test_bound_checks_last_window(self):
        parts=list(longform.windows(362,90,5))
        self.assertEqual(parts[-1][1],22)
        self.spec.update(videos=[("movie","track")],longform=dict(parts=parts,follow=True))
        with patch.object(g,"probe",return_value=({},22,True)),self.assertRaisesRegex(ValueError,"56"):
            jobs.validate_reference_audio(self.spec)

    def test_bound_source_short(self):
        self.spec.update(videos=[("movie","track")])
        with patch.object(g,"probe",return_value=({},1.55,True)),self.assertRaisesRegex(ValueError,"56"):
            jobs.validate_reference_audio(self.spec)

    def test_reference_budget(self):
        self.spec.update(sounds=["voice"],refmod_audio_samples=32000*8)
        with patch.object(refmods,"audio_samples",return_value=32000*8):
            with self.assertRaisesRegex(ValueError,"15"):
                jobs.validate_reference_audio(self.spec)
            self.spec["refmod_audio_samples"]=32000*7
            jobs.validate_reference_audio(self.spec)
        self.assertEqual(jobs._audio_limit(362),480000)
        self.assertEqual(jobs._audio_limit(22),64000)

    def test_bound_and_independent(self):
        self.spec.update(videos=[("movie","track")],sounds=["voice"])
        with patch.object(refmods,"audio_samples",return_value=8*32000),patch.object(g,"probe",return_value=({},25,True)):
            with self.assertRaisesRegex(ValueError,"15"):
                jobs.validate_reference_audio(self.spec)
            self.spec.update(frames=90)
            jobs.validate_reference_audio(self.spec)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"FFmpeg unavailable")
    def test_very_short_final_window(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)
            wav=folder/"voice.wav"
            g.ff("-f","lavfi","-i","sine=frequency=220:duration=5",wav)
            self.spec.update(mode="ref2v",prompt="test",images=[],sounds=[wav],swap={"count":91,"window":90})
            jobs.validate_reference_audio(self.spec)
            real=g.run
            self.spec["frames"]=22
            with patch.object(g,"model_view",return_value=folder),patch.object(g,"run") as run:
                run.side_effect=lambda cmd,*a,**k:None if cmd[0]==g.BIN else real(cmd,*a,**k)
                jobs.metal(self.spec,folder,folder)
                track=run.call_args[0][1]["STARGATE_RENDER_SOUND0"]
                self.assertEqual(refmods.audio_samples(track),64000)
            short=folder/"short.wav"
            g.ff("-i",wav,"-t","1.75",short)
            with self.assertRaisesRegex(ValueError,"2 秒"):
                refmods.audio_samples(short)


if __name__=="__main__":unittest.main()
