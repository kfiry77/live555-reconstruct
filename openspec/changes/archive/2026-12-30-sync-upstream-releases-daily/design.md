# Design

## Context

The daily sync in `kfiry77/live555` originally ran from a separate `automation` default branch. The historical import command verifies every archived snapshot against a frozen manifest and local cache; the daily job instead consumes the currently published official release without that historical cache.

## Goals / Non-Goals

- **Goals:** Reuse the source fidelity checks, run the daily workflow from `import`, and make repeated, interrupted, or concurrent runs safe.
- **Non-goals:** Rebuild the historical cache on the runner, backfill missed dates, or change the separate validation and promotion system.

## Decisions

1. **Discover the latest dated archive over HTTPS.** Read the official index at `https://download.live555.com/` and choose the newest valid `live.YYYY.MM.DD.tar.gz` link on that origin. Verify it against the published latest checksum and read the date from the upstream version header. Use the dated URL so provenance is explicit. Treat upstream's SHA-1 as an integrity check, not a signature, and record a SHA-256 of the downloaded archive in the commit. Bound requests, downloaded bytes, expanded data, and member counts. If upstream changes between requests, fail on the mismatch and retry on a later run.
2. **Append from the Actions checkout.** Check out the workflow revision on `import` with its release history and tags, sparsely materializing only the workflow and `.github/release_history/`. Run the tooling from `.github`. Verify that the newest release tag is an ancestor and that the checked-out revision matches the newest tagged source plus those files. Compare a known date against its own tagged tree, not the compressed bytes or a different release's tip. Preserve file bytes, executable bits, symlink targets, and license notices. Reject upstream workflow definitions and use of the reserved tooling path. Do not depend on the frozen baseline cache or change the historical audit command.
3. **Publish only the intended refs.** Stage the source-only commit against the newest release tag and verify its tree against the preflighted snapshot. Create a merge commit with the checkout revision as first parent and the new release as second parent, and verify that the merge tree is exactly the release plus the trusted sync files. Atomically fast-forward `import` to the merge and create the new tag on the source-only commit. Do not force push or fall back to two pushes. A rejected push fails the run; a new run gets a fresh checkout and either reports a no-op or surfaces the conflict.
4. **Schedule on the `import` default branch in `kfiry77/live555`.** GitHub schedules workflows only on the default branch. Users who want an exact upstream snapshot can select a release tag. Support `schedule` and `workflow_dispatch`, serialize runs, and use the checkout action's repository-scoped `GITHUB_TOKEN` with `contents: write` only in the publishing job. Do not pass it to upstream requests or configure custom Git credentials. The run summary reports the upstream date and whether it imported, was already current, or failed.

## Risks / Trade-offs

- Upstream may replace a release before the next poll. The job cannot recover releases it never saw.
- GitHub may delay or disable scheduled runs, including for inactive public repositories. A manual trigger is available in Actions.
- Branch or tag rules may reject the atomic push. Keep protections in place and surface the rejection; do not bypass them or leave a partially published release.

## Migration and Rollout

Add only the workflow and trusted tooling on top of the existing `import` tip, and set `import` as the default. Run a manual check and, if a new release is available, verify that its tag points to the source-only second parent of the new branch tip. When the latest release is already tagged, verify that the run reports a no-op. Retire `automation` only after verifying the new setup and checking that it is no longer needed. To pause the sync, disable the workflow or remove its schedule; retain all published source commits and tags.

The relocated workflow succeeded on `import` in [the manual verification run](https://github.com/kfiry77/live555/actions/runs/52634299912). That run exercised the already-imported path; new-release publication and conflict handling were verified with local Git repositories.
