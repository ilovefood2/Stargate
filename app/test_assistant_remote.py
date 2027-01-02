"""Offline checks. No credentials, network connections or model required."""
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import assistant_remote as r
import glimmer


class RemoteAssistant(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.keys={}
        def store(action,config,key=""):
            name=r.account(config)
            if action=="save":self.keys[name]=key
            if action=="forget":self.keys.pop(name,None)
            if action=="read":return self.keys.get(name,"")
            return name in self.keys
        for m in [patch.object(r,"CONFIG",Path(tmp.name)/"settings.json"),
                  patch.object(r,"credential",side_effect=store)]:
            m.start()
            self.addCleanup(m.stop)
        self.a=glimmer.Assistant()
        self.lan=dict(provider="lan",endpoint="https://10.0.0.127:8082/v1",model="glimmer",deepModel="deepseek-flash")
        self.deep=dict(self.lan,provider="deepseek")
        self.answer={"choices":[{"message":{"content":"test answer","reasoning_content":"internal"},"finish_reason":"stop"}]}

    def sse(self,*rows,done=True):
        import io
        payload=b"".join((("data: "+json.dumps(row)+"\n\n").encode()) for row in rows)
        return io.BytesIO(payload+(b"data: [DONE]\n\n" if done else b""))

    def test_stream_length_preserves_visible_and_usage(self):
        text="Visible answer "*1000
        rows=({"choices":[{"delta":{"reasoning_content":"SECRET REASONING","content":text},"finish_reason":None}]},
              {"choices":[{"delta":{"content":" ending"},"finish_reason":"length"}]},
              {"choices":[],"usage":{"prompt_tokens":10000,"completion_tokens":8192,"total_tokens":18192,"completion_tokens_details":{"reasoning_tokens":100}}})
        result=r.completion(r.stream_response(self.sse(*rows)))
        self.assertEqual(result["state"],"partial")
        self.assertEqual(result["text"],text+" ending")
        self.assertEqual(result["finish_reason"],"length")
        self.assertTrue(result["retryable"])
        self.assertEqual(result["usage"]["reasoning_tokens"],100)
        self.assertNotIn("SECRET",str(result))

    def test_stream_disconnect_never_complete_and_stop_is_complete(self):
        row={"choices":[{"delta":{"content":"visible"},"finish_reason":"stop"}]}
        for done,expected in ((False,"partial"),(True,"done")):
            result=r.completion(r.stream_response(self.sse(row,done=done)))
            self.assertEqual(result["state"],expected)
            self.assertEqual(result["text"],"visible")
        row["choices"][0]["finish_reason"]="content_filter"
        result=r.completion(r.stream_response(self.sse(row)))
        self.assertFalse(result["retryable"])
        self.assertEqual(result["finish_reason"],"content_filter")
        row["choices"][0].update(delta={"reasoning_content":"secret"},finish_reason="length")
        self.assertEqual(r.completion(r.stream_response(self.sse(row)))["state"],"error")

    def test_context_error_private_body_not_echoed(self):
        resp=Mock(status=400)
        resp.read.return_value=b'{"error":{"code":"context_length_exceeded","message":"private prompt secret"}}'
        error=r.http_error(resp)
        self.assertEqual(error.code,"context");self.assertNotIn("secret",str(error))
        resp.status=429;self.assertTrue(r.http_error(resp).retryable)

    def test_explicit_budget_and_manual_text_continuation(self):
        config=dict(self.deep,deepModel="deepseek-v4-pro")
        self.a.settings(dict(config,action="save",key="fixture"))
        body=dict(config,action="start",mode="ask",text="a"*15000,deep_max_tokens=16384,
                  deep_reasoning="high",continuation="previous visible")
        with patch.object(r,"exchange",return_value={"choices":[{"message":{"content":"next paragraph","reasoning_content":"hidden"},"finish_reason":"length"}]}) as send:
            self.a.handle(body,False)
            self.a.thread.join(2)
            self.assertEqual(self.a.job["state"],"partial")
            self.assertTrue(self.a.job["retryable"])
            self.assertEqual(send.call_count,1)
            payload=send.call_args.args[2]
            self.assertEqual(payload["max_tokens"],16384)
            self.assertEqual(payload["reasoning_effort"],"high")
            self.assertTrue(payload["stream"]);self.assertTrue(payload["stream_options"]["include_usage"])
            self.assertEqual(payload["messages"][1]["content"],body["text"])
            self.assertEqual(payload["messages"][2],{"role":"assistant","content":"previous visible"})
            self.assertNotIn("reasoning_content",str(payload))
        for update in (dict(deep_max_tokens=2),dict(deep_reasoning="invalid"),dict(mode="image"),
                       dict(text="x"*64001)):
            with self.assertRaises(ValueError):self.a.handle(dict(body,**update),False)
        with self.assertRaises(ValueError):glimmer.messages(dict(body,provider="lan"))
        self.assertEqual(r.output_options()["deep_max_tokens"],8192)
        self.assertEqual(r.output_options()["deep_reasoning"],"none")

    def test_private_addresses_only(self):
        self.assertEqual(r.lan_url("192.168.0.15"),"http://192.168.0.15:8082/v1")
        self.assertEqual(r.lan_url("http://172.31.1.2:9999/v1/"),"http://172.31.1.2:9999/v1")
        for value in ("127.0.0.1:8000","10.1.2.3:0","http://169.254.169.254","http://user@10.1.2.3",
                      "https://api.deepseek.com","10.0.0.127:8082/other","10.0.0.1?key=bad",
                      "file:///tmp/key","10.0.0.1#frag","::1","172.32.1.1","8.8.8.8","10.1.2.3\n",None):
            with self.assertRaises(ValueError):r.lan_url(value)

    def test_keys_and_probe(self):
        self.assertEqual(r.settings()["provider"],"local")
        for profile,key in [(self.lan,"private-lan"),(self.deep,"private-cloud")]:
            result=self.a.settings(dict(profile,action="save",key=key))
            self.assertTrue(result["hasKey"])
            self.assertNotIn(key,json.dumps(result)+r.CONFIG.read_text())
        self.assertEqual(r.credential("read",self.lan),"private-lan")
        self.assertEqual(r.credential("read",dict(self.lan,endpoint="https://10.0.0.128")),"")
        with patch.object(r,"exchange",return_value={"data":[{"id":"deepseek-flash"}]}) as send:
            self.assertEqual(self.a.settings(dict(self.deep,action="test"))["model"],"deepseek-flash")
            send.assert_called_once_with(r.DEEPSEEK,"private-cloud",None,None)
        self.a.settings(dict(self.deep,action="forget"))
        self.assertFalse(r.credential("has",self.deep))
        self.assertTrue(r.credential("has",self.lan))

    def test_saved_accounts_across_switches(self):
        for profile,key in [(self.lan,"lan-secret"),(self.deep,"deep-secret")]:
            self.a.settings(dict(profile,action="save",key=key))
        for profile in [dict(self.deep,provider="local"), self.lan,
                        dict(self.deep,deepModel="deepseek-v4-pro"), self.deep]:
            result=self.a.settings(dict(profile,action="save",key=""))
            self.assertEqual(result["keys"],{"lan":True,"deepseek":True})
            self.assertEqual(result["hasKey"],profile["provider"]!="local")
            self.assertNotIn("secret",json.dumps(result)+r.CONFIG.read_text())
        with self.assertRaises(ValueError):
            self.a.settings(dict(self.lan,action="forget"))
        self.assertEqual(r.credential("read",self.deep),"deep-secret")
        result=self.a.settings(dict(self.lan,action="save",endpoint="10.0.0.128"))
        self.assertEqual(result["keys"],{"lan":False,"deepseek":True})
        self.assertEqual(r.credential("read",self.lan),"lan-secret")

    def test_unavailable_keychain_is_not_a_missing_key(self):
        def unavailable(action, config):
            self.assertEqual(action, "has")
            if config["provider"]=="deepseek":
                raise ValueError("unavailable")
            return True
        r.save(self.lan)
        with patch.object(r,"credential",side_effect=unavailable):
            result=self.a.settings({"action":"settings"})
            self.assertEqual(result["keys"],{"lan":True,"deepseek":None})
            self.assertTrue(result["hasKey"])

    def test_remote_while_rendering_and_endpoint_isolation(self):
        for profile,destination in ((self.lan,self.lan["endpoint"]),(self.deep,r.DEEPSEEK)):
            self.a.settings(dict(profile,action="save",key="fixture"))
            with patch.object(r,"exchange",return_value=self.answer) as send:
                job=self.a.handle(dict(profile,action="start",mode="ask",text="Test"),True)
                self.a.thread.join(2)
                self.assertEqual(self.a.job["text"],"test answer")
                self.assertEqual(self.a.job["id"],job["id"])
                self.assertEqual(send.call_args.args[0],destination)
                payload=send.call_args.args[2]
                self.assertEqual(payload["messages"][1]["content"],"Test")
                if profile==self.deep:self.assertEqual(payload["thinking"]["type"],"disabled")
                self.assertNotIn("fixture",repr(payload))
            with self.assertRaises(ValueError):
                self.a.handle(dict(profile,endpoint="10.1.2.3",action="start",mode="ask",text="x"),False)

    def test_image_gate_and_no_fallback(self):
        image="data:image/jpeg;base64,/9j//9k="
        pro=dict(self.deep,deepModel="deepseek-v4-pro")
        self.a.settings(dict(pro,action="save",key="fixture"))
        with patch.object(r,"exchange",return_value=self.answer) as send:
            with self.assertRaisesRegex(ValueError,"Pro"):
                self.a.handle(dict(pro,action="start",mode="ask",text="?",image=image),False)
            self.assertFalse(send.called)
            self.a.settings(dict(self.deep,action="save"))
            self.a.handle(dict(self.deep,action="start",mode="image",text="?",image=image),False)
            self.a.thread.join(2)
            self.assertIn(image,repr(send.call_args.args[2]))
            self.assertEqual(send.call_count,1)
        with patch.object(r,"exchange",side_effect=ValueError("auth")) as send,patch.object(glimmer.local_assistant,"run") as local:
            self.a.handle(dict(self.deep,action="start",mode="ask",text="Test"),False)
            self.a.thread.join(2)
            self.assertEqual(self.a.job["state"],"error")
            self.assertEqual(send.call_count,1)
            local.assert_not_called()

    def test_no_redirect_or_key_echo(self):
        for code in (301,401,429,503):
            c=Mock()
            response=c.getresponse.return_value
            response.status=code
            response.read.return_value=b'{"message":"key-fixture"}'
            with patch.object(r,"connection",return_value=c):
                with self.assertRaises(ValueError) as error:r.exchange(r.DEEPSEEK,"key-fixture",None)
            self.assertNotIn("key-fixture",str(error.exception))
            self.assertEqual(c.request.call_count,1)
            self.assertEqual(c.request.call_args.args[:2],("GET","/models"))
            c.close.assert_called_once()

    def test_cancel_during_network(self):
        entered=threading.Event()
        end=threading.Event()
        c=Mock()
        def block():
            entered.set()
            end.wait(2)
            raise OSError()
        c.getresponse.side_effect=block
        c.sock.shutdown.side_effect=lambda _:end.set()
        self.a.settings(dict(self.lan,action="save"))
        with patch.object(r,"connection",return_value=c):
            job=self.a.handle(dict(self.lan,action="start",mode="ask",text="test"),True)
            self.assertTrue(entered.wait(2))
            self.assertFalse(self.a.local_busy())
            self.a.handle(dict(action="stop",id=job["id"]),False)
            self.a.thread.join(2)
            self.assertEqual(self.a.job["state"],"stopped")
            c.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
