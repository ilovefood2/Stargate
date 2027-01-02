"""RefMod catalog, extraction protocol and renderer hand-off without Metal."""
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import pipeline as g
import refmods as rm


def write_fixture(path,bundle=False):
    members=[dict(name="角色",kind="image",mode="encode",_format_version=4)]
    shapes=[[1,24,1,4,4]]
    if bundle:
        members.append(dict(name="声线",kind="audio",mode="encode",_format_version=4))
        shapes.append([1,32,2,10])
    meta=dict(kind="bundle",members=members,_format_version=5) if bundle else members[0]
    data={"__metadata__":{"refmod_meta":json.dumps(meta,ensure_ascii=False)}}
    length=0
    for i,shape in enumerate(shapes):
        size=2
        for n in shape:size*=n
        data["ref_"+str(i) if bundle else "latent"]=dict(dtype="F16",shape=shape,data_offsets=[length,length+size])
        length+=size
    raw=json.dumps(data,ensure_ascii=False).encode()
    raw+=b" "*(-len(raw)%8)
    path.write_bytes(struct.pack("<Q",len(raw))+raw+bytes(length))


class RefMods(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.mods=self.root/"refmods"
        self.mods.mkdir()
        patcher=patch.object(rm,"FOLDER",self.mods)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.row=dict(file="local.safetensors",member=-1,strength=.75,copies=2)
        self.spec=dict(mode="ref2v",backend="metal",images=["pic"],videos=[],sounds=[])
        write_fixture(self.mods/self.row["file"])

    @unittest.skipUnless(os.environ.get("STARGATE_TEST_RENDERER"),"Set STARGATE_TEST_RENDERER for native header inspection")
    def test_native_headers(self):
        with patch.object(g,"BIN",Path(os.environ["STARGATE_TEST_RENDERER"])):
            write_fixture(self.mods/"bundle.safetensors",True)
            (self.mods/"broken.safetensors").write_bytes(b"x")
            items=rm.catalog()
            self.assertEqual(items["skipped"],["broken.safetensors"])
            self.assertEqual([(x["member"],x["kind"],x["name"]) for x in items["items"]],
                             [(0,"image","角色"),(1,"audio","声线"),(-1,"image","角色")])
            rm.configure(dict(refmods=[self.row]),self.spec)

    def test_handoff_and_validation(self):
        with patch.object(rm,"inspect",return_value={-1:dict(kind="image")}):
            rm.configure(dict(refmods=[self.row]),self.spec)
            env={}
            rm.environment(self.spec,env)
            self.assertEqual(env["STARGATE_RENDER_REFMOD_STRENGTH1"],"0.75")
            self.assertEqual(env["STARGATE_RENDER_REFMOD_MEMBER0"],"-1")
            self.assertEqual(env["STARGATE_RENDER_REFMOD0"],env["STARGATE_RENDER_REFMOD1"])
            for bad in [dict(strength=0),dict(strength=2),dict(file="../local.safetensors"),
                        dict(copies=5),dict(member=1),dict(strength=float("nan"))]:
                with self.assertRaises(ValueError):rm.configure(dict(refmods=[dict(self.row,**bad)]),self.spec)
            for updates in [dict(backend="mps"),dict(images=["p"]*8),dict(mode="t2v")]:
                with self.assertRaises(ValueError):rm.configure(dict(refmods=[self.row]),dict(self.spec,**updates))

    @patch.object(rm,"audio_samples",return_value=80000)
    def test_source_types_and_guard(self,_probe):
        image="a"*32+".png"
        audio="b"*32+".wav"
        video="c"*32+".mp4"
        body=dict(name="Test",inputs=[image,image],compressed=True)
        self.assertEqual(rm._plan(body,str)[1:3],["1","1"])
        self.assertEqual(rm._plan(dict(body,inputs=[audio]),str)[1:3],["3","0"])
        self.assertEqual(rm._plan(dict(body,inputs=[video]),str)[1:3],["2","1"])
        for override in [dict(inputs=[audio,image]),dict(inputs=[image]*33),dict(seconds=1),dict(seconds=16),dict(cap=9000),
                         dict(name="../outside"),dict(inputs=["bad"]),dict(steps=-1)]:
            with self.assertRaises(ValueError):rm._plan(dict(body,**override),str)
        with self.assertRaises(ValueError):rm.handle(dict(body,action="extract"),str,lambda:["job"])

    def test_worker_publishes_only_valid_output(self):
        model=self.root/"vae.safetensors"
        model.write_bytes(b"fixture")
        audio=self.root/"sample.wav"
        audio.write_bytes(b"x")
        def run(cmd,work):
            if cmd[0]==g.BIN:
                self.assertEqual(cmd[1],"extract-refmod")
                self.assertEqual(cmd[5:7],["3","0"])
                self.assertEqual(Path(cmd[12]).name,"audio.wav")
                self.assertEqual((work/"Ref2VA/audio_vae/model.safetensors").resolve(),model.resolve())
                write_fixture(cmd[3])
        with patch.object(rm,"audio_samples",return_value=80000):
            args=rm._plan(dict(name="Audio",inputs=["c"*32+".wav"]),lambda _:str(audio))
        with patch.object(g,"host_model_lock_path",return_value=self.root/".fixture-host.lock"),\
             patch.object(rm,"_state",{}),patch.object(g,"MODELS",self.root),patch.object(rm.mp,"read",return_value={}),\
             patch.object(rm.mp,"path",return_value=model),patch.object(rm.mp,"inspect"),patch.object(rm,"_run",side_effect=run),\
             patch.object(rm,"inspect",return_value={-1:dict(kind="audio")}):
            rm._extract(args)
            self.assertFalse(rm.busy())
            self.assertFalse(rm._state.get("error"),rm._state)
            self.assertTrue((self.mods/rm._state["saved"]).is_file())
            self.assertFalse(any(self.mods.glob(".extract-*")))


if __name__=="__main__":unittest.main()
