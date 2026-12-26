import base64
import json
import os
from datetime import datetime, timezone

from .github import CHECK, SHA, WORKFLOW, GitHubError
from .importer import IDENTITY, IMPORT_REF, TRAILER
from .inventory import InventoryError, git

RESULTS = b".live555-validation"
MAIN = "refs/heads/main"
WORKFLOW_PATH = ".github/workflows/" + WORKFLOW


class Deployment:
    def __init__(self, repository, config, control, release):
        self.repository = repository
        self.config = config
        self.control, self.release = control, release
        self.controller = "/repos/" + config["control_repository"]
        self.destination = "/repos/" + config["release_repository"]
        self.workflow = self.controller + "/actions/workflows/" + WORKFLOW
        self.url = "https://github.com/" + config["release_repository"] + ".git"

    def _request(self, method, path, data=None, *, missing=False):
        return self.release.request(method, self.destination + path, data, missing=missing)

    def _network_git(self, *args):
        auth = base64.b64encode(f"x-access-token:{self.release.token()}".encode()).decode()
        env = {
            **os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "3",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": "Authorization: Basic " + auth,
            "GIT_CONFIG_KEY_1": "http.followRedirects", "GIT_CONFIG_VALUE_1": "false",
            "GIT_CONFIG_KEY_2": "credential.helper", "GIT_CONFIG_VALUE_2": "",
        }
        for name in ("GIT_TRACE", "GIT_TRACE_CURL", "GIT_CURL_VERBOSE", "GIT_TRACE_PACKET",
                     "GIT_TRACE2", "GIT_TRACE2_EVENT", "GIT_TRACE2_PERF"):
            env.pop(name, None)
        return git(self.repository, *args, env=env, timeout=90)

    def _ref(self, ref, *, missing=False):
        result = self._request("GET", "/git/ref/" + ref.removeprefix("refs/"), missing=missing)
        if result is None:
            return None
        oid = result["object"]["sha"]
        if result["ref"] != ref or result["object"]["type"] != "commit" or not SHA.fullmatch(oid):
            raise InventoryError(f"{ref}: expected a ref pointing directly to a Git commit")
        return oid

    def _local(self, name):
        return git(self.repository, "rev-parse", "--verify", name).decode().strip()

    def _fetch(self, oid):
        try:
            git(self.repository, "cat-file", "-e", oid + "^{commit}")
        except InventoryError:
            self._network_git("fetch", "--no-tags", self.url, oid)
        if self._local(oid + "^{commit}") != oid:
            raise InventoryError(f"{oid}: GitHub did not provide the exact requested commit")

    def _push(self, ref, oid, expected=None):
        current = self._ref(ref, missing=True)
        if current == oid:
            return
        if current != expected:
            raise InventoryError(f"{ref}: remote changed; refusing to overwrite it")
        self._network_git("push", f"--force-with-lease={ref}:{expected or ''}", self.url, f"{oid}:{ref}")
        if self._ref(ref) != oid:
            raise InventoryError(f"{ref}: could not confirm the remote update")

    def _protection(self):
        data = self._request("GET", "/branches/main/protection")
        checks = data.get("required_status_checks") or {}
        if not checks.get("strict") or not any(
            c["context"] == CHECK and c["app_id"] == self.config["app_id"]
            for c in checks.get("checks", [])
        ) or not data.get("enforce_admins", {}).get("enabled"):
            raise InventoryError(f"main must enforce the up-to-date '{CHECK}' check from this GitHub App")

    def preflight(self, entries):
        control = self.control.request("GET", self.controller)
        destination = self._request("GET", "")
        if not control.get("private") or not destination.get("private"):
            raise InventoryError("the approved plan requires private GitHub repositories")
        if not destination.get("allow_merge_commit"):
            raise InventoryError("the release repository must allow merge commits")
        ref = self.control.request("GET", self.controller + "/git/ref/tags/" + self.config["workflow_ref"])
        if ref["object"]["sha"] != self.config["workflow_sha"] or ref["object"]["type"] != "commit":
            raise InventoryError("trusted workflow tag does not point directly to the configured commit")
        self.control.request("GET", self.workflow)
        self._protection()
        refs = dict(
            (ref, oid) for oid, ref in
            (line.split("\t") for line in self._network_git(
                "ls-remote", "--refs", self.url, IMPORT_REF, "refs/tags/live.*"
            ).decode().splitlines())
        )
        expected = {IMPORT_REF: self._local(IMPORT_REF)}
        expected.update({
            f"refs/tags/live.{entry['date']}": self._local(f"refs/tags/live.{entry['date']}")
            for entry in entries
        })
        if refs != expected:
            raise InventoryError("remote import and release tags must exactly match the audited local history")

    @staticmethod
    def _validation_ref(release):
        return f"refs/heads/validation/live.{release}"

    def _validation_head(self, release):
        tag = self._local(f"refs/tags/live.{release}")
        head = self._ref(self._validation_ref(release), missing=True)
        if head is None:
            if self._tree_entry(tag, RESULTS) is not None:
                raise InventoryError("archive uses the reserved validation-record directory")
            return tag
        self._fetch(head)
        common = git(self.repository, "merge-base", tag, head).decode().strip()
        if common != tag:
            raise InventoryError(f"validation branch for {release} does not descend from its import tag")
        return head

    def _ls_tree(self, oid):
        return dict(
            (name, metadata)
            for metadata, name in
            (line.split(b"\t", 1) for line in git(self.repository, "ls-tree", "-z", oid).split(b"\0") if line)
        )

    def _tree_entry(self, oid, name):
        return self._ls_tree(oid).get(name)

    def _mktree(self, entries):
        contents = b"".join(metadata + b"\t" + name + b"\0" for name, metadata in entries.items())
        return git(self.repository, "mktree", "-z", input=contents).decode().strip()

    def _source_tree(self, head):
        root = self._ls_tree(head)
        root.pop(RESULTS, None)
        return self._mktree(root)

    def source(self, release):
        return self._source_tree(self._validation_head(release))

    def _commit(self, tree, parent, message, job):
        timestamp = f"@{job['started']} +0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": timestamp, "GIT_COMMITTER_DATE": timestamp}
        return git(
            self.repository, "-c", "user.name=" + IDENTITY.split(" <")[0],
            "-c", "user.email=archive@example.invalid", "commit-tree", tree, "-p", parent,
            "--no-gpg-sign", "-F", "-", input=f"{message}\n\n{TRAILER}\n".encode(), env=env,
        ).decode().strip()

    def plan(self, job):
        head = self._validation_head(job["release"])
        source = self._source_tree(head)
        fields = {"source": source, "validation_head": head,
                  "candidate": head, "base": None}
        if job["mode"] == "promote":
            base = self._ref(MAIN)
            self._fetch(base)
            candidate = self._commit(
                source, base, f"Promote LIVE555 {job['release']}\n\nAttempt: {job['id']}", job,
            )
            fields.update({
                "candidate": candidate, "base": base,
                "branch": f"promotion/live.{job['release']}/{job['id']}",
            })
        return fields

    def prepare(self, job):
        ref = self._validation_ref(job["release"])
        if self._ref(ref, missing=True) is None:
            tag = self._local(f"refs/tags/live.{job['release']}")
            if tag != job["validation_head"]:
                raise InventoryError(f"{ref}: existing validation branch disappeared")
        self._push(ref, job["validation_head"])
        if job["mode"] == "validate":
            return {}
        self._push("refs/heads/" + job["branch"], job["candidate"])
        owner = self.config["release_repository"].split("/", 1)[0]
        pulls = list(self.release.items(self.destination + "/pulls", state="all",
                                        head=f"{owner}:{job['branch']}", base="main"))
        if len(pulls) > 1:
            raise InventoryError(f"multiple PRs found for {job['branch']}")
        pr = pulls[0] if pulls else self._request("POST", "/pulls", {
            "title": f"Promote LIVE555 {job['release']}", "head": job["branch"], "base": "main",
            "body": f"Release `live.{job['release']}`. Validation attempt: `{job['id']}`.",
        })
        if pr["head"]["sha"] != job["candidate"] or pr["state"] != "open":
            raise InventoryError(f"PR #{pr['number']} does not contain the expected open candidate")
        return {"pr": pr["number"]}

    def dispatch(self, job):
        self.control.request("POST", self.workflow + "/dispatches", {
            "ref": self.config["workflow_ref"],
            "inputs": {"attempt": job["id"], "candidate": job["candidate"],
                       "base": job["base"] or "", "workflow_sha": self.config["workflow_sha"]},
        })

    def _matches(self, job, run):
        return (
            run["event"] == "workflow_dispatch"
            and run["display_title"] == f"live555 {job['id']} {job['candidate']}"
            and run["head_sha"] == self.config["workflow_sha"]
            and run["path"].split("@", 1)[0] == WORKFLOW_PATH
            and run["run_attempt"] == 1
        )

    def find(self, job):
        since = datetime.fromtimestamp(job["started"] - 60, timezone.utc).isoformat(timespec="seconds")
        matching = [
            run for run in self.control.items(self.workflow + "/runs", "workflow_runs",
                                             event="workflow_dispatch", head_sha=self.config["workflow_sha"],
                                             created=f">={since}")
            if self._matches(job, run)
        ]
        if len(matching) > 1:
            raise InventoryError(f"more than one Actions run matches attempt {job['id']}")
        return matching[0] if matching else None

    def result(self, job):
        path = f"{self.controller}/actions/runs/{job['run']}"
        run = self.control.request("GET", path)
        if not self._matches(job, run):
            raise InventoryError(f"Actions run {job['run']} does not match its pinned attempt")
        if run["status"] != "completed":
            return None
        jobs = self.control.items(path + "/attempts/1/jobs", "jobs")
        matches = [item for item in jobs if item["name"] == "Linux release validation"]
        if len(matches) > 1:
            raise InventoryError(f"Actions run {job['run']} has duplicate validation jobs")
        steps = {step["name"]: step["conclusion"] for step in matches[0]["steps"]} if matches else {}
        build = {"success": "passed", "failure": "failed", "cancelled": "canceled"}.get(
            steps.get("Build LIVE555"), "not run"
        )
        smoke = {"success": "passed", "failure": "failed", "cancelled": "canceled"}.get(
            steps.get("Smoke test RTSP on loopback"), "not run"
        )
        conclusion = run["conclusion"]
        outcome = "passed" if conclusion == "success" and build == smoke == "passed" else (
            "canceled" if conclusion == "cancelled" else "failed"
        )
        return {"outcome": outcome, "build": build, "smoke": smoke,
                "conclusion": conclusion, "logs": run["html_url"]}

    def cancel(self, job):
        path = f"{self.controller}/actions/runs/{job['run']}/cancel"
        try:
            self.control.request("POST", path)
        except GitHubError as exc:
            if exc.status != 409 or self.result(job) is None:
                raise

    def record(self, job, result):
        ref = self._validation_ref(job["release"])
        tag = self._local(f"refs/tags/live.{job['release']}")
        current = self._ref(ref, missing=True)
        if current is None and result["outcome"] == "canceled":
            if job["validation_head"] != tag:
                raise InventoryError(f"{ref}: validation branch disappeared")
            self._push(ref, job["validation_head"])
            current = job["validation_head"]
        if current is None:
            raise InventoryError(f"{ref}: validation branch disappeared")
        self._fetch(current)
        if git(self.repository, "merge-base", tag, current).decode().strip() != tag:
            raise InventoryError(f"{ref}: validation branch no longer descends from its tag")
        name = f"{job['id']}-{result['outcome']}.json".encode()
        payload = json.dumps({
            "release": job["release"], "workflow_sha": self.config["workflow_sha"], "run": job.get("run"),
            "candidate": job["candidate"], "source_tree": job["source"], "base": job["base"],
            "validation_head": job["validation_head"], **result,
        }, indent=2, sort_keys=True).encode() + b"\n"
        oid = git(self.repository, "hash-object", "-w", "--stdin", input=payload).strip()
        root = self._ls_tree(current)
        records = self._ls_tree(root[RESULTS].split()[-1].decode()) if RESULTS in root else {}
        if existing := records.get(name):
            if existing != b"100644 blob " + oid:
                raise InventoryError(f"{ref}: conflicting result record for {job['id']}")
            return
        records[name] = b"100644 blob " + oid
        root[RESULTS] = b"040000 tree " + self._mktree(records).encode()
        tree = self._mktree(root)
        commit = self._commit(tree, current, f"Record LIVE555 validation {job['id']}", job)
        self._push(ref, commit, current)

    def _pr(self, job):
        return self._request("GET", f"/pulls/{job['pr']}")

    def _matches_pr(self, job, pr):
        return (pr["head"]["sha"] == job["candidate"] and pr["head"]["ref"] == job["branch"]
                and pr["base"]["ref"] == "main")

    def merged(self, job):
        pr = self._pr(job)
        if not pr["merged"]:
            return None
        if not self._matches_pr(job, pr):
            raise InventoryError(f"PR #{job['pr']} was merged with an unexpected candidate")
        oid = pr["merge_commit_sha"]
        self._fetch(oid)
        parents = git(self.repository, "rev-list", "-1", "--parents", oid).decode().split()
        if parents != [oid, job["base"], job["candidate"]] or self._local(oid + "^{tree}") != job["source"]:
            raise InventoryError(f"PR #{job['pr']} merged an unexpected base or source tree")
        return oid

    def _checks(self, job):
        checks = self.release.items(self.destination + f"/commits/{job['candidate']}/check-runs",
                                    "check_runs", check_name=CHECK, filter="all")
        return [
            check for check in checks if check["external_id"] == job["id"]
            and check["app"]["id"] == self.config["app_id"]
        ]

    def revoke(self, job):
        for check in self._checks(job):
            if check["conclusion"] == "success":
                self._request("PATCH", f"/check-runs/{check['id']}", {"conclusion": "cancelled"})

    def _check(self, job):
        existing = self._checks(job)
        if existing:
            if len(existing) != 1 or existing[0]["conclusion"] != "success":
                raise InventoryError("conflicting check runs on the promotion candidate")
            return
        check = self._request("POST", "/check-runs", {
            "name": CHECK, "head_sha": job["candidate"], "external_id": job["id"],
            "status": "completed", "conclusion": "success", "details_url": job["result"]["logs"],
        })
        if check["app"]["id"] != self.config["app_id"] or check["head_sha"] != job["candidate"]:
            raise InventoryError("required check was not published by the configured App on the candidate")

    def promote(self, job):
        self._protection()
        pr = self._pr(job)
        if self._ref(MAIN) != job["base"] or self.source(job["release"]) != job["source"]:
            self.revoke(job)
            return None
        if pr["state"] != "open" or not self._matches_pr(job, pr) or self.result(job) != job["result"]:
            self.revoke(job)
            return None
        self._check(job)
        if self._ref(MAIN) != job["base"]:
            self.revoke(job)
            return None
        try:
            merge = self._request("PUT", f"/pulls/{job['pr']}/merge", {
                "sha": job["candidate"], "merge_method": "merge",
            })
        except GitHubError as exc:
            if exc.status not in {405, 409}:
                raise
            pr = self._pr(job)
            if not self._matches_pr(job, pr) or self._ref(MAIN) != job["base"]:
                self.revoke(job)
                return None
            if exc.status == 405 and pr.get("mergeable_state") in {"unknown", "blocked", "unstable"}:
                return False
            raise
        if not merge["merged"]:
            raise InventoryError(f"GitHub did not merge PR #{job['pr']}: {merge['message']}")
        oid = self.merged(job)
        if not oid:
            raise InventoryError(f"GitHub reported a merge but PR #{job['pr']} has not confirmed it")
        return oid
