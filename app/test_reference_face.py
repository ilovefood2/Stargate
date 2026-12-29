"""Offline tests for the single-photo tool. All media here is synthetic."""
import base64
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import jobs
import pipeline as g
import reference_face as face


class ReferencePreview(unittest.TestCase):
    def test_invalid_input_never_runs_native_tool(self):
        media=Mock()
        name="0"*32+".png"
        with patch.object(face.subprocess,"run") as run:
            for image in (None,"/tmp/picture.jpg","../"+name,"a"*32+".mp4"):
                with self.assertRaises(ValueError):face.preview(dict(image=image),media)
            with self.assertRaises(ValueError):face.preview(dict(image=name,dest="/tmp/output"),media)
            media.assert_not_called()
            media.return_value=__file__
            for crop,level in (([0,0,1],0),([0,True,128],2),([-1,0,128],1),([0,0,128],4),
                               ([0,0,128],False),("xyz",1),([0,0,10000],1)):
                with self.assertRaises(ValueError):face.preview(dict(image=name,crop=crop,level=level),media)
            run.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Needs FFmpeg")
    def test_native_preview_is_read_only(self):
        exe=Path(os.environ.get("STARGATE_TEST_FACE_HELPER",
                Path(__file__).resolve().parents[1]/"Stargate.app/Contents/MacOS/StargateReferenceFace"))
        if not exe.is_file():self.skipTest("Build the native helper to run this test")
        with tempfile.TemporaryDirectory() as scratch,patch.object(jobs,"UPLOADS",Path(scratch)),patch.object(face,"HELPER",exe):
            name="1"*32+".png"
            src=Path(scratch)/name
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=240x320,gblur=sigma=1.5",
                            "-frames:v","1",src],check=True,env=g.CLEAN)
            before=hashlib.sha256(src.read_bytes()).digest()
            data=face.preview({"image":name},jobs.media)
            self.assertEqual((data["width"],data["height"]),(240,320))
            self.assertIsInstance(data["faces"],list)
            self.assertTrue(data["source"].startswith("data:image/jpeg;base64,"))
            outputs=[]
            for level in range(4):
                result=face.preview(dict(image=name,crop=[40,96,144],level=level),jobs.media)
                payload=base64.b64decode(result["after"].split(",")[1],validate=True)
                self.assertEqual(struct.unpack(">II",payload[16:24]),(768,768))
                self.assertEqual(result["before"]==result["after"],level==0)
                outputs.append(payload)
            self.assertEqual(len(set(outputs)),4)
            with self.assertRaises(ValueError):face.preview(dict(image=name,crop=[160,0,96],level=1),jobs.media)
            self.assertEqual(list(Path(scratch).iterdir()),[src])
            self.assertEqual(hashlib.sha256(src.read_bytes()).digest(),before)
