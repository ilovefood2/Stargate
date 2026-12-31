"""Synthetic status telemetry: no worker, model, private project or network."""
import unittest
from unittest.mock import patch
from pathlib import Path
import studio_server as server

class WorkbenchStatus(unittest.TestCase):
    def test_step_timing_duplicate_and_next_phase(self):
        t=dict(status="running",image=False,queued_at=0,started=0)
        with patch.object(server,"tasks",{"test":t}),patch.object(server.time,"monotonic") as now:
            now.return_value=1
            server.stage(t,"PROGRESS denoise enqueue 0/20")
            now.return_value=667
            server.stage(t,"TIMING 采样 1/20 · 本步 666.00 s · 累计 666.00 s · 平均 666.00 s/步")
            server.stage(t,"PROGRESS denoise enqueue 1/20")
            self.assertNotIn("video_sampling_left",server.job_status("test"))
            now.return_value=1435
            server.stage(t,"TIMING 采样 2/20 · 本步 768.00 s · 累计 1434.00 s · 平均 717.00 s/步")
            server.stage(t,"PROGRESS denoise enqueue 2/20")
            now.return_value=1495
            # Reports can repeat. They must not create false evidence of progress.
            server.stage(t,"PROGRESS denoise enqueue 2/20")
            info=server.job_status("test")
            self.assertEqual(info["progress_age"],60)
            self.assertEqual(info["video_step_average"],717.0)
            self.assertEqual(info["video_sampling_left"],12906)
            self.assertNotIn("_progress_stamp",info)
            server.stage(t,"PROGRESS denoise enqueue 0/20")
            self.assertNotIn("video_sampling_left",server.job_status("test"))
            now.return_value=1497
            server.stage(t,"STAGE video VAE")
            self.assertNotIn("video_sampling_left",server.job_status("test"))
            self.assertEqual(server.job_status("test")["progress_age"],0)
            t.update(status="cancelled",finished=1500)
            self.assertNotIn("progress_age",server.job_status("test"))
    def test_machine_resource_fields_are_independent(self):
        stats="Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages active: 10.\nPages wired down: 20.\nPages occupied by compressor: 5."
        with patch.dict(server.os.environ,{"STARGATE_RAM":str(48*1024**3)}), \
             patch.object(server.sp,"check_output",side_effect=[stats,"total = 16384.00M used = 14644.19M free = 1739.81M"]), \
             patch("resource_guard.pressure_level",return_value=2), \
             patch.object(server.shutil,"disk_usage",return_value=type("D",(),{"free":12*1024**3})()):
            info=server.machine()
        self.assertEqual(info["ram_used"],35*16384)
        self.assertEqual(info["pressure"],"warn")
        self.assertEqual(info["disk_free"],12*1024**3)
        self.assertAlmostEqual(info["swap_used"]/1024**2,14644.19,places=2)
        with patch.object(server.sp,"check_output",side_effect=OSError("unavailable")):
            self.assertTrue(server.machine()["ok"])

if __name__=="__main__":unittest.main()
