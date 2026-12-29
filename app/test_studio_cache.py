"""Manage only known SwiftVR cache files in a temporary project."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pipeline
import scale


class CacheTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.rt=self.root/"StargateRuntime"
        self.rt.mkdir()
        local=patch.multiple(pipeline,ROOT=self.root,RUNTIME=self.rt)
        local.start()
        self.addCleanup(local.stop)

    def test_change_path_no_migration(self):
        existing=scale.cache_path()
        existing.write_bytes(scale.CACHE_HEADER+b'test')
        original=scale.manage_cache({})
        self.assertEqual(original["location"],"runtime")
        self.assertEqual(len(original["items"]),1)
        self.assertEqual(scale.manage_cache({"location":"project"})["items"],original["items"])
        self.assertEqual(scale.cache_path(),self.root/"StargateCache"/existing.name)
        self.assertTrue(existing.exists())
        with self.assertRaises(ValueError):scale.manage_cache({"location":"../models"})

    def test_ignored_files_links_and_version(self):
        path=scale.cache_path()
        other=self.root/"master.mp4"
        other.write_bytes(scale.CACHE_HEADER)
        path.symlink_to(other)
        self.assertEqual(scale.manage_cache({})["items"],[])
        path.unlink()
        path.write_bytes(b"not a cache")
        self.assertEqual(scale.manage_cache({})["items"],[])
        path.write_bytes(scale.CACHE_HEADER)
        partial=self.rt/"swiftvr.h3vc.partial"
        partial.write_bytes(scale.CACHE_HEADER)
        complete,incomplete=scale.manage_cache({})["items"]
        with patch.object(scale.sp,"run") as run:
            run.return_value.returncode=0
            path.write_bytes(scale.CACHE_HEADER+b'modified')
            for data in (complete,dict(incomplete,name="../master.mp4"),dict(incomplete,root="elsewhere")):
                with self.assertRaises(ValueError):scale.manage_cache(data)
            run.assert_not_called()
            scale.manage_cache(incomplete)
            self.assertEqual(run.call_args.args[0][1:],["--cache",partial.name])
            self.assertEqual(run.call_args.kwargs["cwd"],self.rt)
            self.assertTrue(other.exists())
