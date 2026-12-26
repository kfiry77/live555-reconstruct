import fcntl
import json
import os
import time
from contextlib import contextmanager
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .inventory import InventoryError, read_json


class Checkpoint:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / "checkpoint.json"
        self.events = directory / "events.jsonl"

    @contextmanager
    def lock(self, name, *, blocking=True):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / f"{name}.lock").open("a") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError as exc:
                raise InventoryError("a release supervisor is already running") from exc
            yield

    def read(self):
        if not self.path.exists():
            return {"context": None, "paused": False, "active": None, "releases": {}}
        return read_json(self.path)

    def save(self, state):
        stream = NamedTemporaryFile(dir=self.directory, mode="w", encoding="utf-8", delete=False)
        try:
            with stream:
                json.dump(state, stream, indent=2, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(stream.name, self.path)
            directory = os.open(self.directory, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(stream.name):
                os.unlink(stream.name)

    def log(self, message):
        with self.events.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"time": time.time(), "message": message}) + "\n")
        print(message, flush=True)

    def stop(self):
        with self.lock("state"):
            state = self.read()
            state["paused"] = True
            if state["active"]:
                state["active"]["eligible"] = False
                state["active"]["stop_reason"] = "operator requested stop"
            self.save(state)
            self.log("Queue paused; active attempts cannot begin promotion. "
                     "The supervisor will reconcile or cancel the active operation.")


class Supervisor:
    def __init__(self, checkpoint, gateway, context, releases, timeout=3600):
        self.checkpoint = checkpoint
        self.gateway = gateway
        self.context = context
        self.releases = releases
        self.timeout = timeout
        self.seen = set()

    def run(self, resume=False, interval=5):
        with self.checkpoint.lock("run", blocking=False):
            if resume:
                with self.checkpoint.lock("state"):
                    state = self.checkpoint.read()
                    self._verify_context(state)
                    state["paused"] = False
                    self.checkpoint.save(state)
            while self.step():
                time.sleep(interval)

    def _verify_context(self, state):
        if state["context"] not in (None, self.context):
            raise InventoryError("checkpoint belongs to a different manifest or GitHub configuration")
        state["context"] = self.context

    def _new_attempt(self, state):
        first_unmerged = True
        for release in self.releases:
            recorded = state["releases"].get(release, {})
            if recorded.get("merge"):
                continue
            mode = "promote" if first_unmerged else "validate"
            first_unmerged = False
            if (
                (release, mode) in self.seen
                or (mode == "validate" and recorded.get("validation", {}).get("outcome") == "passed"
                    and recorded["validation"]["source"] == self.gateway.source(release))
            ):
                continue
            return {
                "id": uuid4().hex, "release": release, "mode": mode,
                "phase": "prepare", "eligible": True,
                "started": int(time.time()),
                "deadline": time.time() + self.timeout,
            }
        return None

    def _advance(self, state, phase):
        state["active"]["phase"] = phase
        self.checkpoint.save(state)

    def _finish(self, state, result, merge=None):
        job = state["active"]
        release = state["releases"].setdefault(job["release"], {})
        release["validation"] = {**result, "attempt": job["id"], "source": job.get("source"),
                                 "run": job.get("run"), "mode": job["mode"]}
        if merge:
            release["merge"] = merge
        self.seen.add((job["release"], job["mode"]))
        state["active"] = None
        self.checkpoint.save(state)
        suffix = f"; merged as {merge}" if merge else ""
        self.checkpoint.log(f"{job['release']}: {result['outcome']}{suffix}")

    def _stop_attempt(self, state, job):
        phase = job["phase"]
        completed = job.get("result")
        if phase == "merge":
            merge = self.gateway.merged(job)
            if merge:
                self._finish(state, job["result"], merge)
                return True
            self.gateway.revoke(job)
        if phase == "run" and not job.get("run"):
            run = self.gateway.find(job)
            if run is None:
                raise InventoryError(
                    f"{job['release']}: dispatch outcome is unknown for attempt {job['id']}; "
                    "no new work will start until GitHub lists this run"
                )
            job["run"] = run["id"]
            self.checkpoint.save(state)
        if job.get("run") and phase == "run":
            completed = self.gateway.result(job)
            if completed is None:
                if not job.get("cancel_sent"):
                    self.gateway.cancel(job)
                    job["cancel_sent"] = True
                    self.checkpoint.save(state)
                if time.time() > job["deadline"] + 300:
                    raise InventoryError("GitHub cancellation is not yet confirmed; resume to reconcile")
                return True
        result = {"build": "unknown", "smoke": "unknown", **(completed or {}),
                  "outcome": "canceled", "reason": job["stop_reason"]}
        if job.get("source"):
            self.gateway.record(job, result)
        self._finish(state, result)
        return True

    def step(self):
        with self.checkpoint.lock("state"):
            state = self.checkpoint.read()
            self._verify_context(state)
            job = state["active"]
            if job is None:
                if state["paused"]:
                    return False
                job = self._new_attempt(state)
                if job is None:
                    return False
                state["active"] = job
                self.checkpoint.save(state)
                self.checkpoint.log(f"{job['release']}: starting {job['mode']} attempt {job['id']}")
            if job["eligible"] and time.time() > job["deadline"]:
                job["eligible"] = False
                job["stop_reason"] = "attempt deadline exceeded"
                self.checkpoint.save(state)
            if not job["eligible"]:
                return self._stop_attempt(state, job)

            phase = job["phase"]
            if phase == "prepare":
                if "candidate" not in job:
                    job.update(self.gateway.plan(job))
                    self.checkpoint.save(state)
                job.update(self.gateway.prepare(job))
                self._advance(state, "dispatch")
            elif phase == "dispatch":
                self._advance(state, "run")
                self.gateway.dispatch(job)
            elif phase == "run":
                if not job.get("run"):
                    run = self.gateway.find(job)
                    if run is None:
                        return True
                    job["run"] = run["id"]
                    self.checkpoint.save(state)
                    self.checkpoint.log(f"{job['release']}: {run['html_url']}")
                result = self.gateway.result(job)
                if result is not None:
                    job["result"] = result
                    self._advance(state, "record")
            elif phase == "record":
                result = job["result"]
                self.gateway.record(job, result)
                if result["outcome"] != "passed" or job["mode"] == "validate":
                    self._finish(state, result)
                else:
                    self._advance(state, "merge")
            elif phase == "merge":
                merge = self.gateway.merged(job) or self.gateway.promote(job)
                if merge is False:
                    if not job.get("merge_waiting"):
                        job["merge_waiting"] = True
                        self.checkpoint.save(state)
                        self.checkpoint.log(f"{job['release']}: waiting for GitHub's merge gate")
                elif merge is None:
                    self._finish(state, {**job["result"], "outcome": "stale"})
                else:
                    self._finish(state, job["result"], merge)
            else:
                raise InventoryError(f"unknown checkpoint phase: {phase}")
            return True
