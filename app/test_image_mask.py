"""Check the common H3 and Qwen finishing pass against exact RGB samples."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import h3_stills as still
import image_models as im
import pipeline as g


class MaskTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.source="a"*32+".png"
        self.mask="b"*32+".png"
        self.settings=dict(prompt="test",width=256,height=256,steps=6,sources=[self.source],
                           manual_mask=self.mask,mask_invert=False,mask_feather=0)

    def test_validation_and_history(self):
        for raw in [dict(manual_mask=True),dict(manual_mask="../photo.png"),dict(manual_mask="a"*32+".mp4"),
                    dict(mask_feather=1.5),dict(mask_feather=-1),dict(mask_feather=65),dict(mask_invert="true")]:
            with self.assertRaises(ValueError):im.manual_mask(dict(self.settings,**raw),[self.source],str)
        with self.assertRaises(ValueError):im.manual_mask(self.settings,[],str)
        self.assertEqual(im.picture_settings(self.settings)["manual_mask"],self.mask)
        self.assertNotIn("manual_mask",im.picture_settings(dict(self.settings,manual_mask="/bad.png")))
        self.assertIsNone(im.manual_mask({},[],str))

    def test_h3_strength_limits(self):
        with patch.object(still.mp,"inspect"):
            for strength in (.05,.4,1):
                spec=still.resolve({},dict(self.settings,image_strength=strength),1,str)
                self.assertEqual(spec["image_strength"],strength)
            for strength in (.04,1.01,True,"0.5",float("nan")):
                with self.assertRaises(ValueError):
                    still.resolve({},dict(self.settings,image_strength=strength),1,str)

    @unittest.skipUnless(shutil.which("node"),"requires Node")
    def test_h3_ui_strength_limits_and_copy(self):
        source=(Path(__file__).parent/"ui"/"image_studio.js").read_text()
        section=source[source.index("function imStrengthControls"):source.index("function imControls")]
        checks="""
