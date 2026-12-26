import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from release_history.deployment import MAIN, WORKFLOW_PATH, Deployment
from release_history.importer import import_history
from release_history.inventory import InventoryError, git
from test_snapshot import archive_bytes, fixture_entry


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.control, self.release = Mock(), Mock()
        self.config = {
            "control_repository": "owner/control", "release_repository": "owner/releases",
            "workflow_sha": "a" * 40, "workflow_ref": "live555-ci-one", "app_id": 123,
        }
        self.gateway = Deployment(Path("unused.git"), self.config, self.control, self.release)
        self.job = {
            "id": "b" * 32, "release": "2006.03.16", "candidate": "c" * 40,
            "run": 12, "base": "d" * 40, "source": "e" * 40,
            "branch": "promotion/live.2006.03.16/attempt", "pr": 1, "started": 1710000000,
        }
        self.run = {
            "id": 12, "event": "workflow_dispatch", "run_attempt": 1,
            "display_title": f"live555 {self.job['id']} {self.job['candidate']}",
            "head_sha": self.config["workflow_sha"], "path": WORKFLOW_PATH,
            "status": "completed", "conclusion": "success", "html_url": "https://github.com/example/run",
        }

    def test_ignores_unrelated_runs_and_rejects_unmatched_run_read(self):
        other = {**self.run, "run_attempt": 2, "id": 13}
        candidate = {**self.run, "display_title": "some other candidate", "id": 14}
        self.control.items.return_value = [other, self.run, candidate]
        self.assertEqual(self.gateway.find(self.job)["id"], 12)
        self.control.request.return_value = candidate
        with self.assertRaisesRegex(InventoryError, "does not match its pinned attempt"):
            self.gateway.result(self.job)

    def test_failed_build_records_smoke_as_not_run_and_cannot_pass(self):
        self.control.request.return_value = {**self.run, "conclusion": "failure"}
        self.control.items.return_value = [{
            "name": "Linux release validation",
            "steps": [
                {"name": "Build LIVE555", "conclusion": "failure"},
                {"name": "Smoke test RTSP on loopback", "conclusion": "skipped"},
            ],
        }]
        result = self.gateway.result(self.job)
        self.assertEqual((result["outcome"], result["build"], result["smoke"]),
                         ("failed", "failed", "not run"))

    def test_promotion_rejects_stale_head_or_base_and_merges_only_passing_candidate(self):
        result = {"outcome": "passed", "build": "passed", "smoke": "passed"}
        job = {**self.job, "result": result}
        pr = {"state": "open", "head": {"sha": job["candidate"], "ref": job["branch"]},
              "base": {"ref": "main"}}
        with (
            patch.object(self.gateway, "_ref") as ref,
            patch.object(self.gateway, "_pr") as read_pr,
            patch.object(self.gateway, "source", return_value=job["source"]),
            patch.object(self.gateway, "result", return_value=result),
            patch.object(self.gateway, "_check") as check,
            patch.object(self.gateway, "_protection"),
            patch.object(self.gateway, "revoke"),
            patch.object(self.gateway, "_request", return_value={"merged": True}) as request,
            patch.object(self.gateway, "merged", return_value="merged-oid"),
        ):
            ref.return_value = job["base"]
            read_pr.return_value = {**pr, "head": {**pr["head"], "sha": "f" * 40}}
            self.assertIsNone(self.gateway.promote(job))
            read_pr.return_value = pr
            ref.return_value = "f" * 40
            self.assertIsNone(self.gateway.promote(job))
            check.assert_not_called()
            request.assert_not_called()
            ref.return_value = job["base"]
            self.assertEqual(self.gateway.promote(job), "merged-oid")
            check.assert_called_once_with(job)
            request.assert_called_once_with("PUT", "/pulls/1/merge",
                                           {"sha": job["candidate"], "merge_method": "merge"})

    def test_validation_records_are_tag_rooted_and_promotion_excludes_them(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache, repo = root / "cache", root / "release.git"
            entry = fixture_entry(cache, archive_bytes({"live/file": b"new"}), "2006.03.16")
            import_history(repo, cache, [entry], lambda _: None)
            self.gateway.repository = repo
            tag = git(repo, "rev-parse", "refs/tags/live.2006.03.16").decode().strip()
            reference = "refs/heads/validation/live.2006.03.16"
            blob = git(repo, "hash-object", "-w", "--stdin", input=b"old main").strip()
            base_tree = git(repo, "mktree", input=b"100644 blob " + blob + b"\tobsolete\n").decode().strip()
            base = git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                       "commit-tree", base_tree, "-m", "Initial base").decode().strip()
            git(repo, "update-ref", MAIN, base)
            git(repo, "update-ref", reference, tag)
            refs = {MAIN: base, reference: tag}

            def write_ref(ref, revision, expected):
                self.assertEqual(refs[ref], expected)
                refs[ref] = revision
                git(repo, "update-ref", ref, revision, expected)

            with (
                patch.object(self.gateway, "_ref", side_effect=lambda ref, **_: refs.get(ref)),
                patch.object(self.gateway, "_push", side_effect=write_ref) as push,
            ):
                job = {**self.job, "mode": "validate", "started": 1710000000}
                job.update(self.gateway.plan(job))
                result = {"outcome": "failed", "build": "failed", "smoke": "not run"}
                self.gateway.record(job, result)
                self.gateway.record(job, result)
                push.assert_called_once()
                name = f"{reference}:.live555-validation/{job['id']}-failed.json"
                self.assertEqual(json.loads(git(repo, "show", name))["candidate"], tag)
                self.assertEqual(git(repo, "rev-parse", reference + "^").decode().strip(), tag)
                fix = git(repo, "hash-object", "-w", "--stdin", input=b"compatibility fix").strip()
                prior = refs[reference]
                root_entries = self.gateway._ls_tree(prior)
                root_entries[b"file"] = b"100644 blob " + fix
                fixed = self.gateway._commit(self.gateway._mktree(root_entries), prior, "Fix build", job)
                write_ref(reference, fixed, prior)
                promotion = self.gateway.plan({**job, "mode": "promote"})
                self.assertEqual(git(repo, "rev-parse", promotion["candidate"] + "^").decode().strip(), base)
                self.assertEqual(git(repo, "ls-tree", "--name-only", promotion["candidate"]).strip(), b"file")
                self.assertEqual(git(repo, "show", promotion["candidate"] + ":file"), b"compatibility fix")
                self.assertEqual(git(repo, "show", tag + ":file"), b"new")
            self.assertEqual(git(repo, "rev-parse", "refs/tags/live.2006.03.16").decode().strip(), tag)
