"""Exercise the gallery cover route against a disposable history directory."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import jobs
import materials
import pipeline
import studio_server as server


class Gallery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = "20261231-010203-0000abcd"
        self.folder = self.root / self.key
        self.folder.mkdir()
        self.video = self.folder / "video.mp4"
        (self.folder / "job.json").write_text(json.dumps(dict(backend="cloud", mode="t2v")))
        self.addCleanup(materials._video_cover.cache_clear)
        for p in (patch.object(jobs, "HISTORY", self.root),
                  patch.object(jobs, "catalog", return_value=({},)),
                  patch.multiple(server, HISTORY=self.root, tasks={}, running={})):
            p.start()
            self.addCleanup(p.stop)
        self.handler = object.__new__(server.Handler)
        self.handler.command = "GET"

    def cover(self):
        return self.handler.api("history/cover/" + self.key + ".mp4", {})

    def test_only_gallery_movies(self):
        self.video.symlink_to(self.folder / "job.json")
        with patch.object(materials, "video_cover") as read:
            for name in ("../movie.mp4", self.key + "/video.mp4", self.key + ".mp4"):
                with self.assertRaises(ValueError):
                    self.handler.api("history/cover/" + name, {})
            read.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg", path=pipeline.CLEAN["PATH"]), "needs FFmpeg")
    def test_cover_duration_cache_and_replacement(self):
        def write(color,frames):
            subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi",
                            "-i", f"color=c={color}:s=96x160:r=24", "-frames:v", str(frames),
                            "-c:v", "libx264", self.video], check=True, env=pipeline.CLEAN)
        write("red",24)
        original = self.video.read_bytes()
        with patch.object(materials, "probe", wraps=pipeline.probe) as probe:
            version = server.history()["items"][0]["cover_version"]
            probe.assert_not_called()
            red = self.cover()
            self.assertEqual(red["seconds"], 1)
            jpeg = base64.b64decode(red["jpeg"], validate=True)
            self.assertTrue(jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9"))
            self.assertEqual(self.cover(), red)
            self.assertEqual(probe.call_count, 1)
            self.assertEqual(self.video.read_bytes(), original)
            write("blue", 1)
            self.assertNotEqual(version, server.history()["items"][0]["cover_version"])
            blue = self.cover()
            self.assertNotEqual(blue["jpeg"], red["jpeg"])
            self.assertAlmostEqual(blue["seconds"], 1/24, places=4)
            self.assertEqual(probe.call_count, 2)
            self.assertEqual({p.name for p in self.folder.iterdir()}, {"video.mp4", "job.json"})
