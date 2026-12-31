"""Offline tests for the Muse CLI. No network, credentials, or paid requests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import muse_video as m


class MuseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clip = self.root / "test.mp4"
        self.clip.write_bytes(b"clip")
        self.image = self.root / "ref.png"
        self.image.write_bytes(b"ref")
        self.params = dict(model=m.MODEL, duration=14, ratio="1:1", resolution="720p", prompt="edit")
        self.prepared = ({}, (), self.params, [self.image], self.clip)

    def test_prompt_and_boundaries(self):
        raw = "<Subject 1> in <Video 1>: <Picture 1> and <Picture 2>\noverall_soundscape:\nprivate"
        prompt = m.muse_prompt(raw, 2, 331)
        self.assertIn("in @Video1: @Image1 and @Image2", prompt)
        self.assertIn("last 5 padding frames", prompt)
        self.assertNotIn("private", prompt)
        self.assertNotIn("padding", m.muse_prompt(raw, 2, 336))
        with self.assertRaises(ValueError):
            m.muse_prompt(raw, 1, 331)
        with self.assertRaises(ValueError):
            m.muse_prompt("first||second", 1, 331)

    def test_no_h3_fields_or_local_paths(self):
        body = m.payload(self.params, [self.image], self.clip)
        self.assertEqual(set(body), set(self.params) | {"reference_images", "reference_videos"})
        self.assertNotIn(str(self.root), json.dumps(body))
        self.assertTrue(body["reference_videos"][0]["video_url"].startswith("data:video/mp4;base64,"))
        self.assertTrue(body["reference_images"][0]["image_url"].startswith("data:image/png;base64,"))

    def test_full_replacement_preserves_goal_and_timing(self):
        job = self.root / "job.json"
        job.write_text(json.dumps(dict(
            mode="viggle", swap_engine="metal", swap_goal="replace", swap_mask="off",
            swap_audio="source", swap_window=141, swap_end=18.233333, short_edge=736,
            source_video="source.mp4", ref_images=["reference.jpg"], crf=14,
            prompt="Replace <Subject 1> in <Video 1> using <Picture 1>.")))
        with patch.object(m.jobs, "media", side_effect=lambda name: str(self.root / name)), \
                patch.object(m.swap, "probe", return_value=({"width":576, "height":1024}, 18.233333, True)):
            data, plan, refs = m.get_plan(job)
        self.assertEqual((plan["count"], plan["width"], plan["height"]), (438, 736, 1312))
        self.assertEqual(m.video_ratio(plan), "9:16")
        prompt = m.muse_prompt(data["prompt"], len(refs), plan["count"], replace=True)
        self.assertIn("entire lead performer", prompt)
        self.assertIn("last 18 padding frames", prompt)
        self.assertNotIn("only the visible face", prompt)
        self.assertIn("@Image1", prompt)
        self.assertIn("@Video1", prompt)

    def test_no_implicit_full_frame_upload_for_local_edits(self):
        job = self.root / "job.json"
        for goal, crop, mask in [("face", False, "faces"), ("replace", True, "faces"),
                                 ("replace", False, "ellipse"), ("replace", False, "file")]:
            with self.subTest(goal=goal, mask=mask):
                job.write_text(json.dumps(dict(mode="viggle", swap_engine="metal", swap_goal=goal,
                                               face_crop=crop, swap_mask=mask)))
                with self.assertRaises(ValueError):
                    m.get_plan(job)
        self.assertEqual(m.video_ratio(dict(face_crop=True, width=736, height=1312)), "1:1")

    def test_timeout_cannot_double_bill(self):
        client = MagicMock()
        ok = MagicMock(status_code=200)
        ok.json.return_value = {"id": m.MODEL}
        client.request.side_effect = [ok, TimeoutError(), ok]
        with self.assertRaises(TimeoutError):
            m.render(client, self.root, self.prepared, submit=True)
        with self.assertRaisesRegex(ValueError, "重复扣费"):
            m.render(client, self.root, self.prepared, submit=True)
        self.assertEqual([c.args[0] for c in client.request.call_args_list], ["GET", "POST", "GET"])

    def test_no_paid_retry_after_poll_interruption(self):
        client = MagicMock()
        def reply(**fields):
            mock = MagicMock(status_code=200)
            mock.json.return_value = fields
            return mock
        ok = reply(id=m.MODEL)
        created = reply(id="video_test")
        done = reply(id="video_test", model=m.MODEL, status="completed")
        content = MagicMock(status_code=200)
        content.__enter__.return_value.iter_content.return_value = [b"output"]
        client.request.side_effect = [ok, created, TimeoutError(), ok, done, content]
        with self.assertRaises(TimeoutError):
            m.render(client, self.root, self.prepared, submit=True)
        with patch.object(m, "verify_clip"), patch.object(m, "finish") as finish:
            m.render(client, self.root, self.prepared, submit=True)
            finish.assert_called_once()
        self.assertEqual((self.root/"muse.mp4").read_bytes(), b"output")
        self.assertEqual(sum(c.args[0] == "POST" for c in client.request.call_args_list), 1)
        self.assertEqual(client.request.call_args.args[1], m.API + "/videos/video_test/content")

    def test_rejects_wrong_mode_and_bad_ids(self):
        f = self.root / "job.json"
        f.write_text('{"mode":"t2v"}')
        with self.assertRaises(ValueError):
            m.get_plan(f)
        for bad in ("../other", "", "https://example.org"):
            with self.assertRaises(ValueError):
                m.job_id(bad)


if __name__ == "__main__":
    unittest.main()
