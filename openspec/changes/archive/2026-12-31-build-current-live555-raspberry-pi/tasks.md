# Tasks

## 1. Pi build workflow

- [x] 1.1 In the release checkout (`kfiry77/live555`, `import`), add `.github/workflows/live555-build-raspberry-pi.yml` with schedule, `import` push, and manual triggers; the repository/ref guard; `runs-on: [self-hosted, self-hosted-rpi64]`; read-only permissions; the single-pending concurrency group; and a 60-minute timeout. Verify with `actionlint` (or a YAML parse) that there are no `pull_request` triggers, no `workflow_call`, and no secrets referenced.
- [x] 1.2 Add the build steps: validate the full SHA, check out with the pinned `actions/checkout` (`persist-credentials: false`, clean), verify `HEAD`, check for `cc`/`c++`/`make`/`ar` without installing, run `genMakefiles raspberrypi` and the eight component builds with `CPPFLAGS="-include limits.h"`, check the eight outputs, and always write a step summary with SHA, profile, and result. Verify in a `debian:bookworm` (GCC 12) container on this host that the extracted steps build the current `import` source and that removing `make` from `PATH` fails with the tool's name. The aarch64 build is verified on the real Pi in 3.1.

## 2. Importer integration and documentation

- [x] 2.1 Add `.github/workflows/live555-build-raspberry-pi.yml` to `TRUSTED_FILES` in `.github/release_history/daily.py`. Extend `test_build_sync.py` so the fixture overlay includes the new workflow and an archive supplying it is rejected. Verify with `cd .github && python3 -m unittest release_history.test_build_sync`.
- [x] 2.2 Update `.github/build/README.md` with the Pi profile (64-bit Pi OS, `genMakefiles raspberrypi` with the `-include limits.h` workaround, no OpenSSL, GCC 12+), the triggers, its optional status and queue behaviour, how to run it manually, and the runner setup: the `self-hosted-rpi64` label, a dedicated unprivileged account with build tools preinstalled, no secrets, network isolation, and fork-PR approval for all outside collaborators. Verify that the README's links point to existing files and that the manual-run steps match the workflow name.

## 3. Deploy and verify

- [x] 3.1 With repository-owner approval, confirm the Pi runner is registered online with the `self-hosted-rpi64` label and that fork-PR workflows require approval for all outside collaborators. Push sections 1–2 together to `import`. Confirm the push run builds on the Pi with all eight outputs, and that the hosted build run for the same commit succeeds independently.
- [x] 3.2 Start a manual Pi run on `import` and confirm that it succeeds (runs 53023228269 and 53024220109, the latter on the systemd service). Confirm that a Pi run waiting for the runner does not hold up the hosted build: push run 53020073692 waited from 18:49 to 19:06 UTC while hosted run 53020073889 finished at 18:52. The two-pending/sync outage drill was waived by the owner; the single-pending behaviour relies on GitHub's concurrency semantics.
