"""Synthetic private panel checkpoints and explicit offline manual assembly."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import character_sheet as sheet
import sheet_recovery as recovery
import image_models
import pipeline as g
import test_character_sheet

class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.job=self.root/"20261231-010000-00000001";self.job.mkdir()
        self.source=self.root/"originals";self.source.mkdir()
        self.fixture=test_character_sheet.Sheets()
        self.spec=dict(self.fixture.base(),width=1440,height=1088,sheet_auto_fit=True,prompt="Synthetic wide character")
        self.layout=(2048,864)
        self.records=[];self.frames=[]
        for i in range(3):
            raw=self.source/f"raw{i}.png";frame=self.source/f"panel{i}.png"
            size=(sheet.working_width(1440,1088,i),1088)
            for path,dims in ((raw,size),(frame,(512,864))):
                g.ff("-f","lavfi","-i",f"color=gray:s={dims[0]}x{dims[1]}","-frames:v","1",path)
            self.records.append(dict(index=i,raw=raw,size=size))
            self.frames.append(dict(path=frame,size=(512,864),method="crop",padded=False))
        back=self.source/"back.png"
        g.ff("-f","lavfi","-i","color=gray:s=640x1088","-frames:v","1",back)
        self.candidate=dict(index=3,raw=back,reason="无法确认全身姿势",seed=126)
        self.save=recovery.Save(self.spec,self.job)
        self.save.write((1440,1088),self.layout,self.records,self.frames,[self.candidate],[1,1,1,3])
        (self.job/"job.json").write_text(json.dumps(dict(mode="image",character_sheet=True,prompt="Synthetic fixture",width=1440,height=1088,seed=123,steps=20,image_engine="generate",backend="cloud")))
        p=patch.object(g,"HISTORY",self.root);p.start();self.addCleanup(p.stop)
        self.raw=self.fixture.broad_geometry(3)
        self.raw.update(faces=[],poses=[],instances=1,poseAlternates=[[],[]],split=False)
        why,rect=sheet.whole_frame_rect(self.raw,(640,1088),(512,864))
        self.assertEqual(why,"")
        self.final=self.fixture.fit_geometry(self.raw,rect,(512,864))
        self.final.update(faces=[],poses=[],instances=1,poseAlternates=[[],[]],split=False)

    def test_recovery_is_private_integrity_bound_and_discard_limited(self):
        rec=recovery.public(self.job.name)
        self.assertEqual(len(rec["accepted"]),3)
        self.assertEqual(len(rec["candidates"]),1)
        self.assertEqual(rec["remaining"],1)
        self.assertEqual((self.job/recovery.FOLDER).stat().st_mode&0o777,0o700)
        self.assertNotIn(str(self.root),str(rec))
        self.assertNotIn("prompt",str((self.job/recovery.FOLDER/"checkpoint.json").read_text()))
        path=recovery.image_path(self.job.name,rec["candidates"][0]["file"])
        self.assertTrue(path.exists())
        with self.assertRaises(ValueError):recovery.image_path(self.job.name,"../job.json")
        self.assertEqual(recovery.resolve(self.spec,self.job.name)["data"]["attempts"],[1,1,1,3])
        with self.assertRaises(ValueError):recovery.resolve(dict(self.spec,prompt="Changed"),self.job.name)
        userfile=self.job/recovery.FOLDER/"my-unrelated-file"
        userfile.write_text("keep")
        recovery.discard(self.job.name)
        self.assertEqual(userfile.read_text(),"keep")
        self.assertTrue((self.job/"job.json").exists())
        self.assertTrue(self.candidate["raw"].exists())

    def test_manual_back_accepts_uncertain_skeleton_only_after_confirmation(self):
        name=recovery.public(self.job.name)["candidates"][0]["file"]
        with self.assertRaises(ValueError):recovery.manual_finish(self.job.name,name,False)
        with patch.object(sheet,"inspect",side_effect=[self.raw,self.final]):
            result=recovery.manual_finish(self.job.name,name,True)
        self.assertTrue(result["manual_reviewed"])
        dest=self.root/result["image"][:-4]
        self.assertEqual(recovery.png_size(dest/"image.png"),self.layout)
        meta=json.loads((dest/"job.json").read_text())
        self.assertTrue(meta["sheet_manual_reviewed"])
        self.assertEqual(meta["sheet_manual_source"],self.job.name)
        self.assertTrue(image_models.picture_settings(meta)["sheet_manual_reviewed"])
        self.assertTrue((self.job/recovery.FOLDER/"checkpoint.json").exists())
        self.assertFalse((self.job/"image.png").exists())

    def test_manual_cannot_accept_wrong_faces_multiple_crop_or_pose(self):
        name=recovery.public(self.job.name)["candidates"][0]["file"]
        raw=self.raw
        bad=[
            dict(raw,faces=[{"width":.2}],instances=1),
            dict(raw,instances=2),
            dict(raw,instances=None),
            dict(raw,mask=dict(raw["mask"],bodyTop=0)),
            dict(raw,poses=[{"ls":[.6,.20,.9],"rs":[.4,.20,.9]}]),
        ]
        for wrong in bad:
            with patch.object(sheet,"inspect",return_value=wrong):
                with self.assertRaises(ValueError):recovery.manual_finish(self.job.name,name,True)
        with patch.object(sheet,"inspect",side_effect=[raw,dict(self.final,instances=2)]):
            with self.assertRaises(ValueError):recovery.manual_finish(self.job.name,name,True)
        self.assertFalse(list(self.root.glob("*/image.png")))

    def test_back_alternate_pose_must_agree_two_independent_crops(self):
        good=self.fixture.metrics(3)
        points=good["poses"][0]
        a=dict(good,poses=[],instances=1,poseAlternates=[[points],[points]])
        self.assertEqual(sheet.back_pose_evidence(a,3).get("rear_landmarks"),"two_crops")
        self.assertEqual(sheet.reject(a,3),"")
        for bad in (dict(a,instances=2),dict(a,instances=0),dict(a,faces=[self.fixture.metrics(1)["faces"][0]]),
                    dict(a,poseAlternates=[[points],[]]),
                    dict(a,poseAlternates=[[points],[self.fixture.metrics(1)["poses"][0]]]),
                    dict(a,mask=dict(a["mask"],bodyRight=1)),
                    dict(a,poses=[{"ls":[.6,.20,.9],"rs":[.4,.20,.9]}])):
            self.assertTrue(sheet.reject(bad,3))

    def test_profile_review_forks_back_only_and_preserves_failed_task(self):
        import copy
        candidate=dict(self.candidate,index=2,seed=52)
        self.save.write((1440,1088),self.layout,self.records[:2],self.frames[:2],[candidate],[1,1,3,0])
        original=recovery.public(self.job.name)
        name=original["candidates"][0]["file"]
        with self.assertRaises(ValueError):recovery.manual_profile(self.job.name,name,False)
        raw=self.fixture.broad_geometry(2)
        raw.update(instances=1,split=False)
        for k in ("la","ra"):raw["poses"][0].pop(k)
        reason,rect=sheet.whole_frame_rect(raw,(640,1088),(512,864))
        self.assertFalse(reason)
        final=self.fixture.fit_geometry(raw,rect,(512,864))
        wrong=copy.deepcopy(raw)
        wrong["poses"][0].update(ls=[.75,.25,.8],rs=[.25,.25,.8])
        for bad in (wrong,dict(raw,faces=[]),dict(raw,faces=[dict(yaw=1.2)]),
                    dict(raw,instances=2),dict(raw,split=True),dict(raw,mask=dict(raw["mask"],bottom=1))):
            with patch.object(sheet,"inspect",return_value=bad):
                with self.assertRaises(ValueError):recovery.manual_profile(self.job.name,name,True)
        with patch.object(sheet,"inspect",side_effect=[raw,dict(final,instances=2)]):
            with self.assertRaises(ValueError):recovery.manual_profile(self.job.name,name,True)
        with patch.object(sheet,"inspect",side_effect=[raw,final]):
            result=recovery.manual_profile(self.job.name,name,True)["checkpoint"]
        self.assertEqual(result["remaining"],1)
        self.assertEqual(result["accepted"][:2],original["accepted"])
        self.assertEqual(recovery.public(self.job.name),original)
        self.assertFalse(list(self.root.glob("*/image.png")))
        self.assertEqual(recovery.resolve(self.spec,result["job_id"])["data"]["attempts"],[1,1,3,0])