const assert=require("node:assert/strict"), fields={};
const $=key=>fields[key]??={};
imStrengthControls(true,true);
assert.equal($("imInfluenceLabel").textContent,"重绘强度");
assert.equal($("imInfluence").min,"0.05");
assert.equal($("imInfluence").max,"1");
assert.equal($("imStepsTitle").textContent,"采样步数上限");
assert.match($("imInfluenceHelp").textContent,/数值越高，重绘越多/);
imStrengthControls(true,false);
assert.equal($("imStepsTitle").textContent,"采样步数");
imStrengthControls(false,true);
assert.equal($("imInfluenceLabel").textContent,"原图保留强度");
assert.match($("imInfluenceHelp").textContent,/数值越大，越接近底图/);
assert.equal($("imInfluence").min,"0.01");
assert.equal($("imInfluence").max,"0.99");
"""
        subprocess.run(["node","-e",section+checks],check=True,capture_output=True)

    def test_both_paths_and_auto_mask(self):
        for name in ("python","edit"):(self.root/name).touch()
        with patch.object(still.mp,"inspect"),patch.object(im,"inspect_folder",return_value=(32*g.GIB,None)), \
             patch.multiple(im,MFLUX=self.root,EDIT_ENTRY=self.root/"edit",ENGINES={"edit":self.root/"edit"}):
            a=im.resolve(self.root,dict(self.settings,image_engine="edit",auto_mask="hat"),42,str)
            b=still.resolve({},self.settings,42,str)
            self.assertEqual(a["composite"],b["composite"])
            self.assertEqual(a["composite"]["base"],self.source)
            cmd=im.command(a,"prompt.txt","output.png")
            self.assertIn("--auto-mask=hat",cmd)
            self.assertNotIn(self.mask,cmd)

    def png(self,file,width,height,fmt,raw):
        subprocess.run(["ffmpeg","-v","error","-f","rawvideo","-pix_fmt",fmt,"-s",f"{width}x{height}",
                        "-i","pipe:0","-frames:v","1",file],env=g.CLEAN,input=raw,check=True)

    def merged(self,invert=False,feather=0,pix_fmt="rgb24"):
        work=self.root/f"{invert}_{feather}"
        work.mkdir()
        spec=dict(width=64,height=32,composite=dict(path=self.root/self.mask,base=self.root/self.source,
                                                    invert=invert,feather=feather))
        prepared=im.prepare_mask(spec,work)
        generated=work/"generated.png"
        self.png(generated,64,32,"rgb24",bytes([191,128,93])*2048)
        out=im.composite_mask(generated,spec,prepared)
        return subprocess.check_output(["ffmpeg","-v","error","-i",out,"-frames:v","1","-pix_fmt",pix_fmt,
                                        "-f","rawvideo","pipe:1"],env=g.CLEAN)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Requires ffmpeg")
    def test_rgb_exact_invert_and_feather(self):
        base=bytes([5,119,233])
        new=bytes([191,128,93])
        self.png(self.root/self.source,64,32,"rgb24",base*2048)
        self.png(self.root/self.mask,64,32,"gray",(bytes(32)+bytes([255])*32)*32)
        self.assertEqual(self.merged(),(base*32+new*32)*32)
        self.assertEqual(self.merged(True),(new*32+base*32)*32)
        soft=self.merged(False,3)
        self.assertTrue(5<soft[31*3]<191 and 5<soft[32*3]<191)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Requires ffmpeg")
    def test_both_publish_the_composite(self):
        from contextlib import nullcontext
        for name in ("python","edit"):(self.root/name).touch()
        before=bytes([3,16,130])
        after=bytes([247,4,7])
        self.png(self.root/self.source,256,256,"rgb24",before*(256*256))
        self.png(self.root/self.mask,256,256,"gray",(bytes(128)+bytes([255])*128)*256)
        media=lambda name:str(self.root/name)
        real=g.run
        def fake_engine(args,*other,**kwargs):
            if str(args[0])=="ffmpeg":return real(args,*other,**kwargs)
            image=args[args.index("--output")+1] if "--output" in args else args[3]
            self.png(image,256,256,"rgb24",after*(256*256))
        with patch.object(still.mp,"inspect"),patch.object(im,"inspect_folder",return_value=(32*g.GIB,None)), \
             patch.multiple(im,MFLUX=self.root,EDIT_ENTRY=self.root/"edit",ENGINES={"edit":self.root/"edit"}), \
             patch.object(g,"room"),patch.object(g,"model_lock",return_value=nullcontext()), \
             patch.object(still,"_prepare"),patch.object(g,"run",side_effect=fake_engine),patch("resource_guard.Budget"):
            qwen=im.resolve(self.root,self.settings,42,media)
            h3=still.resolve({},self.settings,42,media)
            for spec,backend in ((qwen,im),(h3,still)):
                folder=self.root/spec["backend"]
                folder.mkdir()
                backend.render(spec,folder)
                self.assertEqual(list(folder.iterdir()),[folder/"image.png"])
                rgb=subprocess.check_output(["ffmpeg","-v","error","-i",folder/"image.png",
                        "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],env=g.CLEAN)
                self.assertEqual(rgb,(before*128+after*128)*256)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Requires ffmpeg")
    def test_keep_original_alpha(self):
        base=bytes([11,26,245,112])
        new=bytes([191,128,93,255])
        self.png(self.root/self.source,64,32,"rgba",base*2048)
        self.png(self.root/self.mask,64,32,"gray",(bytes(32)+bytes([255])*32)*32)
        self.assertEqual(self.merged(pix_fmt="rgba"),(base*32+new*32)*32)

    @unittest.skipUnless(shutil.which("ffmpeg",path=g.CLEAN["PATH"]),"Requires ffmpeg")
    def test_resize_and_black_mask(self):
        self.png(self.root/self.source,64,32,"rgb24",bytes([7,99,202])*2048)
        self.png(self.root/self.mask,32,16,"rgb24",bytes(3*512))
        with self.assertRaisesRegex(ValueError,"蒙版"):self.merged()
        self.assertEqual(self.merged(True),bytes([191,128,93])*2048)


if __name__=="__main__":unittest.main()
