"""Named assistant references and the local Qwen4 path, without models or network."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import assistant_remote as remote
import glimmer as g


def jpeg(n):
    return "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff"+bytes([n])+b"\xff\xd9").decode()


def still(name):
    return dict(name=name, kind="image", frames=[dict(jpeg=jpeg(1))])


def video(name, *times):
    return dict(name=name, kind="video", frames=[dict(jpeg=jpeg(i+2), at=t) for i, t in enumerate(times)])


class AssistantMediaTests(unittest.TestCase):
    def setUp(self):
        self.request = dict(action="start", provider="qwen", mode="video",
                            text="@主角 跟着 @动作 跳舞 || <Picture 1>",
                            attachments=[still("主角"), video("动作", .25, 1.5)])

    def test_ordered_labels_and_private_data(self):
        self.request["attachments"][0]["path"] = "not-the-original-filename.png"
        system, user = g.messages(self.request)
        parts = user["content"]
        self.assertIn("without audio", system["content"])
        self.assertNotIn("not-the-original", json.dumps(parts))
        self.assertEqual([p["text"] for p in parts[::2]], [
            "@主角 | image", "@动作 | video frame 1/2 at 0.250s",
            "@动作 | video frame 2/2 at 1.500s", self.request["text"]])
        self.assertEqual([p["image_url"]["url"] for p in parts[1::2]], [jpeg(n) for n in (1, 2, 3)])
        self.assertIn("Describe", g.messages(dict(self.request, text=""))[1]["content"][-1]["text"])

    def test_original_workbench_slot_label_has_no_private_path(self):
        self.request["attachments"][0].update(slot=1,path="fixture-local-path")
        self.request["attachments"][1].update(slot=1)
        system,user=g.messages(self.request)
        self.assertIn("explicit workbench slot",system["content"])
        self.assertEqual(user["content"][0]["text"],"@主角 | image | workbench <Picture 1>")
        self.assertEqual(user["content"][2]["text"],"@动作 | video frame 1/2 at 0.250s | workbench <Video 1>")
        self.assertNotIn("fixture-local-path",json.dumps(user))
        for slot in (True,0,-1,13,"1"):
            with self.assertRaisesRegex(ValueError,"编号"):
                g.messages(dict(self.request,attachments=[dict(still("x"),slot=slot)]))
        with self.assertRaisesRegex(ValueError,"编号"):
            g.messages(dict(self.request,attachments=[dict(still("x"),slot=1),dict(still("y"),slot=1)]))

    def test_pro_rejects_media_at_both_boundaries_without_key_or_network(self):
        config=dict(provider="deepseek",deepModel="deepseek-v4-pro",endpoint="",model="")
        req=dict(self.request,provider="deepseek",mode="ask",**{"deepModel":"deepseek-v4-pro"})
        # No API credentials or exchange needed to disallow a text-only model.
        with patch.object(remote,"settings",return_value=config),patch.object(remote,"credential") as credential,patch.object(remote,"exchange") as exchange:
            with self.assertRaisesRegex(ValueError,"Pro"):
                g.Assistant().handle(req,False)
            with self.assertRaisesRegex(ValueError,"Pro"):
                remote.run(config,g.messages(req))
            credential.assert_not_called();exchange.assert_not_called()

    def test_validation_and_limits(self):
        for bad in (None, {}, [None], [still("x"), still("Ｘ")], [still("bad name")],
                    [still("x"*33)], [dict(still("a"), kind="audio")], [video("x")],
                    [video("x", 1, 1)], [video("x", 4, 1)], [video("x", -1)], [video("x", True)],
                    [video("x", float("nan"))], [video("x", *range(7))],
                    [dict(still("a"), frames=[dict(jpeg="file:///tmp/a")])],
                    [still(str(i)) for i in range(13)],
                    [video(str(i), 0) for i in range(5)], [video(str(i), *range(6)) for i in range(3)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                g.messages(dict(self.request, attachments=bad))
        with self.assertRaises(ValueError):
            g.messages(dict(self.request, image=jpeg(1)))
        with patch.object(g, "MAX_ENCODED", 2*len(jpeg(1))), self.assertRaisesRegex(ValueError, "过大"):
            g.messages(self.request)
        batch = [still("P"+str(i)) for i in range(8)] + [video("V"+str(i), 0, 1) for i in range(4)]
        self.assertEqual(len(g.messages(dict(self.request, attachments=batch))[1]["content"]), 33)

    def test_qwen_settings_stay_local(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(remote, "CONFIG", Path(directory)/"settings.json"), \
                patch.object(remote, "credential") as cred, patch.object(remote, "exchange") as exchange:
            remote.save(self.request)
            self.assertEqual(remote.settings()["provider"], "qwen")
            with self.assertRaises(ValueError):
                remote.run(remote.settings(), g.messages(self.request))
            cred.assert_not_called()
            exchange.assert_not_called()

    def test_qwen_high_private_server(self):
        a = g.Assistant()
        child = Mock()
        child.poll.return_value = None
        with patch.object(g, "qwen_ready", return_value=dict(ready=True, vision=True)), \
                patch.object(g.subprocess, "Popen", return_value=child) as launch, \
                patch.object(g, "request", side_effect=[True, "draft"]) as req, \
                patch.object(remote, "run") as remote_run:
            a.handle(self.request, False)
            a.thread.join(2)
            self.assertEqual(a.job["state"], "done")
            args = launch.call_args.args[0]
            self.assertEqual(args[0], str(g.QWEN_SERVER))
            self.assertIn("--offline", args)
            self.assertTrue(args[args.index("--host")+1].endswith(".sock"))
            self.assertEqual(args[args.index("--reasoning-effort")+1], "high")
            self.assertTrue(args[args.index("--model")+1].endswith(g.QWEN_MODEL))
            self.assertTrue(args[args.index("--mmproj")+1].endswith(g.QWEN_VISION))
            payload = req.call_args.args[1]
            self.assertEqual(payload["reasoning_effort"], "high")
            self.assertEqual(payload["messages"], g.messages(self.request))
            remote_run.assert_not_called()
            child.terminate.assert_called_once()
            child.wait.assert_called_once()
            self.assertIsNone(a.child)

    def test_qwen_text_only_and_exclusion(self):
        a = g.Assistant()
        with patch.object(g, "qwen_ready", return_value=dict(ready=True, vision=False)), \
                patch.object(a, "run") as run:
            with self.assertRaisesRegex(ValueError, "等待"):
                a.handle(self.request, True)
            with self.assertRaisesRegex(ValueError, "Qwen4"):
                a.handle(self.request, False)
            a.handle(dict(self.request, text="hello", attachments=[]), False)
            a.thread.join(2)
            self.assertTrue(a.local_busy())
            self.assertFalse(run.call_args.args[1])

    def test_remote_preserves_media_and_pro_rejects(self):
        chat = g.messages(self.request)
        config = dict(remote.DEFAULTS, provider="deepseek")
        ok = dict(choices=[dict(message=dict(content="ok"), finish_reason="stop")])
        with patch.object(remote, "credential", return_value="test"), \
                patch.object(remote, "exchange", return_value=ok) as exchange:
            self.assertEqual(remote.run(config, chat), "ok")
            self.assertEqual(exchange.call_args.args[2]["messages"], chat)
            with self.assertRaisesRegex(ValueError, "Pro"):
                remote.run(dict(config, deepModel="deepseek-v4-pro"), chat)
            exchange.assert_called_once()
