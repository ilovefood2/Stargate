"""Subscriptions, private project continuity, token reporting and visible motion diagnostics.
These tests never launch a real subscription client or send a request.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch,Mock

import director_cli
import director_series
import glimmer
import storyboard


class SeriesTests(unittest.TestCase):
    def test_long_script_allows_a_single_longer_turn(self):
        short=director_cli.google_deadline("A moment", "shots")
        self.assertGreater(director_cli.google_deadline("雨"*8000, "shots"),short)
        self.assertGreater(director_cli.google_deadline("A scene", "auto"),short)

    def test_capture_is_text_and_has_no_postproduction_controls(self):
        shape=director_cli.schema("auto")["properties"]["shots"]["items"]
        self.assertIn("capture",shape["required"])
        self.assertNotIn("finish",shape["properties"])
        capture=shape["properties"]["capture"]
        self.assertEqual(set(capture["required"]),{"frame","cue","landing","response","cast","light",
                                                    "focus","move","pace","ambience","lines"})
        self.assertEqual(set(capture["properties"]["lines"]["items"]["required"]),
                         {"speaker","id","language","kind","when","text"})
        self.assertNotIn("capture",director_cli.schema("shots")["properties"]["shots"]["items"]["properties"])

    def test_project_preference_does_not_start_or_authorize_a_client(self):
        with tempfile.TemporaryDirectory() as root,patch.object(director_cli.g,"RUNTIME",Path(root)), \
             patch.object(director_cli,"command") as client:
            self.assertEqual(director_cli.project_choice(),"local")
            for p in ("codex","antigravity","local"):
                self.assertEqual(director_cli.project_choice(p),p)
                self.assertEqual(director_cli.project_choice(),p)
            with self.assertRaises(ValueError):director_cli.project_choice("hosted")
            client.assert_not_called()

    def test_resume_and_concurrent_edits(self):
        with tempfile.TemporaryDirectory() as root:
            post=lambda **k:director_series.command(root,k)
            data=dict(story="A quiet turning point",episodes=[],runtime=dict(model="magi2_w4a8"))
            draft=post(op="create",data=data)
            self.assertEqual(post(op="load",id=draft["id"])["data"],data)
            data["episodes"].append(dict(title="Scene",arc="Find the key",done=["20270101-121314-abcabc12.mp4"]))
            latest=post(op="save",**draft,data=data)
            self.assertEqual(post(op="list")["items"][0]["revision"],2)
            with self.assertRaises(ValueError):post(op="save",**draft,data=data)
            for extra in (dict(ticket="bad"),dict(episodes=[dict(title="a",arc="b",done=["../x.mp4"])]),
                          dict(runtime={"licenses":[0]})):
                with self.assertRaises(ValueError):post(op="save",**latest,data=dict(data,**extra))

    def test_acting_requires_visible_evidence(self):
        sample=dict(requested=8,samples=8,faces=0,gesture=True,head=False,mouth=True,eyes=True)
        self.assertIn("无法判断",storyboard.acting_note(sample))
        self.assertIn("复看",storyboard.acting_note(dict(sample,faces=7,mouth=False,eyes=False)))
        self.assertIn("眼部",storyboard.acting_note(dict(sample,faces=6)))

    def test_local_usage(self):
        body=dict(choices=[dict(message=dict(content='{}'),finish_reason="stop")],
                  usage=dict(prompt_tokens=212,completion_tokens=133,total_tokens=345))
        local=glimmer.local_assistant
        server=dict(model="any-local-model",port=8082,ready=True)
        with patch.object(local,"target",return_value=server),patch.object(local,"call",return_value=body):
            result=local.run(server,glimmer.messages(dict(mode="ask",text="hi")),None)
            self.assertEqual(result["usage"],body["usage"])

    def test_loopback_discovery_ambiguity_and_swap(self):
        local=glimmer.local_assistant
        services={8081:"server1"}
        def get(port,path):
            if port not in services:raise ValueError("offline")
            if path=="/props":return dict(modalities={"vision":False})
            self.assertEqual(path,"/v1/models")
            return {"data":[{"id":services[port]}]}
        with patch.object(local,"call",side_effect=get):
            self.assertEqual(local.discover(),dict(port=8081,ready=True,vision=False,model="server1"))
            services[8082]="server2"
            self.assertFalse(local.discover()["ready"])
            self.assertEqual(local.discover(8082)["model"],"server2")
            services.pop(8081)
            self.assertEqual(local.discover()["port"],8082)
            with self.assertRaisesRegex(ValueError,"切换"):
                local.target(dict(local_target=dict(port=8081,model="server1")))
            for port in (True,-1,80,65536,"8082",1.5):
                with self.assertRaises(ValueError):local.discover(port)

    def test_reject_key_or_unconfirmed(self):
        for provider in director_cli.MODELS:
            for changes in ({},{"confirmed":True,"key":"not-accepted"},{"confirmed":True,"mode":"ask"}):
                req=dict(action="start",mode="director",provider=provider,text="t",format="auto")
                req.update(changes)
                with self.assertRaises(ValueError):glimmer.Assistant().handle(req,False)
            with patch.object(director_cli.subprocess,"run",return_value=SimpleNamespace(
                    stdout=b"Logged in using API Key",stderr=b"",returncode=0)):
                with self.assertRaises(ValueError):director_cli.verify(provider,["mock"],"/tmp")

    def test_accounts_no_api_or_tools(self):
        real_popen=subprocess.Popen
        for name in director_cli.MODELS:
            owner=SimpleNamespace(lock=threading.RLock(),cancelled=threading.Event())
            chat=glimmer.messages(dict(mode="director",text="private film idea",provider=name))
            def process(cmd,**kwargs):
                self.assertNotIn("private film idea",str(cmd))
                self.assertNotIn("OPENAI_API_KEY",kwargs["env"])
                self.assertNotIn("GEMINI_API_KEY",kwargs["env"])
                self.assertIn(director_cli.MODELS[name],cmd)
                if name in director_cli.CODEX:
                    self.assertIn("read-only",cmd)
                    self.assertIn("--ignore-user-config",cmd)
                    Path(kwargs["cwd"],"answer.json").write_text('{"title":"OK"}')
                    answer={"type":"turn.completed","usage":{"input_tokens":35,"output_tokens":12}}
                else:
                    self.assertIn("read_file(*)",str(cmd))
                    self.assertIn("--no-server",cmd)
                    script="""import json,sys
