"""End-to-end stdio checks against synthetic catalogs, with no real requests or inference."""
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

import mcp_local as mcp


class Bridge(unittest.TestCase):
    def setUp(self):
        mcp.shutdown()
        self.addCleanup(mcp.shutdown)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        index=self.folder/"media.db"
        self.img="f"*32+".png"
        self.mov="d"*32+".mp4"
        self.hidden="e"*32+".png"
        db=sqlite3.connect(index)
        db.executescript("""
            CREATE TABLE items(digest TEXT,added INTEGER,hidden INTEGER,title TEXT);
            CREATE TABLE files(path TEXT,digest TEXT,bytes INTEGER);
            """)
        for num,name in enumerate([self.img,self.mov,self.hidden]):
            db.execute("INSERT INTO items VALUES(?,?,?,?)",(name,num,int(name==self.hidden),"Private title"))
            db.execute("INSERT INTO files VALUES(?,?,?)",(name,name,100))
        db.commit()
        db.close()
        self.app=SimpleNamespace(
            guard=threading.RLock(),assets=SimpleNamespace(db=index),submit=Mock(),
            materials=SimpleNamespace(content_type=lambda s:"image/png" if s.endswith(".png") else "video/mp4"),
            active=lambda:["job"],tasks={"job":dict(status="running",note="Private log",step=3,total=20)},
            j=SimpleNamespace(PIKA="pika",catalog_ui=lambda remote=False:dict(
                models=[dict(name=n,variant=n,family="minimax-h3",format="gguf",remix=False,preferred=False,
                             available=True,label="Private name",path="/Private/path") for n in ("ref2va","fl2va")]+([dict(name="wan22_ti2v_5b",variant="t2v",family="video-diffusers",format="diffusers",available=True,modes=["t2v","i2v"],fps=24,local=False)] if remote else []),
                loras=[dict(name="pika",available=True,pika=True,path="/Private/path")],text_encoders=["encoder"])),
            history=lambda:dict(items=[dict(name="20261227-110000-1234abcd.mp4",
                settings=dict(prompt="Private prompt",mode="t2v",width=512,image_path="/Private/image"))]))
        self.addCleanup(self.app.submit.assert_not_called)

    def panel(self,action,**kw):
        return mcp.panel(dict(action=action,**kw),self.app)

    def start(self):
        try:self.panel("enable")
        except PermissionError:self.skipTest("Test sandbox disallows binding Unix sockets. See socketpair tests.")
        return self.panel("config")["config"]["mcpServers"]["stargate"]

    def stdio(self,config,commands):
        lines=[dict(method="initialize",id=1,params=dict(protocolVersion="2025-06-18")),
               dict(method="notifications/initialized"),dict(method="tools/list",id=2)]
        lines.extend(dict(method="tools/call",id=i+3,params=dict(name=name,arguments=arg))
                     for i,(name,arg) in enumerate(commands))
        payload=b"".join(mcp.packet(dict(x,jsonrpc="2.0")) for x in lines)
        result=subprocess.run([config["command"],*config["args"]],env=config["env"],cwd=self.folder,
                              input=payload,capture_output=True,timeout=6,check=True)
        self.assertNotIn(b"Private",result.stdout)
        self.assertNotIn(config["env"]["STARGATE_SESSION"].encode(),result.stdout)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_stdio_protocol_without_session(self):
        cfg=dict(command=mcp.sys.executable,args=["-ISBu",str(Path(mcp.__file__).resolve())],
                 env={"STARGATE_SESSION":"no-session-token"})
        replies=self.stdio(cfg,[("get_queue",{}),("cancel",{}),("accept",{})])
        self.assertEqual(replies[0]["result"]["protocolVersion"],"2025-06-18")
        self.assertEqual({tool["name"] for tool in replies[1]["result"]["tools"]},set(mcp.TOOLS))
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertEqual([r["error"]["code"] for r in replies[3:]],[-32602,-32602])

    def test_socketpair_review_and_metadata(self):
        # Exercise the real handler via anonymous Unix sockets as well as the binding tests.
        session=SimpleNamespace(app=self.app,closed=False,guard=threading.Lock(),pending=None,
                                calls=0,last="",token="fixture-token")
        def call(name,token=session.token,**kw):
            with closing_pair() as (client,server):
                client.sendall(mcp.packet(dict(name=name,token=token,arguments=kw)))
                mcp.LocalRequest(server,None,SimpleNamespace(session=session))
                packet=client.recv(16384)
                self.assertNotIn(b"Private",packet)
                self.assertNotIn(b"fixture-token",packet)
                return json.loads(packet)
        from contextlib import contextmanager
        @contextmanager
        def closing_pair():
            a,b=socket.socketpair()
            with a,b:yield a,b
        self.assertIn("error",call("list_media",token="bad"))
        self.assertIn("error",call("disable"))
        self.assertEqual(call("get_queue")["value"][0]["step"],3)
        self.assertEqual(call("list_models")["value"]["loras"][0]["name"],"pika")
        self.assertEqual(call("list_history")["value"][0]["width"],512)
        self.assertEqual({m["id"] for m in call("list_media")["value"]},{self.img,self.mov})
        proposal=call("stage_video",mode="ref2v",media=[self.img,self.mov],prompt="Ocean",pika=True)
        self.assertFalse(proposal["value"]["generated"])
        self.assertIn("error",call("stage_video",mode="t2v",prompt="second"))
        with patch.object(mcp,"SESSION",session):
            pending=self.panel("status")["pending"]
            with self.assertRaises(ValueError):self.panel("accept",id="wrong")
            chosen=self.panel("accept",id=pending["id"])["accepted"]
            self.assertEqual(chosen["refs"]["images"],[self.img])
            self.assertEqual(chosen["refs"]["videos"],[dict(video=self.mov)])
            self.assertEqual((chosen["steps"],chosen["lora_name"]),(6,"pika"))
            self.assertIsNone(self.panel("status")["pending"])
            with self.assertRaises(ValueError):self.panel("accept",id=pending["id"])
            call("stage_video",mode="i2v",media=[self.img],prompt="Waves")
            self.panel("reject",id=self.panel("status")["pending"]["id"])
            self.assertIsNone(self.panel("status")["pending"])
        session.closed=True
        self.assertIn("error",call("get_queue"))

    def test_opt_in_and_session_revocation(self):
        self.assertFalse(self.panel("status")["enabled"])
        with self.assertRaises(ValueError):self.panel("config")
        config=self.start()
        path=Path(config["env"]["STARGATE_SOCKET"])
        self.assertEqual(path.parent.stat().st_mode&0o777,0o700)
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertNotIn("config",self.panel("status"))
        bad={**config,"env":dict(config["env"],STARGATE_SESSION="wrong_secret")}
        self.assertTrue(self.stdio(bad,[("list_models",{})])[-1]["result"]["isError"])
        self.panel("disable")
        self.assertFalse(path.exists())
        self.start()
        self.assertTrue(self.stdio(config,[("get_queue",{})])[-1]["result"]["isError"])

    def test_read_only_and_allowlist(self):
        config=self.start()
        replies=self.stdio(config,[("get_queue",{}),("list_models",{}),("list_history",{}),
                                   ("list_media",{}),("cancel",{}),("accept",{}),("get_queue",{"log":True})])
        self.assertEqual(replies[0]["result"]["protocolVersion"],"2025-06-18")
        self.assertEqual({tool["name"] for tool in replies[1]["result"]["tools"]},set(mcp.TOOLS))
        queue,catalog,history,media=[json.loads(reply["result"]["content"][0]["text"]) for reply in replies[2:6]]
        self.assertEqual(queue[0]["step"],3)
        self.assertEqual(catalog["loras"][0]["name"],"pika")
        self.assertEqual(history[0]["width"],512)
        self.assertEqual({entry["id"] for entry in media},{self.img,self.mov})
        self.assertEqual([r["error"]["code"] for r in replies[6:8]],[-32602,-32602])
        self.assertTrue(replies[-1]["result"]["isError"])
        self.assertEqual(self.panel("status")["calls"],4)

    def test_review_required_and_no_overwrite(self):
        config=self.start()
        proposal=dict(mode="ref2v",prompt="Blue ocean",media=[self.img,self.mov],pika=True)
        reply=self.stdio(config,[("stage_video",proposal),("stage_video",dict(mode="t2v",prompt="second"))])
        self.assertFalse(reply[-2]["result"]["isError"])
        self.assertTrue(reply[-1]["result"]["isError"])
        pending=self.panel("status")["pending"]
        with self.assertRaises(ValueError):self.panel("accept",id="expired")
        chosen=self.panel("accept",id=pending["id"])["accepted"]
        self.assertEqual(chosen["refs"]["images"],[self.img])
        self.assertEqual(chosen["refs"]["videos"],[dict(video=self.mov)])
        self.assertEqual((chosen["steps"],chosen["lora_name"]),(6,"pika"))
        self.assertIsNone(self.panel("status")["pending"])
        with self.assertRaises(ValueError):self.panel("accept",id=pending["id"])
        self.stdio(config,[("stage_video",dict(mode="i2v",media=[self.img],prompt="Waves"))])
        self.panel("reject",id=self.panel("status")["pending"]["id"])
        self.assertIsNone(self.panel("status")["pending"])

    def test_reject_invalid_drafts(self):
        data=dict(mode="t2v",prompt="Clouds")
        for bad in [dict(prompt=""),dict(prompt="x"*4001),dict(seed=True),dict(width=289),dict(mode="cancel"),
                    dict(mode="i2v",media=["/tmp/file.jpg"]),dict(mode="ref2v",media=[self.hidden]),
                    dict(mode="i2v",media=[self.mov]),dict(seconds=float("nan")),dict(model="missing"),
                    dict(pika=True),dict(auto_start=True),dict(mode="flf2v",media=[self.img])]:
            with self.assertRaises(ValueError):mcp.draft(self.app,dict(data,**bad))
        self.assertEqual(mcp.draft(self.app,data)["steps"],20)

    def test_explicit_cloud_ti2v_stage_no_paid_submission(self):
        cfg=self.start()
        draft=dict(mode="i2v",prompt="Synthetic wave",model="wan22_ti2v_5b",media=[self.img],
                   runtime="hyperstack",gpu="A6000",width=1280,height=736,seconds=2,steps=30,seed=42)
        result=self.stdio(cfg,[("list_models",{}),("stage_video",draft)])
        self.assertFalse(result[-1]["result"]["isError"])
        record=self.panel("status")["pending"]
        p=record["settings"]
        self.assertEqual((p["mode"],p["model"],p["quality"],p["width"],p["height"],p["steps"],p["image_path"]),
                         ("diffusers_video","wan22_ti2v_5b","720",1280,736,30,self.img))
        self.assertEqual((p["requested_runtime"],p["requested_gpu"]),("hyperstack","A6000"))
        self.panel("reject",id=record["id"])
        for bad in (dict(runtime="local"),dict(gpu=""),dict(width=1280,height=704),dict(seconds=6),dict(mode="ref2v"),dict(pika=True)):
            with self.assertRaises(ValueError):mcp.draft(self.app,dict(draft,**bad))
        replies=self.stdio(cfg,[("generate",dict(expected_provider="hyperstack",expected_model="wan22_ti2v_5b",expected_gpu="A6000"))])
        self.assertTrue(replies[-1]["result"]["isError"],"session control still required")
        self.app.submit.assert_not_called()
    def test_no_client_submission_route(self):
        source=(Path(__file__).parent/"ui"/"assistant.js").read_text()
        self.assertIn("reuseSettings(result.accepted)",source)
        for needle in ("/api/generate","/api/cancel","btnGenerate","localStorage","sessionStorage"):
            self.assertNotIn(needle,source)

if __name__=="__main__":unittest.main()
