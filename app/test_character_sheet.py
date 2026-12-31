"""Exercise the real assembler and task contract without loading any model."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import character_sheet as sheet
import image_models as im
import jobs
import pipeline as g
import swap


class Sheets(unittest.TestCase):
    def base(self):
        return dict(width=1152,height=864,backend="mlx",prompt="灰色工装",seed=123,
                    image_engine="generate",sources=[],character_sheet=True)

    def metrics(self, view):
        face=dict(x=.5,y=.37,width=.62,height=.28,yaw=0.)
        if view!=0:face.update(y=.12,width=.24,height=.07)
        if view==2:face["yaw"]=-1.2
        sign=[1,1,.2,-1][view]
        pose=dict(ls=[.5+.19*sign,.21,.7],rs=[.5-.19*sign,.21,.7],
                  lh=[.5+.11*sign,.44,.7],rh=[.5-.11*sign,.44,.7],
                  la=[.61,.84,.7],ra=[.39,.85,.7])
        return dict(faces=[] if view==3 else [face], poses=[] if view==0 else [pose],split=False,
                    mask=dict(top=.04,bottom=.95,footLeft=.27,footRight=.72,soles=[.95]*32))

    def test_geometry(self):
        for i in range(4):
            self.assertEqual([not sheet.reject(self.metrics(n),i) for n in range(4)],
                             [n==i for n in range(4)])
        head=self.metrics(0)
        self.assertTrue(sheet.reject(dict(head,split=True),0))
        head["faces"][0]["height"]=.078
        self.assertTrue(sheet.reject(head,0))
        front=self.metrics(1)
        front["faces"][0]["yaw"]=-1.3
        self.assertTrue(sheet.reject(front,2))  # only the head turned
        self.assertTrue(sheet.reject(dict(front,faces=[]),3))
        side=self.metrics(2)
        side["faces"][0]["yaw"]=1.2
        self.assertTrue(sheet.reject(side,2))
        for i in (1,2,3):
            clipped=self.metrics(i)
            clipped["mask"]["bottom"]=1
            self.assertTrue(sheet.reject(clipped,i))
            clipped=self.metrics(i)
            clipped["mask"]["soles"][:16]=[.85]*16
            self.assertTrue(sheet.reject(clipped,i))

    def test_view_text_and_reproducible_seeds(self):
        spec=dict(self.base(),prompt="黑色长发，珍珠耳环，裙摆及膝，露出修长双腿，脚穿高跟鞋", seed=2**31-1)
        prompts=[sheet.panel(spec,i,["face","body"][:i]) for i in range(4)]
        self.assertIn("珍珠耳环",prompts[0]["prompt"])
        self.assertNotRegex(prompts[0]["prompt"],"腿|鞋|裙摆")
        self.assertIn("高跟鞋",prompts[1]["prompt"])
        self.assertEqual([p["seed"] for p in prompts],[2**31-1,0,1,2])
        self.assertEqual(len({sheet.panel(spec,i,["a","b"][:i],n)["seed"]
                              for i in range(4) for n in range(3)}),12)
        self.assertEqual([p["sources"] for p in prompts],[[],["face"],["body"],["body"]])

    def test_explicit_panel_roles_and_single_reference_quality_retry(self):
        spec=dict(self.base(),sources=["face","front","left","back"],image_engine="edit",
                  sheet_reference_roles=["identity","front","left","back"],prompt="New blue jacket")
        head=sheet.panel(spec,0,[])
        front=sheet.panel(spec,1,["portrait"])
        left=sheet.panel(spec,2,["portrait","new-front"])
        back=sheet.panel(spec,3,["portrait","new-front","new-left"])
        self.assertEqual(head["sources"],["face"])
        self.assertEqual(front["sources"],["portrait","front"])
        self.assertEqual(left["sources"],["new-front","left"])
        self.assertEqual(back["sources"],["new-front","back"])
        self.assertIn("New blue jacket",front["prompt"])
        self.assertIn("新服装",left["prompt"])
        self.assertNotIn("sheet_reference_roles",front)
        reason="画面有多个人物"
        self.assertEqual(sheet.panel(spec,1,["portrait"],1,previous_reason=reason)["sources"],["front"])
        self.assertEqual(sheet.panel(spec,2,["portrait","new-front"],1,previous_reason=reason)["sources"],["new-front"])
        wardrobe=dict(spec,sources=["face","front","coat"],sheet_reference_roles=["identity","front","wardrobe"])
        self.assertIn("coat",sheet.panel(wardrobe,1,["portrait"],1,previous_reason=reason)["sources"])
        for invalid in (["identity"],["identity","front","front","back"],["identity","front","left","unknown"],"front"):
            with self.assertRaises(ValueError):sheet.reference_roles(invalid,4)

    def test_multi_subject_references_rejected_before_admission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/"a.png";b=root/"b.png";a.write_bytes(b"fixture-a");b.write_bytes(b"fixture-b")
            spec=dict(self.base(),sources=[str(a),str(b)],sheet_reference_roles=["identity","front"])
            with patch.object(sheet,"inspect",side_effect=[{"faces":[{}],"poses":[{}]},{"faces":[{},{}],"poses":[{},{},{}]}]) as detect:
                with self.assertRaisesRegex(ValueError,"参考图 2.*选择单个视角"):
                    sheet.check_references(spec)
                self.assertEqual(detect.call_count,2)
            # Changing the reference invalidates cached geometry without
            # recording the image, prompt, or identity.
            b.write_bytes(b"single fixture view")
            with patch.object(sheet,"inspect",return_value={"faces":[{}],"poses":[{}]}) as detect:
                self.assertEqual(sheet.check_references(spec),["identity","front"])
                self.assertEqual(detect.call_count,1)
            self.assertEqual(a.read_bytes(),b"fixture-a")

    def test_four_views_and_pixels(self):
        calls=[]
        def render(s,work):
            i=len(calls)
            self.assertNotIn("character_sheet",s)
            self.assertEqual(s["image_engine"],"edit" if i else "generate")
            self.assertEqual(s["sources"],[] if i==0 else [str(calls[0]/"portrait.png" if i==1 else calls[1]/"image.png")])
            if i<2:self.assertIn("灰色工装",s["prompt"])
            if i==2:self.assertRegex(s["prompt"],"画面左[边侧]")
            if i==3:self.assertIn("背对相机",s["prompt"])
            calls.append(work)
            size=str(s["width"])+"x"+str(s["height"])
            g.ff("-f","lavfi","-i","color="+["red","green","blue","white"][i]+":s="+size,
                 "-frames:v","1",work/"image.png")
        def inspect(path):
            return self.metrics(int(path.parent.name[0]))
        with tempfile.TemporaryDirectory() as tmp, patch.object(sheet,"inspect",inspect):
            root=Path(tmp)
            sheet.render(self.base(),root,render)
            self.assertEqual(list(root.iterdir()),[root/"image.png"])
            data=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/"image.png"),
                                          "-pix_fmt","rgb24","-f","rawvideo","-"],env=g.CLEAN)
            self.assertEqual(len(data),1152*864*3)
            pixels=[list(data[x*3:x*3+3]) for x in (383,384,640,896)]
            self.assertEqual([c.index(max(c)) for c in pixels[:3]],[0,1,2])
            self.assertGreater(min(pixels[3]),240)

    def test_retry_only_failed_column_and_no_partial_publish(self):
        for always_fail in (False,True):
            calls=[]
            def render(piece,work):
                calls.append(work.name)
                if work.name.startswith(("2-","3-")):
                    self.assertEqual(Path(piece["sources"][0]).parent.name,"1-0")
                g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}",
                     "-frames:v","1",work/"image.png")
            def inspect(path):
                view=int(path.parent.name[0])
                if view==2 and (always_fail or path.parent.name=="2-0"):return self.metrics(1)
                return self.metrics(view)
            with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",inspect):
                root=Path(tmp)
                if always_fail:
                    with self.assertRaisesRegex(ValueError,"左侧全身.*重试 2"):
                        sheet.render(self.base(),root,render)
                    self.assertEqual(calls,["0-0","1-0","2-0","2-1","2-2"])
                    self.assertFalse(list(root.iterdir()))
                else:
                    sheet.render(self.base(),root,render)
                    self.assertEqual(calls,["0-0","1-0","2-0","2-1","3-0"])
                    self.assertTrue((root/"image.png").is_file())

    def test_anchor_and_cancel(self):
        base=self.base()
        for size,column in sheet.SIZES.items():
            s=dict(base,width=size[0],height=size[1],sources=["face.png","outfit.png"],image_engine="edit")
            self.assertEqual(sheet.panel(s,0,[])["sources"],["face.png"])
            self.assertEqual(sheet.panel(s,1,["p"])["sources"],["p",*s["sources"]])
            h3=dict(s,backend="h3_image",images=s["sources"])
            back=sheet.panel(h3,3,["p","f","s"])
            self.assertEqual(back["images"],["f"])
            self.assertEqual(back["width"],column)
        with tempfile.TemporaryDirectory() as tmp,patch.object(g,"check_stop",side_effect=ValueError("stop")):
            with self.assertRaises(ValueError):sheet.render(base,Path(tmp),None)
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_admission_and_reuse(self):
        with patch.object(jobs.mp,"read",return_value={}),patch.object(im,"resolve",return_value=self.base()),patch.object(Path,"is_file",return_value=True):
            body={"params":dict(mode="image",seed=123,character_sheet=True)}
            spec=jobs.resolve(body)
            self.assertTrue(im.picture_settings(spec)["character_sheet"])
            with self.assertRaises(ValueError):jobs.resolve(body,remote=True)
        for update in (dict(sources=["x"]*9),dict(width=512),dict(composite=True),dict(prompt="x"*4201)):
            with self.assertRaises(ValueError):sheet.configure(dict(self.base(),**update))

    def test_five_people_and_stage(self):
        p=dict(source_video="src",ref_images=list("abcdef"),swap_engine="metal",swap_goal="stage",
               swap_window=243,short_edge=736,prompt="||".join(["x"*1900]*5))
        with patch.object(swap,"probe",return_value=({"width":1920,"height":1080},41,True)):
            s=swap.plan(p,str)
            self.assertEqual(len(s["prompts"]),5)
            self.assertEqual(sum(n-skip for _,_,n,skip in swap.windows(s["count"],243)),984)
            with self.assertRaises(ValueError):swap.plan(dict(p,swap_engine="viggle"),str)
            with self.assertRaises(ValueError):swap.plan(dict(p,ref_images=["x"]*10),str)
