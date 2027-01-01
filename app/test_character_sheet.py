"""Exercise the real assembler and task contract without loading any model."""
from pathlib import Path
import json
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

    def test_footwear_neutral_framing(self):
        for prompt in ("白色羽翼、赤脚", "Winged character, bare feet", "barefoot"):
            for i in (1,2,3):
                for attempt in (0,1,2):
                    text=sheet.panel(dict(self.base(),prompt=prompt),i,["face","body"][:i],attempt,
                                     previous_reason="无法确认脚踝位置")["prompt"]
                    self.assertIn("Bare feet",text)
                    self.assertNotRegex(text,"鞋|靴|shoes|boots")
        text=sheet.panel(dict(self.base(),prompt="黑色长靴"),3,["face","body"])["prompt"]
        self.assertIn("黑色长靴",text)
        self.assertNotIn("Bare feet",text)

    def test_turns_use_approved_wardrobe_not_old_edit(self):
        for text in ("Remove the white dress and shoulder armor, replace them with black armor. Bare feet.",
                     "把银色肩甲换成黑甲，赤脚"):
            spec=dict(self.base(),prompt=text,sources=["old","oldSide","oldRear"],image_engine="edit",
                      sheet_reference_roles=["front","left","back"])
            self.assertIn(text,sheet.panel(spec,1,["head"])["prompt"])
            for i in (2,3):
                turn=sheet.panel(spec,i,["head","newFront","newSide"][:i])
                self.assertEqual(turn["sources"],["newFront","newSide"][:i-1])
                self.assertNotIn(text,turn["prompt"])
                self.assertIn("Bare feet",turn["prompt"])
                self.assertIn("不增减服饰",turn["prompt"])
            self.assertEqual(spec["prompt"],text)
        self.assertFalse(sheet.wardrobe_edit("Remove the watermark. A blue coat with silver buttons."))

    def metrics(self, view):
        face=dict(x=.5,y=.37,width=.62,height=.28,yaw=0.)
        if view!=0:face.update(y=.12,width=.24,height=.07)
        if view==2:face["yaw"]=-1.2
        sign=[1,1,.2,-1][view]
        pose=dict(ls=[.5+.19*sign,.21,.7],rs=[.5-.19*sign,.21,.7],
                  lh=[.5+.11*sign,.44,.7],rh=[.5-.11*sign,.44,.7],
                  la=[.61,.84,.7],ra=[.39,.85,.7])
        return dict(faces=[] if view==3 else [face], poses=[] if view==0 else [pose],split=False,
                    mask=dict(top=.04,bottom=.95,footLeft=.27,footRight=.72,soles=[.95]*32,
                              bodyTop=.04,bodyBottom=.95,bodyLeft=.14,bodyRight=.86))

    def raw_metrics(self,view):
        # 2x panel width, people retain the same pixel proportions, with
        # 12% head and foot room. Raw shoulders/hips are half the width.
        info=self.metrics(view)
        if view==0:return info
        for face in info["faces"]:
            face["width"]/=2
        for pose in info["poses"]:
            for point in pose.values():
                point[0]=.5+(point[0]-.5)/2
                point[1]=.12+(point[1]-.04)*.76/.91
        info["mask"].update(top=.12,bottom=.88,footLeft=.38,footRight=.64,
                            bodyTop=.12,bodyBottom=.88,bodyLeft=.32,bodyRight=.68,
                            soles=[.88]*32)
        return info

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

    def test_raw_full_body_crop_complete_and_exact_aspect(self):
        for size,column in sheet.SIZES.items():
            for view in (1,2,3):
                raw=self.raw_metrics(view)
                source=sheet.working_width(*size,view)
                reason,rect=sheet.body_crop_plan(raw,view,(source,size[1]),(column,size[1]))
                self.assertEqual(reason,"",(size,view,raw))
                w,h,x,y=rect
                self.assertEqual(w*size[1],h*column)
                self.assertGreaterEqual(x,0)
                self.assertGreaterEqual(y,0)
                self.assertLessEqual(x+w,source)
                self.assertLessEqual(y+h,size[1])
                self.assertGreater(raw["mask"]["bodyLeft"]*source-x,0)
                self.assertGreater(raw["mask"]["bodyTop"]*size[1]-y,0)
                self.assertGreater(x+w-raw["mask"]["bodyRight"]*source,0)
                self.assertGreater(y+h-raw["mask"]["bodyBottom"]*size[1],0)
        for field,value in (("top",0),("bottom",1),("footLeft",0),("footRight",1),
                            ("bodyLeft",0),("bodyRight",1),("bodyTop",0),("bodyBottom",1)):
            raw=self.raw_metrics(1);raw["mask"][field]=value
            reason,rect=sheet.body_crop_plan(raw,1,(512,864),(256,864))
            self.assertIn("贴边",reason,field)
            self.assertIsNone(rect)
        raw=self.raw_metrics(1);raw["mask"]["bodyLeft"]=.11;raw["mask"]["bodyRight"]=.89
        self.assertIn("无法安全",sheet.body_crop_plan(raw,1,(512,864),(256,864))[0])
        raw=self.raw_metrics(1);del raw["mask"]["bodyTop"]
        self.assertIn("无法确认",sheet.body_crop_plan(raw,1,(512,864),(256,864))[0])
        raw=self.raw_metrics(1);raw["poses"][0].pop("la")
        self.assertIn("脚踝",sheet.body_crop_plan(raw,1,(512,864),(256,864))[0])
        raw=self.raw_metrics(1);raw["mask"]["soles"]=[0]*32
        self.assertIn("脚部轮廓",sheet.body_crop_plan(raw,1,(512,864),(256,864))[0])
        raw=self.raw_metrics(1);raw["faces"]=[{},{}]
        self.assertIn("多个人物",sheet.body_crop_plan(raw,1,(512,864),(256,864))[0])
        # An intact but less generously framed body is still checked against
        # original image edges, not automatically padded or cropped through.
        raw=self.raw_metrics(1)
        raw["mask"].update(top=.035,bottom=.965,bodyTop=.035,bodyBottom=.965,soles=[.965]*32)
        for ankle in ("la","ra"):raw["poses"][0][ankle][1]=.88
        reason,rect=sheet.body_crop_plan(raw,1,(512,864),(256,864))
        self.assertEqual(reason,"")
        self.assertEqual(rect[1],864)

    def test_body_crop_preserves_original_extremities_in_real_pixels(self):
        # Synthetic landmarks at the four limits of the detected person.
        # Use a real ffmpeg crop and decode PNG rather than approving a
        # geometry table alone; adding borders or stretching is not allowed.
        raw=self.raw_metrics(1)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"raw.png";dest=root/"body.png"
            boxes=",".join(f"drawbox=x={x}:y={y}:w=14:h=14:color={c}:t=fill"
                           for x,y,c in ((164,425,"red"),(334,425,"blue"),(249,105,"green"),(249,744,"yellow")))
            g.ff("-f","lavfi","-i","color=gray:s=512x864","-vf",boxes,"-frames:v","1",src)
            self.assertEqual(sheet.body_crop(src,dest,1152,864,1,raw),"")
            reason,(cw,ch,x,y)=sheet.body_crop_plan(raw,1,(512,864),(256,864))
            self.assertEqual(reason,"")
            self.assertEqual(cw*864,ch*256)
            pixels=subprocess.check_output(["ffmpeg","-v","error","-i",str(dest),"-pix_fmt","rgb24",
                                            "-f","rawvideo","-"],env=g.CLEAN)
            self.assertEqual(len(pixels),256*864*3)
            for sx,sy,color in ((171,432,"red"),(341,432,"blue"),(256,112,"green"),(256,751,"yellow")):
                fx,fy=round((sx-x)*256/cw),round((sy-y)*864/ch)
                self.assertTrue(0<=fx<256 and 0<=fy<864)
                r,gc,b=pixels[(fy*256+fx)*3:(fy*256+fx)*3+3]
                self.assertTrue({"red":r>200 and gc<50 and b<50,
                                 "blue":b>200 and r<50 and gc<50,
                                 "green":gc>95 and r<50 and b<50,
                                 "yellow":r>200 and gc>200 and b<50}[color], (color,r,gc,b))
            raw["mask"]["bodyBottom"]=1.
            self.assertIn("贴边",sheet.body_crop(src,root/"must-not-exist.png",1152,864,1,raw))
            self.assertFalse((root/"must-not-exist.png").exists())

    def broad_geometry(self,view):
        """Synthetic single-person fixture with representative broad envelope."""
        info=self.raw_metrics(view)
        info["mask"].update(top=.11,bottom=.89,bodyTop=.11,bodyBottom=.89,
                            bodyLeft=.14,bodyRight=.90,footLeft=.37,footRight=.64,soles=[.89]*32)
        for ankle in ("la","ra"):info["poses"][0][ankle][1]=.84
        return info

    def fit_geometry(self,raw,rect,target):
        # Mock the second, independent detector for an actual rescaled PNG.
        # The geometric conversion is exact; real pixel tests below check no
        # source corner is lost.
        import copy
        m=copy.deepcopy(raw);tw,th=target;fw,fh,x,y=rect
        for p in m["poses"]:
            for point in p.values():
                point[0]=(point[0]*fw+x)/tw;point[1]=(point[1]*fh+y)/th
        for face in m["faces"]:
            face.update(x=(face["x"]*fw+x)/tw,y=(face["y"]*fh+y)/th,
                        width=face["width"]*fw/tw,height=face["height"]*fh/th)
        mask=m["mask"]
        for k in ("bodyLeft","bodyRight","footLeft","footRight"):mask[k]=(mask[k]*fw+x)/tw
        for k in ("bodyTop","bodyBottom","top","bottom"):mask[k]=(mask[k]*fh+y)/th
        mask["soles"]=[mask["bottom"]]*32
        return m

    def test_auto_fit_broad_subject_preserves_original_frame_without_repeating_gpu(self):
        base=dict(self.base(),width=1440,height=1088,prompt="Adult with broad wings and a blue jacket",sheet_auto_fit=True)
        calls=[]
        def render(piece,work):
            calls.append(work.name)
            colors=",".join("drawbox=x=%d:y=%d:w=16:h=16:color=%s:t=fill"%(x,y,c)
                            for x,y,c in ((0,0,"red"),(piece["width"]-16,0,"blue"),(0,piece["height"]-16,"green"),
                                          (piece["width"]-16,piece["height"]-16,"yellow")))
            g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}","-vf",colors,"-frames:v","1",work/"image.png")
        def inspect(path):
            v=int(path.parent.name[0])
            if v==0:return self.metrics(0)
            raw=self.broad_geometry(v)
            if path.name=="image.png":return raw
            reason,rect=sheet.fit_plan(raw,v,(640,1088),(512,864))
            self.assertEqual(reason,"")
            return self.fit_geometry(raw,rect,(512,864))
        with tempfile.TemporaryDirectory() as temp,patch.object(sheet,"inspect",inspect):
            root=Path(temp);sheet.render(base,root,render)
            self.assertEqual(calls,["0-0","1-0","2-0","3-0"],"one render per approved view")
            out=root/"image.png"
            self.assertEqual((g.probe(out)[0]["width"],g.probe(out)[0]["height"]),(2048,864))
            receipt=json.loads((root/"sheet-layout.json").read_text())
            self.assertEqual(receipt["requested"],[1440,1088]);self.assertEqual(receipt["actual"],[2048,864])
            self.assertEqual([r["method"] for r in receipt["views"]],["crop","fit","fit","fit"])
            self.assertTrue(all(r["padded"] for r in receipt["views"][1:]))
            result=im.actual_sheet_layout(out,dict(character_sheet=True,width=1440,height=1088))
            self.assertEqual((result["width"],result["height"]),(2048,864))
            self.assertEqual((result["requested_width"],result["requested_height"]),(1440,1088))
            self.assertTrue(result["sheet_padding"]);self.assertTrue(result["sheet_layout_adapted"])
            raw=self.broad_geometry(1);reason,(fw,fh,x,y)=sheet.fit_plan(raw,1,(640,1088),(512,864))
            self.assertEqual(reason,"")
            pixels=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-pix_fmt","rgb24","-f","rawvideo","-"],env=g.CLEAN)
            for sx,sy,color in ((8,8,"red"),(632,8,"blue"),(8,1080,"green"),(632,1080,"yellow")):
                fx=512+x+round(sx*fw/640);fy=y+round(sy*fh/1088)
                r,gc,b=pixels[(fy*2048+fx)*3:(fy*2048+fx)*3+3]
                self.assertTrue({"red":r>200 and gc<50 and b<50,"blue":b>200 and r<50 and gc<50,
                                 "green":gc>95 and r<50 and b<50,"yellow":r>200 and gc>200 and b<50}[color],(color,r,gc,b))
            self.assertEqual(sorted(x.name for x in root.iterdir()),["image.png","sheet-layout.json"])

    def test_later_wide_view_relayouts_prior_approved_views_without_resampling_model(self):
        base=dict(self.base(),width=1440,height=1088,prompt="A blue coat",sheet_auto_fit=True)
        calls=[]
        def render(piece,work):
            calls.append(work.name)
            if len(calls)>=3:
                self.assertEqual(Path(piece["sources"][0]).parent.name,"1-0")
                self.assertEqual(Path(piece["sources"][0]).name,"image.png")
            g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}","-frames:v","1",work/"image.png")
        def inspect(path):
            v=int(path.parent.name[0]);raw=self.raw_metrics(v) if v==1 else self.broad_geometry(v) if v else self.metrics(0)
            if v==0 or path.name=="image.png":return raw
            if v==1 and path.name=="body.png":return self.metrics(1)
            reason,rect=sheet.fit_plan(raw,v,(640,1088),(512,864))
            self.assertEqual(reason,"")
            return self.fit_geometry(raw,rect,(512,864))
        with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",inspect):
            root=Path(tmp);sheet.render(base,root,render)
            self.assertEqual(calls,["0-0","1-0","2-0","3-0"])
            info=json.loads((root/"sheet-layout.json").read_text())
            self.assertEqual(info["actual"],[2048,864])
            self.assertEqual(info["views"][1]["method"],"fit")
            self.assertTrue((root/"image.png").is_file())

    def test_fixed_layout_impossible_width_stops_before_repeated_render(self):
        spec=dict(self.base(),width=1440,height=1088,prompt="Adult with broad wings",sheet_auto_fit=False)
        calls=[]
        def render(piece,work):
            calls.append(work.name)
            g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}","-frames:v","1",work/"image.png")
        with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",side_effect=lambda p:self.metrics(0) if p.parent.name.startswith("0-") else self.broad_geometry(1)):
            root=Path(tmp)
            with self.assertRaisesRegex(ValueError,"开启自动适配"):
                sheet.render(spec,root,render)
            self.assertEqual(calls,["0-0","1-0"])
            self.assertFalse((root/"image.png").exists());self.assertTrue((root/"sheet-recovery/checkpoint.json").is_file())

    def test_fit_near_threshold_preserves_full_frame(self):
        raw=self.broad_geometry(3)
        raw["mask"].update(top=.1875,bottom=.8735,bodyTop=.1875,bodyBottom=.8735)
        reason,rect=sheet.whole_frame_rect(raw,(640,1088),(512,864))
        self.assertEqual(reason,"")
        self.assertEqual(rect,(508,864,2,0))
        raw["mask"].update(top=.2,bodyTop=.2)
        self.assertTrue(sheet.whole_frame_rect(raw,(640,1088),(512,864))[0])

    def test_explicit_wide_canvas_can_fit_without_forcing_a_smaller_layout(self):
        self.assertTrue(sheet.broad_subject("adult with broad wings"))
        self.assertFalse(sheet.broad_subject("adult without wings, winged eyeliner"))
        for h in (864,640):
            raw=self.broad_geometry(1)
            self.assertEqual(sheet.working_width(2048,h,1),544)
            reason,rect=sheet.fit_plan(raw,1,(544,h),(512,h))
            self.assertEqual(reason,"")
            self.assertEqual(rect[0]*h,rect[1]*544)

    def test_fit_rejects_clipped_missing_or_multiple_subjects_and_keeps_pose(self):
        raw=self.broad_geometry(1)
        self.assertTrue(sheet.body_crop_plan(raw,1,(640,1088),(320,1088))[0])
        self.assertEqual(sheet.fit_plan(raw,1,(640,1088),(512,864))[0],"")
        for k,v in (("bodyLeft",0),("bodyRight",1),("bodyTop",0),("bodyBottom",1)):
            bad=self.broad_geometry(1);bad["mask"][k]=v
            self.assertIn("贴边",sheet.fit_plan(bad,1,(640,1088),(512,864))[0])
        bad=self.broad_geometry(1);bad["faces"]=[{},{}]
        self.assertIn("多个人物",sheet.fit_plan(bad,1,(640,1088),(512,864))[0])
        bad=self.broad_geometry(1);bad["poses"][0].pop("la")
        self.assertIn("脚踝",sheet.fit_plan(bad,1,(640,1088),(512,864))[0])
        bad=self.broad_geometry(1);bad["faces"][0]["yaw"]=1.
        self.assertTrue(sheet.fit_plan(bad,1,(640,1088),(512,864))[0])
        bad=self.broad_geometry(1);bad["mask"].update(top=.26,bottom=.84,bodyTop=.26,bodyBottom=.84)
        self.assertIn("人物过小",sheet.fit_plan(bad,1,(640,1088),(512,864))[0])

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
        retry=sheet.panel(spec,1,["portrait"],1,previous_reason="头顶或脚部贴边")
        self.assertIn("Camera farther back",retry["prompt"])
        self.assertIn("Zoom out",retry["prompt"])
        self.assertNotEqual(front["prompt"],retry["prompt"])
        self.assertEqual(front["width"],512)
        self.assertEqual(front["height"],864)
        self.assertIn("新服装",left["prompt"])
        self.assertNotIn("sheet_reference_roles",front)
        reason="画面有多个人物"
        self.assertEqual(sheet.panel(spec,1,["portrait"],1,previous_reason=reason)["sources"],["portrait"])
        self.assertEqual(sheet.panel(spec,2,["portrait","new-front"],1,previous_reason=reason)["sources"],["new-front"])
        wardrobe=dict(spec,sources=["face","front","coat"],sheet_reference_roles=["identity","front","wardrobe"])
        self.assertIn("coat",sheet.panel(wardrobe,1,["portrait"],1,previous_reason=reason)["sources"])
        for invalid in (["identity"],["identity","front","front","back"],["identity","front","left","unknown"],"front"):
            with self.assertRaises(ValueError):sheet.reference_roles(invalid,4)

    def test_layout_prompt_conflict_removed_without_mutating_appearance(self):
        original=("Keep exact same three-view character turnaround sheet layout: front view, left side view, and back view, gray background. "
                  "A single adult with silver hair and broad wings. Blue coat with gold buttons and silver boots. "
                  "Keep the same outfit across front, side, and back views.")
        clean=sheet.single_view_description(original)
        self.assertNotRegex(clean,r"(?i)turnaround|front view|side view|back view|three-view|layout")
        for appearance in ("silver hair","broad wings","Blue coat","gold buttons","silver boots","gray background"):
            self.assertIn(appearance,clean)
        mixed=sheet.single_view_description("Create a three-view character turnaround sheet of an adult with emerald eyes. Front and back pockets.")
        self.assertIn("adult with emerald eyes",mixed);self.assertIn("Front and back pockets",mixed)
        self.assertNotIn("turnaround",mixed)
        mixed=sheet.single_view_description("人物设定图：正面、左侧、背面三视图；银发蓝色外套；背面绣有一棵树。")
        for detail in ("银发","蓝色外套","背面绣有一棵树"):self.assertIn(detail,mixed)
        self.assertNotRegex(mixed,"设定图|三视图")
        normal="A silver coat; front and back pockets. Preserve the 3.5 cm button."
        self.assertEqual(sheet.single_view_description(normal),normal)
        spec=dict(self.base(),prompt=original,sources=["front","left","back"],
                  sheet_reference_roles=["front","left","back"],image_engine="edit")
        head=sheet.panel(spec,0,[]);first=sheet.panel(spec,1,["portrait"])
        second=sheet.panel(spec,1,["portrait"],1,previous_reason="画面有多个人物")
        third=sheet.panel(spec,1,["portrait"],2,previous_reason="画面有多个人物",duplicate_retry=True)
        self.assertEqual([x["sources"] for x in (head,first,second,third)],[["front"],["front"],["portrait"],["front"]])
        self.assertNotEqual(first["prompt"],third["prompt"])
        for p in (first,second,third,sheet.panel(spec,2,["portrait","body"]),sheet.panel(spec,3,["portrait","body","side"])):
            self.assertNotIn("turnaround sheet",p["prompt"])
            self.assertIn("Blue coat",p["prompt"])
        self.assertEqual(spec["prompt"],original)
        legacy=dict(self.base(),sources=["original"],image_engine="edit")
        self.assertEqual(sheet.panel(legacy,1,["portrait"])["sources"],["original"])
        self.assertEqual(sheet.panel(legacy,1,["portrait"],1,previous_reason="画面有多个人物")["sources"],["portrait"])
        dedicated=dict(spec,sources=["face","front","coat"],sheet_reference_roles=["identity","front","wardrobe"])
        self.assertEqual(sheet.panel(dedicated,1,["portrait"],1,previous_reason="画面有多个人物")["sources"],["portrait","coat"])

    def test_wide_layout_accepts_complete_wide_person_without_lowering_pose_gate(self):
        raw=self.raw_metrics(1)
        # Same physical silhouette: fits wide column but exceeds legacy
        # narrow one; both raw/final clipping checks remain unchanged.
        raw["mask"].update(bodyLeft=.20,bodyRight=.80)
        self.assertIn("无法安全",sheet.body_crop_plan(raw,1,(768,864),(256,864))[0])
        self.assertEqual(sheet.body_crop_plan(raw,1,(768,864),(512,864))[0],"")
        wide=self.metrics(1)
        for p in wide["poses"][0].values():p[0]=.5+(p[0]-.5)/2
        self.assertEqual(sheet.reject(wide,1,orientation_scale=2.),"")
        self.assertTrue(sheet.reject(wide,2,orientation_scale=2.))
        wide["mask"]["bodyRight"]=1
        self.assertIn("贴边",sheet.reject(wide,1,orientation_scale=2.))
        base=dict(self.base(),width=2048,height=864)
        calls=[]
        def render(piece,work):
            calls.append((piece["width"],piece["height"]))
            g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}","-frames:v","1",work/"image.png")
        def inspect(path):
            v=int(path.parent.name[0])
            return self.raw_metrics(v) if path.name=="image.png" and v else self.metrics(v) if not v else self.raw_metrics(v)
        with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",inspect):
            root=Path(tmp);sheet.render(base,root,render)
            self.assertEqual(calls,[(640,864),(544,864),(544,864),(544,864)])
            self.assertEqual((g.probe(root/"image.png")[0]["width"],g.probe(root/"image.png")[0]["height"]),(2048,864))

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
            view=int(path.parent.name[0])
            return self.raw_metrics(view) if path.name=="image.png" and view else self.metrics(view)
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
                if view==2 and (always_fail or path.parent.name=="2-0"):
                    return self.raw_metrics(1) if path.name=="image.png" else self.metrics(1)
                return self.raw_metrics(view) if path.name=="image.png" and view else self.metrics(view)
            with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",inspect):
                root=Path(tmp)
                if always_fail:
                    with self.assertRaisesRegex(ValueError,"左侧全身.*重试 2"):
                        sheet.render(self.base(),root,render)
                    self.assertEqual(calls,["0-0","1-0","2-0","2-1","2-2"])
                    self.assertFalse((root/"image.png").exists());self.assertTrue((root/"sheet-recovery/checkpoint.json").is_file())
                else:
                    sheet.render(self.base(),root,render)
                    self.assertEqual(calls,["0-0","1-0","2-0","2-1","3-0"])
                    self.assertTrue((root/"image.png").is_file())

    def test_raw_then_final_pixel_check_before_using_body_reference(self):
        calls=[];checked=[]
        def render(piece,work):
            calls.append(work.name)
            if work.name.startswith(("2-","3-")):
                self.assertEqual(Path(piece["sources"][0]).parent.name,"1-2")
                self.assertEqual(Path(piece["sources"][0]).name,"image.png")
                self.assertEqual(g.probe(piece["sources"][0])[0]["width"],512)
            g.ff("-f","lavfi","-i",f"color=gray:s={piece['width']}x{piece['height']}",
                 "-frames:v","1",work/"image.png")
        def inspect(path):
            view,attempt=map(int,path.parent.name.split("-"))
            checked.append((view,attempt,path.name))
            raw=path.name=="image.png" and view
            info=self.raw_metrics(view) if raw else self.metrics(view)
            if view==1 and attempt==0 and raw:info["mask"]["bodyBottom"]=1.
            if view==1 and attempt==1 and not raw:info["mask"]["bottom"]=1.
            return info
        with tempfile.TemporaryDirectory() as tmp,patch.object(sheet,"inspect",inspect):
            root=Path(tmp);sheet.render(self.base(),root,render)
            self.assertEqual(calls,["0-0","1-0","1-1","1-2","2-0","3-0"])
            self.assertNotIn((1,0,"body.png"),checked)
            self.assertIn((1,1,"body.png"),checked)
            self.assertIn((1,2,"body.png"),checked)
            self.assertEqual(list(root.iterdir()),[root/"image.png"])

    def test_anchor_and_cancel(self):
        base=self.base()
        for size,column in sheet.SIZES.items():
            s=dict(base,width=size[0],height=size[1],sources=["face.png","outfit.png"],image_engine="edit")
            self.assertEqual(sheet.panel(s,0,[])["sources"],["face.png"])
            self.assertEqual(sheet.panel(s,1,["p"])["sources"],["p","outfit.png"])
            h3=dict(s,backend="h3_image",images=s["sources"])
            back=sheet.panel(h3,3,["p","f","s"])
            self.assertEqual(back["images"],["f"])
            self.assertEqual(back["width"],sheet.working_width(*size,3))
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
