import json
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch, Mock
import unittest
import zipfile

import advanced
import creative
import mcp_local
import mcp_ops


class Creative(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.runtime=self.root/"runtime"
        for p in (patch.object(Path,"home",return_value=self.root),patch.dict(os.environ,{},clear=True)):
            p.start()
            self.addCleanup(p.stop)
        self.key="stargate-drama"

    def run_command(self,action,client="codex",key=None):
        return creative.handle(dict(action=action,client=client,id=key or self.key),self.runtime)

    def test_clients_and_lifecycle(self):
        for client in ("codex","opencode","claude","cursor"):
            for key in creative.CATALOG:
                self.run_command("install",client,key)
            listing=self.run_command("list",client)
            self.assertEqual(len(listing["items"]),6)
            self.assertTrue(all(i["state"]=="current" for i in listing["items"]))
            path=creative.folder(client)/self.key/"example.md"
            orig=path.read_bytes()
            path.write_text("local")
            self.assertEqual(self.run_command("list",client)["items"][0]["state"],"changed")
            self.run_command("install",client)
            self.assertEqual(path.read_bytes(),orig)
            self.run_command("restore",client)
            self.assertEqual(path.read_text(),"local")
            self.run_command("remove",client)
            self.assertFalse(path.exists())
            self.run_command("restore",client)
            self.assertEqual(path.read_text(),"local")

    def test_conflicts(self):
        root=creative.folder("codex")
        root.mkdir(parents=True)
        path=root/self.key
        path.symlink_to(self.root)
        for action in ("install","restore","remove"):
            with self.assertRaises(ValueError):self.run_command(action)
        path.unlink()
        path.mkdir()
        (path/"SKILL.md").write_text("name: unrelated")
        with self.assertRaises(ValueError):self.run_command("install")
        self.assertEqual((path/"SKILL.md").read_text(),"name: unrelated")
        for key in ("../test","bad","/tmp"):
            with self.assertRaises(ValueError):self.run_command("read",key=key)
            with self.assertRaises(ValueError):self.run_command("install",client=key)

    def test_zip_and_read(self):
        with zipfile.ZipFile(self.run_command("export",key="all")["path"]) as z:
            self.assertEqual(len(z.namelist()),18)
            self.assertIsNone(z.testzip())
            for key in creative.CATALOG:
                doc=self.run_command("read",key=key)
                self.assertEqual(z.read(key+"/SKILL.md").decode(),doc["text"])
                self.assertIn("name: "+key,doc["text"])
                self.assertEqual(z.read(key+"/example.md").decode(),doc["example"])

    def test_guidance(self):
        for guide in ("apg","norm","tcfg","zero_star"):
            opt=dict(guidance_mode=guide)
            with self.assertRaises(ValueError):advanced.configure(opt,{}, {},None)
            opt.update(cfg=1.5,slg=dict(layers=[4,6],start=0,end=.6,strength=.3))
            spec={}
            self.assertTrue(advanced.configure(opt,spec,{},None))
            self.assertEqual(spec["guidance_mode"],guide)
            self.assertEqual(spec["slg"],opt["slg"])
            with self.assertRaises(ValueError):advanced.configure(opt,{}, {},None,remote=True)
            for layers in ([],[50],[1,1],[True]):
                opt["slg"]["layers"]=layers
                with self.assertRaises(ValueError):advanced.configure(opt,{}, {},None)
        for method in ("merge","bypass"):
            spec=dict(model="x.safetensors",lora="y")
            self.assertTrue(advanced.configure(dict(lora_mount=method),spec,{},None))
            self.assertEqual(spec["lora_mount"],method)

    def test_mcp_control_window(self):
        app=SimpleNamespace(RT=self.runtime,submit=Mock())
        s=SimpleNamespace(app=app,control=False,command=None,closed=False,guard=threading.Lock(),
                          pending=None,calls=0,last="")
        def tool(name,**kwargs):return mcp_ops.execute(s,name,kwargs,None,None)
        def panel(action,**kwargs):return mcp_local.panel(dict(action=action,**kwargs),app)
        self.assertEqual(len(tool("list_skills")),6)
        for name in ("generate","get_form","get_log","cancel_all","release_memory"):
            with self.assertRaises(ValueError):tool(name)
        with patch.object(mcp_local,"SESSION",s):
            panel("control",on=True)
            with self.assertRaises(ValueError):tool("set_form",seed=True)
            with self.assertRaises(ValueError):tool("set_form",path="/tmp")
            with self.assertRaises(ValueError):tool("generate",cloud=True)
            result=[]
            def run():
                try:result.append(tool("set_form",seed=52))
                except ValueError:result.append("revoked")
            for cancel in (False,True):
                th=threading.Thread(target=run)
                th.start()
                for _ in range(50):
                    msg=panel("take")
                    if msg:break
                    time.sleep(.01)
                cmd=msg["command"]
                self.assertEqual(cmd["args"],{"seed":52})
                self.assertFalse(panel("take"))
                if cancel:panel("control",on=False)
                else:panel("reply",id=cmd["id"],response=dict(value=52))
                th.join(2)
                self.assertFalse(th.is_alive())
                with self.assertRaises(ValueError):panel("reply",id=cmd["id"],response={})
            self.assertEqual(result,[52,"revoked"])
        app.submit.assert_not_called()
