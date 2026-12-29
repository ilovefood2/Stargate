"""Regression tests work without loading an image model or allocating memory."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import resource_guard as rg
from resource_guard import GiB, MiB, NORMAL, WARN, CRITICAL

def readings(compressed=0, swap_mib=0, wired=0, free=13):
    return int(compressed*GiB), int(swap_mib*MiB), int(wired*GiB), int(free*GiB)

class ImageGuardTests(unittest.TestCase):
    def setUp(self):
        self.guard=rg.ImagePressure(48*GiB,readings())

    def test_image_load_bursts_and_original_video_limits(self):
        for growth, swap, free in [(4.18,0,8.88),(4.70,0,8.59),(4.23,379.8,7.52),(7.1,0,6.1)]:
            peak=readings(growth,swap,free=free)
            self.assertTrue(rg.decision(6*GiB,60*GiB,readings(),peak,60*GiB))
            for level in (NORMAL,WARN,None):
                guard=rg.ImagePressure(48*GiB,readings())
                for now in range(11):
                    self.assertFalse(guard.sample(now,peak,level))
                self.assertEqual(guard.recent,0)

    def test_pressure_and_hard_limits(self):
        self.assertIn("危急",self.guard.sample(1,readings(),CRITICAL))
        self.assertIn("固定内存",self.guard.sample(2,readings(wired=30),NORMAL))
        self.assertIn("可回收",self.guard.sample(3,readings(free=1.5),NORMAL))
        self.assertIn("可回收",self.guard.sample(4,readings(free=2.8),None))
        self.assertIn("交换",self.guard.sample(5,readings(swap_mib=2050),NORMAL))
        self.assertFalse(self.guard.limit_reason(24*GiB))
        self.assertTrue(self.guard.limit_reason(33*GiB))
        self.assertTrue(rg.disk_reason(56*GiB,60*GiB))
        self.assertTrue(rg.disk_reason(7*GiB,9*GiB))
        self.assertFalse(rg.disk_reason(59*GiB,60*GiB))

    def test_swap_window_counts_new_writes_and_expires(self):
        for i in [0,1,2]:
            self.assertFalse(self.guard.sample(i,readings(swap_mib=200*(i+1)),NORMAL))
        self.assertFalse(self.guard.sample(4,readings(swap_mib=600),NORMAL))
        self.assertFalse(self.guard.sample(12,readings(swap_mib=700),NORMAL))
        self.assertEqual(self.guard.recent,100*MiB)
        self.assertFalse(self.guard.sample(13,readings(swap_mib=900),NORMAL))
        self.assertIn("交换",self.guard.sample(16,readings(swap_mib=1250),NORMAL))

    def test_warning_and_unknown_use_lower_threshold(self):
        for level in (NORMAL,WARN,None):
            guard=rg.ImagePressure(48*GiB,readings(swap_mib=5000))
            self.assertFalse(guard.sample(1,readings(swap_mib=5200),level))
            msg=guard.sample(5,readings(swap_mib=5400),level)
            self.assertEqual(bool(msg),level!=NORMAL)

    def test_low_start_and_sensor_unavailable(self):
        with patch.object(rg,"vm",return_value=readings(free=8)), \
             patch.object(rg,"sysctlbyname",return_value=-1), \
             patch.object(rg.shutil,"disk_usage",return_value=SimpleNamespace(free=60*GiB)), \
             patch.object(rg,"footprint",return_value=5*GiB):
            self.assertIsNone(rg.Budget(".",image=True).image.level)
            with self.assertRaisesRegex(ValueError,"其他高内存任务"):
                rg.Budget(".")
            with patch.object(rg,"pressure_level",return_value=CRITICAL):
                with self.assertRaisesRegex(ValueError,"危急"):
                    rg.Budget(".",image=True)

    def test_watch_kills_only_worker_on_critical(self):
        proc=Mock(pid=2345)
        proc.poll.return_value=None
        end=Mock()
        end.wait.side_effect=[False,True]
        stats=dict(peak=0,min=60*GiB,swap=0,error="",compress=0,available=13*GiB)
        with patch.object(rg,"vm",return_value=readings()), \
             patch.object(rg,"pressure_level",side_effect=[NORMAL,CRITICAL]), \
             patch.object(rg.shutil,"disk_usage",return_value=SimpleNamespace(free=60*GiB)), \
             patch.object(rg,"footprint",return_value=5*GiB):
            rg.Budget(".",image=True).run(proc,end,stats)
        self.assertIn("危急",stats["error"])
        proc.kill.assert_called_once_with()

if __name__=="__main__":
    unittest.main()
