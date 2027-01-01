"""Portable timed storyboard verification; no user media or cloud access."""
import copy,hashlib,io,json,stat,struct,tempfile,unittest,zipfile,zlib
from pathlib import Path
from unittest.mock import patch
import materials
import storyboard_bundle as sb
import storyboard
import asset_trash


def png(i):
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(data,zlib.crc32(kind)))
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",16,16,8,2,0,0,0))+chunk(b"IDAT",zlib.compress((b"\0"+bytes([i*17,55,99])*16)*16))+chunk(b"IEND",b"")


def fixture():
    p=dict(stargate_preset="generation",version=2,kind="video",family="ltx25",model="ltx25_distilled_22b",mode="flf2v",
           controls=dict(prompt="Test",vmRes="720",vmAspect="landscape",vmSec="2",vmSeed="42",vmSteps="11",
                         vmQuality="720",vmLtxOffload="disk",vmLtxStrength="0.8"),
           compute=dict(provider="hyperstack",gpu="A6000",standard=True,cache=True),
           extensions=dict(adapters=[],dials=[],short_edge=None))
    shots=[];files={};n=0
    for length,indices in [(65,[0,64]),(96,[0,17,39,55,95]),(80,[0,39,79])]:
        keys=[]
        for i in indices:
            name=f"anchors/fixture-{n}.png";files[name]=png(n);n+=1;keys.append(dict(frame=i,file=name))
        shots.append(dict(title="Synthetic shot",frames=length,seed=42,prompt="Synthetic landscape",keyframes=keys))
    return dict(stargate_storyboard="timeline",version=1,title="Synthetic board",fps=24,preset=p,shots=shots),files


def archive(m,files,extra=None,compression=zipfile.ZIP_STORED):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",compression=compression) as z:
        z.writestr("manifest.json",json.dumps(m))
        for name,data in files.items():z.writestr(name,data)
        if extra:extra(z)
    return b.getvalue()


