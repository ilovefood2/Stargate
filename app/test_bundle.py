"""Offline checks for a checkout without models or locally installed data."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import webui

class BundleTests(unittest.TestCase):
    def test_static_resources(self):
        for name in ("app.js","style.css","index.html","logo.svg"):
            self.assertTrue(webui.page(name))
        self.assertIn("<h1>Stargate</h1>", webui.page("index.html").decode())
        self.assertNotIn("http://", webui.page("app.js").decode())
        self.assertNotIn("https://", webui.page("app.js").decode())
        for name in ("../model-paths.json", "ui/index.html", "studio_server.py"):
            with self.assertRaises(FileNotFoundError):
                webui.page(name)

    def test_local_library_only_overrides_templates(self):
        with tempfile.TemporaryDirectory() as d, patch.object(webui, "RUNTIME", Path(d)):
            ui = Path(d) / "ui"
            ui.mkdir()
            default = webui.page("prompt-library.json")
            custom = ui / "prompt-library.json"
            custom.write_text(json.dumps({"categories": [], "sources": [{"name": "Imported"}]}))
            (ui / "index.html").write_text("alternate page")
            (ui / "workbench.js").write_text("alternate script")
            self.assertEqual(webui.page("prompt-library.json"), custom.read_bytes())
            self.assertIn(b"<h1>Stargate</h1>", webui.page("index.html"))
            self.assertNotIn(b"alternate script", webui.page("app.js"))
            custom.rename(ui / "other.json")
            custom.symlink_to("other.json")
            self.assertEqual(webui.page("prompt-library.json"), default)

    def test_new_and_existing_layouts(self):
        resources = Path(webui.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            def run():
                return subprocess.run([sys.executable,"-ISB","-c",
                    "import sys;sys.path.insert(0,sys.argv[1]);import pipeline as g;print(g.RUNTIME.name,g.HISTORY.name)",
                    str(resources)], cwd=folder, capture_output=True, text=True)
            self.assertEqual(run().stdout.strip(), "StargateRuntime Stargate")
            layout = folder / ".stargate-layout.json"
            layout.write_text(json.dumps(dict(runtime="Existing",library="Existing_1")))
            self.assertEqual(run().stdout.strip(),"Existing Existing_1")
            layout.write_text(json.dumps(dict(runtime="../private")))
            self.assertNotEqual(run().returncode,0)
