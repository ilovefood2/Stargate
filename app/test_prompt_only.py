"""Verify that numbered vision-only pictures survive validation and renderer dispatch."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import jobs


class VisionPrompt(unittest.TestCase):
    def resolve(self, flags, **kwargs):
        params = dict(mode="ref2v", prompt="Read <Picture 1> and <Picture 3>",
                      prompt_only_images=flags, width=640, height=384, steps=20,
                      sampler_name="euler", refs=dict(images=["a","b","c"],videos=[],audios=[]))
        params.update(kwargs)
        catalog = ({jobs.REF:Path("model")}, {jobs.CLIP:Path("clip")}, {}, {})
        with patch.object(jobs.mp,"read",return_value={}), patch.object(jobs,"catalog",return_value=catalog), \
             patch.object(jobs,"local",side_effect=str), patch.object(jobs,"media",side_effect=str):
            return jobs.resolve(dict(model=jobs.REF,params=params))

    def test_preserve_order(self):
        spec=self.resolve([1,3])
        with tempfile.TemporaryDirectory() as tmp, patch.object(jobs.g,"model_view",return_value="model"), \
             patch.object(jobs.g,"run") as run:
            jobs.metal(spec,Path(tmp),Path(tmp))
            argv,env=run.call_args.args
        self.assertEqual(argv[-3:],["a","b","c"])
        self.assertEqual({k:v for k,v in env.items() if "PROMPT_ONLY" in k},
                         {"STARGATE_RENDER_PROMPT_ONLY0":"1","STARGATE_RENDER_PROMPT_ONLY2":"1"})

    def test_validate(self):
        self.assertNotIn("prompt_only_images",self.resolve([]))
        for bad in ([0], [4], [1,1], [True], [1,2,3], "1", [1.0], [None]):
            with self.subTest(flags=bad), self.assertRaises(ValueError):
                self.resolve(bad)
        with self.assertRaises(ValueError):
            self.resolve([2],sampler_name="heun")

    def test_source_video_suffices(self):
        spec=self.resolve([1],refs=dict(images=["a"],videos=[dict(video="v")],audios=[]))
        self.assertEqual(spec["prompt_only_images"],[1])
        self.assertEqual(spec["videos"],[("v",None)])

    @patch.object(jobs.swap,"probe",return_value=({"width":640,"height":480},5.0,False))
    def test_native_swap_uses_source_and_mps_rejects(self,_probe):
        swap=dict(mode="viggle",source_video="v",ref_images=["a"],short_edge=480)
        spec=self.resolve([1],swap_engine="metal",**swap)
        self.assertEqual(spec["prompt_only_images"],[1])
        self.assertEqual(spec["videos"],[("v",None)])
        with self.assertRaisesRegex(ValueError,"Metal"):
            self.resolve([1],swap_engine="viggle",**swap)