class PortableBundle(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)/"uploads";self.folder.mkdir()
        self.library=materials.Library(self.folder)
        self.m,self.files=fixture()
    def receive(self,b,expected=None):return sb.receive(io.BytesIO(b),len(b),self.library,expected)
    def test_real_preview_import_and_dedup(self):
        b=archive(self.m,self.files);h=hashlib.sha256(b).hexdigest()
        with patch.object(self.library,"receive",side_effect=AssertionError("no preview write")):
            preview=self.receive(b)
        self.assertEqual(preview["digest"],h);self.assertEqual(preview["manifest"],self.m)
        self.assertEqual(preview["total_frames"],241);self.assertEqual(len(preview["anchors"]),10)
        self.assertTrue(all(a["width"]==a["height"]==16 and a["thumbnail"] for a in preview["anchors"]))
        self.assertEqual(list(self.folder.iterdir()),[])
        with self.assertRaisesRegex(ValueError,"改变"):self.receive(b,"0"*64)
        self.assertEqual(list(self.folder.iterdir()),[])
        actual=self.receive(b,h);self.assertEqual(actual["manifest"],self.m)
        self.assertEqual(len(actual["assets"]),10);self.assertEqual(len(list(self.folder.iterdir())),10)
        for name,ident in actual["assets"].items():self.assertEqual((self.folder/ident).read_bytes(),self.files[name])
        self.assertEqual(actual,self.receive(b,h))
        self.assertEqual(asset_trash.ids(list(actual["assets"].values())),set(actual["assets"].values()))
    def test_saved_portable_project_retains_original_model_and_parameters(self):
        b=archive(self.m,self.files);result=self.receive(b,hashlib.sha256(b).hexdigest())
        rows=[]
        for shot in self.m["shots"]:
            rows.append(dict(prompt=0,checked=True,carry="off",exact=dict(frames=shot["frames"],fps=24),
                             bundleModel=self.m["preset"]["model"],bundleFamily="ltx25",
                             anchorFrames=[dict(frame=k["frame"],path=result["assets"][k["file"]]) for k in shot["keyframes"]]))
        data=dict(mode="diffusers_video",model=self.m["preset"]["model"],prompt="Synthetic workbench",board=dict(
            prompts=["Synthetic landscape"],rows=rows,merge=True,relay=False,vary=False,portable_preset=copy.deepcopy(self.m["preset"])))
        saved=storyboard.handle(dict(op="save",title="Synthetic portable",data=data),self.library)
        stored=saved["presets"][0]["data"]
        self.assertEqual(stored["board"]["portable_preset"],self.m["preset"])
        self.assertEqual(asset_trash.ids(stored["board"]),set(result["assets"].values()))
        self.assertNotIn("node_id",json.dumps(stored["board"]["portable_preset"]))
        modified=copy.deepcopy(data);modified.update(model="selected-other-model",mode="flf2v")
        changed=storyboard.handle(dict(op="save",title="Independent target",data=modified),self.library)
        other=next(p["data"] for p in changed["presets"] if p["title"]=="Independent target")
        self.assertEqual(other["model"],"selected-other-model")
        self.assertEqual(other["board"]["portable_preset"],self.m["preset"])
        for alter in (lambda d:d["board"].update(relay=True),
                      lambda d:d["board"]["rows"][1]["anchorFrames"][2].update(frame=17),
                      lambda d:d["board"]["portable_preset"]["compute"].update(node_id="forbidden")):
            bad=copy.deepcopy(data);alter(bad)
            with self.assertRaises(ValueError):storyboard.handle(dict(op="save",title="Invalid",data=bad),self.library)
        self.assertEqual(len(storyboard.handle(dict(op="list"),self.library)["presets"]),2)
    def test_strict_zip_and_unchanged_library(self):
        def symlink(z):
            info=zipfile.ZipInfo("anchors/link.png");info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(info,b"target")
        for extra in (lambda z:z.writestr("../escaping.png",b"x"),lambda z:z.writestr("/abs.png",b"x"),symlink,
                      lambda z:z.writestr("anchors/extra.png",png(12)),lambda z:z.writestr("anchors/FIXTURE-0.png",png(12))):
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError):self.receive(archive(self.m,self.files,extra=extra))
        with self.assertRaises(ValueError):self.receive(archive(self.m,self.files,compression=zipfile.ZIP_DEFLATED))
        for files in ({k:v for k,v in self.files.items() if k!="anchors/fixture-0.png"},
                      dict(self.files,**{"anchors/fixture-0.png":b"invalid"}),
                      dict(self.files,**{"anchors/fixture-0.png":self.files["anchors/fixture-1.png"]})):
            with self.assertRaises(ValueError):self.receive(archive(self.m,files))
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_incompatible_or_invalid_manifest(self):
        for alter in (lambda m:m.update(fps=16),lambda m:m["preset"]["controls"].update(vmRes="1080",vmQuality="1080"),
                      lambda m:m["preset"]["compute"].update(node_id="fixture"),lambda m:m["preset"].update(mode="i2v"),
                      lambda m:m["shots"][1]["keyframes"][2].update(frame=17),
                      lambda m:m["shots"][1]["keyframes"][2].update(file="/tmp/image.png"),
                      lambda m:m["shots"][1].update(frames=121),lambda m:m["preset"].update(family=[]),
                      lambda m:m["preset"]["extensions"].update(short_edge=float("nan"))):
            x=copy.deepcopy(self.m);alter(x)
            with self.assertRaises(ValueError):self.receive(archive(x,self.files))
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_other_compatible_model_first_last(self):
        m=copy.deepcopy(self.m);m["fps"]=16;m["preset"].update(family="vace",model="wan_vace_14b")
        for k in ("vmLtxOffload","vmLtxStrength"):m["preset"]["controls"].pop(k)
        m["preset"]["controls"].update(vmQuality="native",vmSteps="30")
        m["shots"]=m["shots"][:1]
        files={k:v for k,v in self.files.items() if k in {a["file"] for a in m["shots"][0]["keyframes"]}}
        self.assertEqual(self.receive(archive(m,files))["total_frames"],65)

if __name__=="__main__":unittest.main()
