"""Offline regression fixtures for the local Metal long-take workflow."""
import base64
import contextlib
import io
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jobs as j
import longform
import take_latent as lt
import takes


def put(path,w,h,n,x):
    path.write_bytes(lt.head(w,h,n)+struct.pack('<f',x)*((lt.size(w,h,n)-36)//4))


def value(path,index):
    with path.open("rb") as f:
        f.seek(lt.HEADER.size+index*4)
        return struct.unpack("<f",f.read(4))[0]


class Takes(unittest.TestCase):
    def setUp(self):
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        weight=self.root/"dummy.safetensors"
        weight.write_bytes(b"dummy")
        stack.enter_context(patch.object(j,"HISTORY",self.root))
        stack.enter_context(patch.object(j,"catalog",return_value=({j.FL:weight,j.REF:weight},{j.CLIP:weight},{},{})))
        stack.enter_context(patch.object(j.mp,"read",return_value={}))
        stack.enter_context(patch.dict(j.mp.DEFAULTS,clip=weight,video=weight,audio=weight))
        stack.enter_context(patch.dict(j.mp.OPTIONAL,latent2x=self.root/"absent"))
        stack.enter_context(patch.object(j.g,"room"))
        stack.enter_context(patch.object(lt,"decode",self.decode))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.number=0
        self.calls=[]
        self.encode=False

    def draft(self,n=390,**opts):
        return dict(model=j.FL,params=dict(mode="t2v",prompt="go",seed=42,seconds=n/24,
            width=128,height=128,steps=4,sampler_name="euler",duration_mode="manual",
            longform=dict(window=141,overlap=39,chain=True,**opts)))

    def metal(self,s,dest,tmp):
        self.calls.append(s.copy())
        self.assertTrue(s["latent_only"])
        for key in ("initial","suffix_latent","continue_latent"):
            if key in s:self.assertTrue(s[key].is_file())
        put(s["save_latent"],s["width"],s["height"],s["frames"],len(self.calls))

    def decode(self,s,src,out,tmp,frames,style):
        self.frames=frames
        self.timeline=src.read_bytes()
        if self.encode:
            j.g.ff("-f","lavfi","-i","testsrc2=size=128x128:r=24","-f","lavfi","-i",
                "anullsrc=r=32000:cl=stereo","-t",str(frames/24),"-c:v","libx264",
                "-preset","ultrafast","-c:a","aac",out)
        else:out.write_bytes(b"video")

    def render(self,data):
        self.number+=1
        dest=self.root/f'20261230-100000-{self.number:08x}'
        dest.mkdir()
        # Admission and rendering are separate resolves of the same request.
        j.resolve(data)
        s=j.resolve(data)
        with tempfile.TemporaryDirectory(dir=dest) as folder:
            longform.render(s,dest,Path(folder),self.metal)
        (dest/"native.mp4").rename(dest/"video.mp4")
        return dest

    def edit(self,parent,op,start,end,**opts):
        return takes.request(dict(action=op,source=parent.name+".mp4",start=start,end=end,**opts))

    def test_retake_keeps_neighbors_and_locks_end(self):
        old=self.render(self.draft())
        self.assertEqual(len(self.calls),4)
        before=[takes.cached(old,i).read_bytes() for i in range(4)]
        child=self.render(self.edit(old,"retake",1,1,prompts=["turn"]))
        self.assertEqual(len(self.calls),5)
        s=self.calls[-1]
        self.assertEqual((s["overlap"],s["suffix_frames"],s["prompt"]),(39,39,"turn"))
        self.assertEqual(takes.summary(child)["parent"],old.name+".mp4")
        self.assertEqual(takes.summary(child)["prompt"],"go || turn || go || go")
        for i,raw in enumerate(before):
            self.assertEqual(takes.cached(old,i).read_bytes(),raw)
            self.assertEqual(takes.cached(old,i).samefile(takes.cached(child,i)),i!=1)
        changed=takes.cached(child,1)
        self.assertEqual(value(changed,0),5)
        self.assertEqual(value(changed,(lt.vt(141)-1)*64),2)
        self.assertEqual(value(changed,(changed.stat().st_size-36)//4-1),2)
        shutil.rmtree(old)
        self.assertTrue(takes.cached(child,2).is_file())
        self.render(self.edit(child,"export",0,3))
        self.assertEqual(len(self.calls),5)

    def test_queue_and_published_settings(self):
        import studio_server as server
        import queue,json
        old=self.render(self.draft())
        with patch.multiple(server,HISTORY=self.root,tasks={},running={},source_of={},waiting=queue.Queue()):
            job=server.submit(self.edit(old,"export",2,2))
            kid=job["job_id"]
            meta=json.loads((self.root/kid/"job.json").read_text())
            self.assertEqual(server.source_of[kid],old.name+".mp4")
            self.assertEqual((meta["mode"],meta["length"]),("excerpt",102))
            self.assertEqual(server.waiting.get()[1]["take_edit"]["action"],"export")

    def test_cut_and_title(self):
        old=self.render(self.draft())
        child=self.render(self.edit(old,"branch",1,3,prompts=["cut","b","c"],cut=True))
        self.assertNotIn("continue_latent",self.calls[4])
        self.assertIn("continue_latent",self.calls[5])
        takes.rename(dict(source=child.name+".mp4",name="Night"))
        self.assertEqual(takes.summary(child)["title"],"Night")
        self.assertEqual(takes.summary(old)["title"],"")
        with self.assertRaises(ValueError):
            takes.rename(dict(source=child.name+".mp4",name="../a"))
        with self.assertRaises(ValueError):
            j.resolve(self.edit(old,"branch",1,3,prompts=["a","b","c"],offset=17,cut=True))

    def test_fork_uses_partial_prefix(self):
        old=self.render(self.draft())
        child=self.render(self.edit(old,"branch",1,3,prompts=["a","b","c"],offset=34))
        self.assertEqual(len(self.calls),7)
        self.assertEqual(self.calls[4]["frames"],107)
        self.assertEqual(value(takes.cached(child,1),0),2)
        self.assertEqual(value(takes.cached(child,1),lt.vt(73)*64),5)
        self.assertEqual(self.frames,390)
        self.assertEqual(takes.summary(child)["offset"],34)

    def test_loop_ends_on_first_condition(self):
        src=self.render(self.draft(1440,loop=True))
        self.assertEqual(self.frames%17,0)
        self.assertEqual(self.calls[-1]["suffix_frames"],5)
        self.assertEqual(struct.unpack('<f',self.timeline[-4:])[0],1)
        self.assertEqual(lt.HEADER.unpack(self.timeline[:36])[-1],self.frames+5)
        child=self.render(self.edit(src,"retake",0,0,prompts=["turn"]))
        self.assertEqual(value(takes.cached(child,0),0),1)

    def test_refine_only_samples_one_window(self):
        old=self.render(self.draft())
        def resize(src,out,w,h,weights,folder):
            n=lt.HEADER.unpack(src.read_bytes()[:36])[-1]
            put(out,w,h,n,value(src,0))
        with patch.object(lt,"resize",resize):
            child=self.render(self.edit(old,"refine",1,1,ratio=1.5,strength=.2))
        self.assertEqual(len(self.calls),5)
        self.assertEqual(self.calls[-1]["refine_amount"],.2)
        self.assertEqual(self.calls[-1]["steps"],4)
        self.assertEqual(takes.summary(child)["width"],192)
        self.assertEqual(takes.summary(child)["resizer"],"linear")
        self.assertEqual(takes.summary(old)["width"],128)
        self.render(self.edit(child,"export",0,3))
        self.assertEqual(len(self.calls),5)

    def test_corrupt_cache_and_invalid_operations_fail_before_sampling(self):
        old=self.render(self.draft())
        for op,a,b,extra in [
            ("branch",1,3,dict(prompts=["a","b","c"],offset=1)),
            ("branch",1,1,dict(prompts=["a"])),("retake",1,1,dict(prompts=["x || y"])),
            ("export",-1,0,{}),("refine",1,2,dict(strength=10)),("bad",0,1,{})]:
            with self.assertRaises(ValueError):j.resolve(self.edit(old,op,a,b,**extra))
        with self.assertRaises(ValueError):
            takes.request(dict(action="export",source="../no.mp4",start=0,end=2))
        takes.cached(old,1).write_bytes(b"x")
        with self.assertRaises(ValueError):j.resolve(self.edit(old,"export",0,2))

    def test_portrait_uses_one_face_and_rejects_ambiguous_input(self):
        import reference_face
        data=self.draft(face=True)
        data.update(model=j.REF)
        data["params"].update(mode="ref2v",refs=dict(images=["pic"],videos=[],audios=[]))
        face=dict(width=80,height=60,faces=[dict(x=62,y=20,side=48)])
        with patch.object(j,"media",return_value="example"),patch.object(reference_face,"preview",
                side_effect=[face,dict(before="data:image/png;base64,"+base64.b64encode(b"image").decode())]) as preview:
            self.render(data)
            self.assertEqual(preview.call_args.args[0]["crop"],[32,0,48])
            self.assertTrue(all(len(x["images"])==2 for x in self.calls))
        with patch.object(reference_face,"preview",return_value=dict(faces=[{},{}])),self.assertRaises(ValueError):
            takes.face_reference(dict(images=["example"]),self.root)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs ffmpeg")
    def test_sixty_seconds_and_range_export(self):
        self.encode=True
        old=self.render(self.draft(1440))
        info,duration,audio=j.g.probe(old/"video.mp4")
        self.assertTrue(audio)
        self.assertEqual((int(info["nb_frames"]),duration),(1440,60))
        self.assertEqual(lt.HEADER.unpack(self.timeline[:36])[7],lt.at(lt.HEADER.unpack(self.timeline[:36])[8]))
        n=len(self.calls)
        excerpt=self.render(self.edit(old,"export",1,2))
        self.assertIsNone(takes.summary(excerpt))
        info,duration,audio=j.g.probe(excerpt/"video.mp4")
        self.assertTrue(audio)
        self.assertEqual(int(info["nb_frames"]),204)
        excerpt=self.render(self.edit(old,"export",8,9))
        self.assertEqual(int(j.g.probe(excerpt/"video.mp4")[0]["nb_frames"]),204)
        self.assertEqual(len(self.calls),n)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs ffmpeg")
    def test_import_trim_old_video_and_export_with_missing_sampler(self):
        old=self.root/"20261230-111111-aaaabbbb"
        old.mkdir()
        path=old/"video.mp4"
        j.g.ff("-f","lavfi","-i","testsrc2=size=160x128:r=30","-t","8","-c:v","libx264",path)
        original=path.read_bytes()
        data=takes.request({"action":"import","library":old.name+".mp4","in":1,"out":6.5})
        orig=j.g.run
        encoded=[]
        def enc(args,*a,**kw):
            if args[1]!="tail":return orig(args,*a,**kw)
            w,h,n=map(int,args[4:7])
            self.assertEqual(int(j.g.probe(args[3])[0]["nb_frames"]),n)
            encoded.append(n)
            put(args[7],w,h,n,len(encoded))
        with patch.object(j.g,"run",enc):
            src=self.render(data)
        self.assertEqual(encoded,[90,73])
        self.assertEqual(self.frames,132)
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(takes.summary(src)["action"],"import")
        with patch.object(j,"catalog",side_effect=AssertionError("no sampler needed")):
            self.render(self.edit(src,"export",0,1))
        self.assertFalse(self.calls)
        self.render(self.edit(src,"retake",1,1,prompts=["look up"]))
        self.assertEqual(len(self.calls),1)
        with self.assertRaises(ValueError):
            takes.request({"action":"import","library":old.name+".mp4","in":8,"out":10})

    def test_face_cache_export_does_not_open_missing_reference(self):
        data=self.draft(face=True)
        data.update(model=j.REF)
        data["params"].update(mode="ref2v",refs=dict(images=["photo"],videos=[],audios=[]))
        with patch.object(j,"media",return_value="example"),patch.object(takes,"face_reference",return_value="crop"):
            old=self.render(data)
        with patch.object(j,"media",side_effect=AssertionError("picture missing")):
            self.render(self.edit(old,"export",0,3))
        self.assertEqual(len(self.calls),4)

    def test_all_window_shapes_and_audio_clock(self):
        for window in longform.WINDOWS:
            for overlap in longform.OVERLAPS:
                parts=list(longform.windows(1440,window,overlap))
                paths=[]
                for i,(_,n,_,_) in enumerate(parts):
                    path=self.root/f"{i}.h3lt"
                    put(path,128,128,n,i+1)
                    paths.append(path)
                out=self.root/f"merged{window}-{overlap}"
                lt.assemble(paths,parts,128,128,out)
                last=parts[-1][0]+parts[-1][1]
                self.assertEqual(last,1450)
                lt.check(out,128,128,last)
                for i,(start,n,_,skip) in enumerate(parts):
                    self.assertEqual(value(out,(start//17*5+(lt.vt(skip) if skip else 0))*64),i+1)
                    self.assertEqual(value(out,24*lt.vt(last)*64+lt.at(start+skip)),i+1)
                with self.assertRaises(ValueError):lt.assemble(paths[:-1],parts,128,128,self.root/"partial")


if __name__=="__main__":unittest.main()