msg=json.loads(sys.stdin.readline())
assert msg["event"]=="user" and "private film idea" in msg["message"]["content"]
print(json.dumps({"event":"step_update","step_update":{"text_delta":"discard me"}}),flush=True)
print(json.dumps({"event":"result","result":{"status":"SUCCESS","structured_output":{"title":"OK"},
                                            "usage":{"input_tokens":30,"output_tokens":12,"total_tokens":42}}}),flush=True)
assert sys.stdin.read()==""
"""
                    return real_popen([sys.executable,"-IBc",script],**kwargs)
                def communicate(data,timeout):
                    self.assertIn(b"private film idea",data)
                    return json.dumps(answer).encode(),None
                return SimpleNamespace(communicate=communicate,returncode=0,poll=lambda:0)
            with patch.object(director_cli,"client",return_value="fixture"),patch.object(director_cli,"verify"), \
                    patch.object(director_cli.subprocess,"Popen",side_effect=process):
                result=director_cli.run(name,chat,"auto",owner)
                self.assertEqual(json.loads(result["text"]),dict(title="OK"))
                if name in director_cli.CODEX:self.assertEqual(result["usage"]["total_tokens"],47)
                else:self.assertEqual(result["usage"]["total_tokens"],42)

    def google_pipe(self,script,**timeouts):
        with subprocess.Popen([sys.executable,"-IBc","import sys,json,time\n"+script],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            line=director_cli._google_turn(proc,b'{"event":"user"}\n',threading.Event(),**timeouts)
            self.assertIsNotNone(proc.poll())
            return director_cli.read_reply("antigravity",line,None)

    def test_google_terminal_result_does_not_wait_for_exit(self):
        result=self.google_pipe("""
assert sys.stdin.readline()
print('{"event":"init"}',flush=True)
msg=json.dumps(dict(event='result',result=dict(status='SUCCESS',response='{"summary":"雨夜"}')),
               ensure_ascii=False).encode()
assert not __import__('select').select([sys.stdin],[],[],0)[0], 'stdin already closed'
sys.stdout.buffer.write(msg[:-6]);sys.stdout.buffer.flush()
time.sleep(.02)
sys.stdout.buffer.write(msg[-6:]+b'\\n');sys.stdout.buffer.flush()
time.sleep(30)
""",total=3)
        self.assertEqual(json.loads(result["text"]),{"summary":"雨夜"})

    def test_google_rejects_partial_and_does_not_echo_diagnostics(self):
        with self.assertRaisesRegex(ValueError,"未返回有效"):
            self.google_pipe('print(json.dumps(dict(event="step_update",text_delta="{}")))')
        with self.assertRaisesRegex(ValueError,"限流") as raised:
            self.google_pipe('print(json.dumps(dict(event="result",result=dict(status="ERROR",error="quota private-data"))))')
        self.assertNotIn("private-data",str(raised.exception))
        with self.assertRaisesRegex(ValueError,"超时"):
            self.google_pipe('print(json.dumps(dict(event="init")),flush=True);time.sleep(30)',idle=.1,total=2)
