"""The shared history directory is not a source of instance ownership."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import studio_server as server


class TaskLogFocus(TestCase):
    def focus(self,tasks,running=()):
        with patch.multiple(server,tasks=tasks,running=dict.fromkeys(running)):
            return server.Handler.api(SimpleNamespace(command="GET"),"log-focus",{})

    def test_two_instances_follow_only_their_own_worker(self):
        first={"old":dict(status="running",started=10),
               "queued-image":dict(status="queued",image=True)}
        second={"new":dict(status="running",started=15,image=True)}
        self.assertEqual(self.focus(first,["old"]),dict(job="old",status="running"))
        self.assertEqual(self.focus(second,["new"]),dict(job="new",status="running"))
        self.assertEqual(self.focus({}),dict(job=None,status="idle"))
        first["old"].update(status="done",finished=16)
        self.assertEqual(self.focus(first),dict(job="queued-image",status="queued"))
        first["queued-image"].update(status="running",started=17)
        self.assertEqual(self.focus(first,["queued-image"])["job"],"queued-image")
        self.assertEqual(self.focus(second,["new"])["job"],"new")

    def test_idle_keeps_last_executed_task(self):
        tasks={"one":dict(status="done",started=1),"two":dict(status="error",started=5),
               "discarded":dict(status="cancelled",finished=12)}
        self.assertEqual(self.focus(tasks),dict(job="two",status="error"))
        self.assertEqual(self.focus({"cancelled":tasks["discarded"]})["job"],None)

    def test_cleanup_owns_log_until_worker_exits(self):
        tasks={"a":dict(status="cancelled",started=1),"b":dict(status="queued"),
               "c":dict(status="queued")}
        self.assertEqual(self.focus(tasks,["a"])["job"],"a")
        self.assertEqual(self.focus(tasks)["job"],"b")
