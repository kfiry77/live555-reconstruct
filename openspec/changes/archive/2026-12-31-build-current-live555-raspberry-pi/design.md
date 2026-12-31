# Design

## Context

On `import` in `kfiry77/live555`, `.github/workflows/live555-build-current.yml` builds five hosted profiles. It also runs as a reusable workflow from `live555-sync-upstream.yml` after a release is published. The importer keeps only the workflow and build-tool paths listed in `TRUSTED_FILES` (`.github/release_history/daily.py`) and `BUILD_TOOLS` (`snapshot.py`). An unexpected workflow file makes the import fail. Upstream includes `config.raspberrypi`: `cc`/`c++`, `-std=c++20`, `-DNO_OPENSSL=1`, and `-DNO_STD_LIB=1`. The repository is public and owned by a personal account, so self-hosted runner groups and workflow restrictions are not available.

## Goals / Non-Goals

**Goals:**
- Build the current source natively on the owner's 64-bit Raspberry Pi OS worker using the upstream Pi profile.
- Keep the hosted matrix, the daily sync, and the importer's handoff unaffected by the Pi's availability.

**Non-Goals:**
- 32-bit (armhf) Pi OS, cross-compilation, or emulation.
- OpenSSL support on the Pi. The upstream profile disables it.
- Running programs, publishing binaries, or provisioning the Pi from the workflow.

## Decisions

1. **Separate workflow file `.github/workflows/live555-build-raspberry-pi.yml`.** A job inside `live555-build-current.yml` would make every hosted run wait on, or fail because of, the Pi. `continue-on-error` would hide failures and still hold the run while the worker is offline. A separate workflow gives the Pi its own status and queue.

2. **Triggers: `schedule` (06:47 UTC), `push` to `import`, and `workflow_dispatch`.** Guard the job with `github.repository == 'kfiry77/live555' && github.ref == 'refs/heads/import'` so no other ref or fork reaches the runner. The sync does not call this workflow. A `workflow_call` would keep the sync run waiting while the Pi is offline. A `workflow_run` trigger would also start after no-op syncs. A new release is therefore built at the next daily schedule. This is acceptable for an optional platform.

3. **Runner selection: `runs-on: [self-hosted, self-hosted-rpi64]`.** The custom label is the one the owner registers. `self-hosted` keeps the job off hosted runners.

4. **Queue limit: `concurrency: { group: live555-build-raspberry-pi, cancel-in-progress: false }`.** GitHub keeps one running and one pending run per group and replaces an older pending run with a newer one. A build already in progress is never cancelled. GitHub fails a self-hosted job that waits about 24 hours without a runner, which bounds a long outage.

5. **Build steps follow the hosted GNU job.** Validate a 40-character `SOURCE_SHA` (`github.sha`). Check out with `actions/checkout` pinned to the same SHA, `persist-credentials: false`, and the default `clean: true`, so leftover build files are removed with `git clean -ffdx`. Verify `HEAD`. Then check for `cc`, `c++`, `make`, and `ar` and fail with the name of any missing tool. Never use `sudo` or a package manager. Run `sh ./genMakefiles raspberrypi` and `make -C <component> -j "$(nproc)" CPPFLAGS="-include limits.h" all` for the same eight components. The forced include is needed because the profile's `-DNO_STD_LIB=1` removes the transitive `<limits.h>` that `liveMedia/MatroskaFile.cpp` needs for `UINT_MAX`. Without it, the 2026.12.29 source fails with GCC 12. The profile's flag files already pass `$(CPPFLAGS)` to both C and C++, so the upstream file needs no change. Check the same eight outputs and write a step summary. Use `permissions: contents: read` and `timeout-minutes: 60`, because the Pi is slower than hosted runners.

6. **Trusted overlay.** Add the new workflow path to `TRUSTED_FILES`. Extend `test_build_sync.py` so the fixture overlay includes it and an archive that tries to supply it is rejected. Workflow paths in archives are already rejected by name.

## Risks / Trade-offs

- [Public repository with a self-hosted runner: a fork pull request could add its own workflow targeting `self-hosted-rpi64`] → Set the repository to require approval for fork-PR workflows from all outside collaborators. Run the runner as a dedicated unprivileged user without sudo, secrets, or credentials on the host. Keep the Pi on a network segment without access to sensitive hosts. Document all of this in `.github/build/README.md`.
- [A persistent runner's state carries between jobs] → Clean checkout, no installs from the workflow, and the account has no privileges. Recommend registering the runner as `--ephemeral` with a re-registration service if stronger isolation is needed later.
- [New releases wait for the next Pi schedule] → Accepted. A manual run on `import` builds immediately.
- [The Pi's GCC may lack C++20 support] → Pi OS Bookworm ships GCC 12, which supports `-std=c++20`. The README states this minimum.

## Migration Plan

Deploy the workflow, importer allowlist, tests, and README together in one `import` commit so the next sync keeps the new workflow. The owner registers the runner with the `self-hosted-rpi64` label and changes the fork-PR approval setting before or with deployment. Rollback removes the workflow and its allowlist entry together. Tags and published sources are not touched.
