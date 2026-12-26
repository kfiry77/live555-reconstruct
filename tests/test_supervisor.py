import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release_history.inventory import InventoryError
from release_history.supervisor import Checkpoint, Supervisor

PASS = {"outcome": "passed", "build": "passed", "smoke": "passed"}
FAIL = {"outcome": "failed", "build": "failed", "smoke": "not run"}


class FakeGateway:
    def __init__(self):
        self.runs = {}
        self.records = []
        self.promotions = []
        self.cancellations = []
        self.dispatches = []
        self.disconnect = False
        self.running = False
        self.fail = set()
        self.base = "initial"
        self.candidates = []

    def source(self, release):
        return f"source-{release}"

    def plan(self, job):
        base = self.base if job["mode"] == "promote" else None
        self.candidates.append((job["release"], base))
        return {"source": self.source(job["release"]), "candidate": job["id"], "base": base}

    def prepare(self, job):
        return {"pr": 1}

    def dispatch(self, job):
        self.dispatches.append(job["id"])
        self.runs[job["id"]] = {"id": len(self.runs) + 1, "html_url": "https://example.invalid/ci"}
        if self.disconnect:
            raise InventoryError("connection closed after dispatch")

    def find(self, job):
        return self.runs.get(job["id"])

    def result(self, job):
        if self.running:
            return None
        return (FAIL if job["release"] in self.fail else PASS).copy()

    def cancel(self, job):
        self.cancellations.append(job["run"])
        self.running = False

    def record(self, job, result):
        self.records.append((job["id"], result))

    def merged(self, job):
        return None

    def promote(self, job):
        self.promotions.append(job["release"])
        self.base = f"merged-{job['release']}"
        return self.base

    def revoke(self, job):
        raise AssertionError("no successful check should exist in this fake")


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.checkpoint = Checkpoint(Path(temp.name))
        self.gateway = FakeGateway()
        self.releases = ["2006.03.16", "2010.04.09"]
        self.coordinator = self.supervisor()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def supervisor(self):
        return Supervisor(self.checkpoint, self.gateway, "frozen manifest", self.releases, timeout=60)

    def test_stop_cancels_tracked_run_blocks_promotion_and_pauses_queue(self):
        self.gateway.running = True
        self.coordinator.step()  # prepare
        self.coordinator.step()  # dispatch
        self.coordinator.step()  # link run
        self.checkpoint.stop()
        self.coordinator.run(interval=0)
        self.assertEqual(self.gateway.cancellations, [1])
        self.assertFalse(self.gateway.promotions)
        self.assertEqual(len(self.gateway.dispatches), 1)
        state = self.checkpoint.read()
        self.assertTrue(state["paused"])
        self.assertEqual(state["releases"][self.releases[0]]["validation"]["outcome"], "canceled")
        self.supervisor().run(resume=True, interval=0)
        self.assertEqual(self.gateway.promotions, self.releases)

    def test_restart_reconciles_dispatch_after_connection_loss(self):
        self.gateway.disconnect = True
        self.coordinator.step()
        with self.assertRaisesRegex(InventoryError, "connection closed"):
            self.coordinator.step()
        original = self.gateway.dispatches[0]
        self.gateway.disconnect = False
        self.supervisor().run(resume=True, interval=0)
        self.assertEqual(self.gateway.dispatches.count(original), 1)
        self.assertEqual(self.gateway.promotions, self.releases)

    def test_timeout_with_unconfirmed_dispatch_cannot_start_new_release(self):
        self.coordinator.step()
        self.coordinator.step()
        self.gateway.runs.clear()
        deadline = self.checkpoint.read()["active"]["deadline"]
        with patch("release_history.supervisor.time.time", return_value=deadline + 1):
            with self.assertRaisesRegex(InventoryError, "dispatch outcome is unknown"):
                self.supervisor().run(resume=True, interval=0)
        active = self.checkpoint.read()["active"]
        self.assertFalse(active["eligible"])
        self.assertEqual(active["release"], self.releases[0])
        self.assertEqual(len(self.gateway.dispatches), 1)
        self.assertFalse(self.gateway.promotions)

    def test_earlier_failure_blocks_later_merges_but_not_validation(self):
        first, later = self.releases
        self.gateway.fail.add(first)
        self.coordinator.run(interval=0)
        records = self.checkpoint.read()["releases"]
        self.assertEqual(records[first]["validation"]["outcome"], "failed")
        self.assertEqual(records[later]["validation"]["outcome"], "passed")
        self.assertNotIn("merge", records[later])
        self.assertFalse(self.gateway.promotions)
        self.assertIn((later, None), self.gateway.candidates)
        self.gateway.fail.clear()
        self.supervisor().run(resume=True, interval=0)
        self.assertEqual(self.gateway.promotions, [first, later])
        self.assertEqual(self.gateway.candidates[-1], (later, f"merged-{first}"))
