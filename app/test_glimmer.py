"""Exercise the local-only transport without weights or network access."""
import base64
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

import glimmer as g


class GlimmerTests(unittest.TestCase):
    def setUp(self):
        self.a = g.Assistant()
        self.start = dict(action="start", mode="video", text="A ship || <Picture 1>")

    def test_text_and_vision(self):
        prompt, user = g.messages(self.start)
        self.assertIn("camera", prompt["content"])
        self.assertEqual(user["content"], [dict(type="text", text=self.start["text"])])
        image = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\x01\xff\xd9").decode()
        prompt, user = g.messages(dict(mode="sheet", image=image, en=True))
        self.assertIn("four-view", prompt["content"])
        self.assertEqual(user["content"][0]["image_url"], {"url": image})
        for bad in ["file:///tmp/test", "http://example.org/", "data:image/jpeg;base64,***", "/tmp/foo", 1]:
            with self.assertRaises(ValueError):
                g.messages(dict(self.start, image=bad))
        for change in [dict(mode="exec"), dict(text=" "), dict(text="A"*8001), dict(text=[])]:
            with self.assertRaises(ValueError):
                g.messages(dict(self.start, **change))

    def test_director_only_accepts_text(self):
        data = dict(self.start, mode="director")
        system, user = g.messages(data)
        self.assertIn("JSON", system["content"])
        self.assertNotIn("finished prompt", system["content"])
        self.assertEqual(user["content"], [dict(type="text", text=data["text"])])
        for change in [dict(image="x"), dict(attachments=[{}]), dict(continuation="x"), dict(text="x"*8001)]:
            with self.assertRaises(ValueError):
                g.messages(dict(data, **change))
        g.messages(dict(data, provider="deepseek", text="x"*64000))
        with self.assertRaises(ValueError):
            g.messages(dict(data, provider="deepseek", text="x"*64001))

    def test_unavailable_or_busy(self):
        with patch.object(g.local_assistant,"discover",return_value=dict(ready=False,message="offline")):
            self.assertFalse(self.a.handle(dict(action="check"),False)["ready"])
            with self.assertRaisesRegex(ValueError,"offline"):
                self.a.handle(self.start,False)
            with self.assertRaisesRegex(ValueError,"等待"):
                self.a.handle(self.start,True)
        self.assertFalse(self.a.busy())

    def test_external_process_is_never_spawned_or_killed(self):
        server=dict(ready=True,model="chosen-by-user",port=8081,vision=False)
        reply=dict(choices=[dict(message=dict(content="draft"),finish_reason="stop")])
        with patch.object(g.local_assistant,"discover",return_value=server), \
             patch.object(g.subprocess,"Popen") as launch,patch.object(g.local_assistant,"call",return_value=reply) as req:
            job=self.a.handle(self.start,False)
            self.a.thread.join(2)
            launch.assert_not_called()
            port,route,payload,owner=req.call_args.args
            self.assertEqual((port,route,payload["model"]),(8081,"/v1/chat/completions","chosen-by-user"))
            self.assertEqual(set(payload),{"messages","model","stream"})
            self.assertEqual(self.a.handle(dict(action="status",id=job["id"]),False)["text"],"draft")
            self.assertIsNone(self.a.child)
            self.assertFalse(self.a.busy())

    @patch.object(g.local_assistant,"target",return_value=dict(ready=True,vision=True,model="any",port=8082))
    def test_cancel_does_not_affect_next_request(self, _):
        entered=threading.Event()
        def blocked(*args):
            entered.set()
            self.a.cancelled.wait(2)
            return dict(state="done",text="stale answer")
        with patch.object(g.local_assistant,"run",side_effect=blocked):
            job=self.a.handle(self.start,False)
            self.assertTrue(entered.wait(2))
            with self.assertRaises(ValueError):
                self.a.handle(self.start,False)
            self.a.handle(dict(action="stop",id=job["id"]),False)
            self.a.thread.join(2)
            self.assertEqual(self.a.job,dict(id=job["id"],state="stopped",provider="local"))
        with patch.object(g.local_assistant,"run",return_value=dict(state="done",text="new answer")):
            self.a.handle(self.start,False)
            self.a.thread.join(2)
            with self.assertRaises(ValueError):
                self.a.handle(dict(action="stop",id=job["id"]),False)
            self.assertEqual(self.a.job["text"],"new answer")
