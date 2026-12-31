"""Run command and history tests without loading weights or starting the GPU."""
import json
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch

import image_models as im
import jobs
import studio_server as server


class ImageOptions(unittest.TestCase):
    def use(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        entry = self.root / "mflux-generate-qwen-2.1"
        edit = self.root / "mflux-generate-qwen-2.1-edit"
        for path in (entry, edit, self.root/"python"):
            path.touch()
        self.use(patch.multiple(im, MFLUX=self.root, ENTRY=entry, EDIT_ENTRY=edit,
                               ENGINES={"generate": entry, "edit": edit}, HISTORY=self.root))
        self.inspect = self.use(patch.object(im, "inspect_folder", return_value=(32*im.GIB, None)))
        self.params = dict(mode="image", prompt="一只茶壶", width=768, height=1344, steps=40, seed=42)
        self.a, self.b = "a"*32+".jpg", "b"*32+".webp"

    def command(self, **updates):
        params = dict(self.params, **updates)
        spec = im.resolve(self.root, params, 42, lambda name: str(self.root/name))
        return list(map(str, im.command(spec, self.root/"prompt.txt", self.root/"image.png")))

    def test_recover_last_image_only(self):
        job = self.root / "20261226-111111-aabbccdd"
        job.mkdir()
        (job/"job.json").write_text(json.dumps(dict(self.params, sources=[self.a, "../unsafe", self.b],
                                                    image_engine="edit", quantize=8, private="secret")))
        (job/"render.log").write_text("x"*10000+"\nERROR initial\nERROR failed to load\n")
        other = self.root / "20261226-111112-aabbccdd"
        other.mkdir()
        (other/"job.json").write_text('{"mode":"t2v"}')
        result = im.unfinished()
        self.assertEqual(result["job_id"], job.name)
        self.assertEqual(result["reason"], "任务失败 · failed to load")
        self.assertEqual(result["prompt"], self.params["prompt"])
        self.assertEqual(result["quantize"], 8)
        self.assertEqual(result["sources"], [self.a, self.b])
        self.assertNotIn("private", result)
        (job/".cancelled").touch()
        self.assertIn("已取消", im.unfinished()["reason"])
        (other/"job.json").write_text(json.dumps(self.params))
        (other/"image.png").touch()
        self.assertIsNone(im.unfinished())

    def test_recovery_preserves_safe_provider_and_reports_missing_media(self):
        uploads=self.root/"uploads";uploads.mkdir()
        (uploads/self.a).write_bytes(b"fixture")
        (uploads/self.b).symlink_to(uploads/self.a)
        mask="c"*32+".png"
        data=dict(self.params,backend="cloud",sources=[self.a,self.b],manual_mask=mask,
                  cloud_render={"provider":"hyperstack","node_id":"private-node","target":"private","rate":123})
        with patch.object(im.g,"RUNTIME",self.root):
            result=im.picture_settings(data)
            self.assertEqual(result["compute_provider"],"hyperstack")
            self.assertEqual(result["sources"],[self.a,self.b])
            self.assertEqual(result["missing_sources"],[self.b])
            self.assertTrue(result["missing_mask"])
            self.assertNotIn("cloud_render",result)
            self.assertNotIn("private-node",str(result))
            local=im.picture_settings(dict(data,backend="mlx",character_sheet=True))
            self.assertEqual(local["compute_provider"],"local")
            unsupported=im.picture_settings(dict(data,cloud_render={"provider":"old-provider"}))
            self.assertEqual(unsupported["compute_provider"],"unsupported")

    def test_memory_failure_details(self):
        lines = ["STAGE 加载模型和准备输入", "GUARD swapout_delta=317.5MiB",
                 "GUARD compression_delta=3.81GiB min_reclaimable=8.31GiB",
                 "ERROR 任务失败 · 资源保护已停止任务 · 压缩内存快速增加，且可回收内存不足 10 GiB"]
        self.assertIn("加载模型和准备输入时停止", im.image_failure(lines))
        self.assertIn("8.31 GiB", im.image_failure(lines))
        lines.extend(["PROGRESS 图片采样 3/40", "ERROR 资源保护已停止任务 · 系统已开始大量交换内存"])
        self.assertIn("图片采样 3/40", im.image_failure(lines))
        self.assertIn("317.5 MiB", im.image_failure(lines))

    def test_default_and_explicit_engines(self):
        cmd = self.command()
        self.assertEqual(cmd[2], str(im.ENTRY))
        self.assertIn("--low-ram", cmd)
        self.assertEqual(cmd[cmd.index("--quantize")+1], "4")
        self.assertEqual(cmd[cmd.index("--model")+1], str(self.root))
        self.assertNotIn("--image", cmd)
        self.assertNotIn("--image-paths", cmd)
        self.assertNotIn(self.params["prompt"], cmd)
        self.assertEqual(self.command(image_engine="edit")[2], str(im.EDIT_ENTRY))
        im.EDIT_ENTRY.unlink()
        self.assertEqual(self.command()[2], str(im.ENTRY))
        with self.assertRaisesRegex(ValueError,"mflux-generate-qwen-2.1-edit"):
            self.command(source=self.a)

    def test_generate_with_base_and_cfg(self):
        cmd = self.command(image_engine="generate", sources=[self.a], image_strength=0.65,
                           quantize=8, low_ram=False, compute_precision="float16",
                           guidance=3.5, negative_prompt="--model=bad path", step_cache_ratio=0.25)
        self.assertEqual(cmd[2], str(im.ENTRY))
        self.assertEqual(cmd[-3:], ["--image", str(self.root/self.a), "0.65"])
        for key, expected in (("--guidance","3.5"),("--step-cache-ratio","0.25"),
                              ("--compute-precision","float16"),("--quantize","8")):
            self.assertEqual(cmd[cmd.index(key)+1], expected)
        self.assertIn("--negative-prompt=--model=bad path", cmd)
        self.assertNotIn("--low-ram", cmd)
        self.assertNotIn("--strength", cmd)
        self.assertNotIn("--image-paths", cmd)

    def test_edit_with_legacy_or_multiple_inputs(self):
        legacy = self.command(source=self.a)
        self.assertEqual(legacy[2], str(im.EDIT_ENTRY))
        self.assertEqual(legacy[-2:], ["--image-paths", str(self.root/self.a)])
        cmd = self.command(sources=[self.a,self.b], edit_strength=0.45, reference_resolution=768,
                           auto_mask="红色茶壶", use_step_cache=True, guidance=2, quantize=6)
        self.assertEqual(cmd[-3:], ["--image-paths", str(self.root/self.a), str(self.root/self.b)])
        self.assertEqual(cmd[cmd.index("--strength")+1], "0.45")
        self.assertEqual(cmd[cmd.index("--output-resolution")+1], "768")
        self.assertIn("--auto-mask=红色茶壶", cmd)
        self.assertIn("--use-step-cache", cmd)
        self.assertIn("--no-use-kv-cache", self.command(image_engine="edit", use_kv_cache=False))
        self.assertNotIn("--image", cmd)

    def test_prequantized_models_keep_their_bits(self):
        cmd = self.command(quantize="none")
        self.assertEqual(cmd[cmd.index("--quantize")+1], "none")
        self.inspect.return_value = (12*im.GIB, 6)
        self.assertNotIn("--quantize", self.command())
        self.assertNotIn("--quantize", self.command(quantize=6))
        with self.assertRaises(ValueError):
            self.command(quantize=8)

    def test_invalid_options(self):
        for values in (dict(image_engine="../../bad"), dict(image_engine="generate",sources=[self.a,self.b]),
                       dict(sources=[self.a]*11), dict(sources=["bad.mov"]), dict(sources=self.a),
                       dict(source=self.a,sources=[self.b]), dict(quantize=1), dict(quantize=True),
                       dict(guidance=2), dict(guidance=float("nan")), dict(negative_prompt="bad"),
                       dict(negative_prompt="\0",guidance=3), dict(width=255), dict(width=2048,height=2048),
                       dict(compute_precision="fp8"), dict(low_ram="false"), dict(steps=1),
                       dict(step_cache_ratio=0.25,steps=8), dict(step_cache_ratio=1),
                       dict(source=self.a,edit_strength=0),dict(auto_mask="pot"),
                       dict(source=self.a,reference_resolution=513),dict(source=self.a,use_step_cache=True,use_kv_cache=False),
                       dict(sources=[self.a],image_engine="generate",image_strength=1)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.command(**values)

    def test_queue_tracks_video_then_image(self):
        video = dict(image=False, status="running", note="启动中", progress=0)
        self.use(patch.multiple(server, HISTORY=self.root, tasks={"video":video}, waiting=queue.Queue()))
        self.use(patch.object(jobs.mp, "read", return_value={}))
        self.use(patch.object(jobs.mp, "path", return_value=self.root))
        now=self.use(patch.object(server.time,"monotonic",return_value=5.0))
        server.stage(video,"PROGRESS denoise enqueue 8/20")
        job=server.submit(dict(params=self.params.copy()))["job_id"]
        path=self.root/job/"render.log"
        self.assertIn("前方 1 项 · 视频 · 采样已提交 8/20",path.read_text())
        self.assertNotIn(self.params["prompt"],path.read_text())
        server.stage(video,"PROGRESS denoise enqueue 9/20")
        server.update_waiting_logs()
        now.return_value=22.0
        info=server.job_status(job)
        self.assertEqual((info["ahead"],info["elapsed"]),(1,17))
        self.assertIn("9/20",info["waiting_for"])
        self.assertIn("9/20",path.read_text().splitlines()[-1])
        video["status"]="done"
        self.assertEqual(server.job_status(job)["ahead"],0)
        t=server.tasks[job]
        t.update(status="running",started=22.0)
        server.stage(t,"STAGE 加载模型和准备输入")
        self.assertEqual(server.job_status(job)["elapsed"],0)
        now.return_value=32.0
        server.stage(t,"PROGRESS 图片采样 0/40")
        self.assertNotIn("sampling_left",server.job_status(job))
        now.return_value=52.0
        server.stage(t,"PROGRESS 图片采样 4/40")
        info=server.job_status(job)
        self.assertEqual((info["elapsed"],info["step"],info["total"],info["progress"],info["sampling_left"]),
                         (30,4,40,10,180))
        self.assertNotIn("ahead",info)
        server.stage(t,"STAGE 解码图片")
        self.assertIsNone(server.job_status(job)["step"])
        self.assertNotIn("sampling_left",server.job_status(job))
        self.assertTrue(server.cancel(job))
        now.return_value=80.0
        self.assertEqual(server.job_status(job)["elapsed"],30)
        self.assertEqual(server.job_status(job)["status"],"cancelled")

    def test_mflux_bar_without_newline(self):
        parts=iter([b"\r  5%|", "▌         | 2/40 [00:02<00:38,  1.00s/it]".encode(),
                    b"\r 10%|#         | 4/40 [00:04<00:36,  1.00it/s]\r\n",
                    b"INFO: saved\n",b""])
        class Pipe:
            def read1(self,size):return next(parts)
        events=im.g.progress_lines(Pipe())
        self.assertEqual(server.image_progress(next(events)),"PROGRESS 图片采样 2/40")
        self.assertEqual(server.image_progress(next(events)),"PROGRESS 图片采样 4/40")
        self.assertEqual(list(events),["INFO: saved"])
        for invalid in ("Fetching 10 files: 20%|xx| 2/10 [","100%|x| 4/0 [","100%|x| 5/4 ["):
            self.assertFalse(server.image_progress(invalid).startswith("PROGRESS"))
        self.assertEqual(server.image_progress("Steps:  25%|xx| 3/12 [00:03<00:09, 1.0s/it]"),"PROGRESS 图片采样 3/12")
        self.assertEqual(server.image_progress("\033[1A100%|xxx| 12/12 [00:12<00:00, 1.0it/s]"),"PROGRESS 图片采样 12/12")

    def test_gallery_and_submit_round_trip(self):
        self.use(patch.multiple(server, HISTORY=self.root, tasks={}, waiting=queue.Queue()))
        self.use(patch.object(jobs.mp, "read", return_value={}))
        self.use(patch.object(jobs.mp, "path", return_value=self.root))
        self.use(patch.object(jobs,"media",side_effect=lambda name:str(self.root/name)))
        params=dict(self.params, seed=-1, sources=[self.a,self.b], guidance=2, negative_prompt="失焦",
                    quantize=8, edit_strength=0.8, auto_mask="茶壶", use_kv_cache=False)
        answer=server.submit(dict(params=params))
        path=self.root/answer["job_id"]
        (path/"image.png").touch()
        server.release_holds(server.tasks[answer["job_id"]])
        photo,=im.gallery()
        self.assertEqual(photo["image_engine"],"edit")
        self.assertGreaterEqual(photo["seed"],0)
        for key in ("sources","guidance","negative_prompt","quantize","edit_strength","auto_mask","use_kv_cache"):
            self.assertEqual(photo[key],params[key])
        (path/"job.json").write_text(json.dumps(dict(self.params,source=self.a)))
        self.assertEqual(im.gallery()[0]["sources"],[self.a])
        (path/"job.json").write_text(json.dumps(self.params))
        self.assertEqual(im.gallery()[0]["image_engine"],"edit")
        self.assertEqual(im.gallery()[0]["sources"],[])


if __name__ == "__main__":
    unittest.main()
