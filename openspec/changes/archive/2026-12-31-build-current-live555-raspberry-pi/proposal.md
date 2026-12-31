# Proposal

## Why

The current-source build covers hosted Linux ARM64, but no Raspberry Pi hardware or Raspberry Pi OS toolchain. Upstream ships a dedicated `config.raspberrypi` profile, and it gets no compile feedback. A maintainer-owned Raspberry Pi can provide native results without cross-compilation or emulation.

## What Changes

- Add a separate GitHub Actions workflow in `kfiry77/live555` that builds the current `import` source natively on a self-hosted runner labelled `self-hosted-rpi64`. The runner is a 64-bit (aarch64) Raspberry Pi OS host.
- Build with the upstream `genMakefiles raspberrypi` profile. That profile excludes OpenSSL, so the Pi build does too. Check the same libraries and programs as the other current-source builds.
- Run daily, on ordinary pushes to `import`, and on manual runs for `import`. A release imported by the daily sync is picked up by the next scheduled Pi build. The sync does not wait for the Pi.
- Keep the Pi build optional. Its result, or a missing or offline worker, does not change the status or duration of the existing five-platform build or the daily sync.
- Accept only trusted events on the self-hosted runner. Document the runner and repository settings this public repository needs.
- Allow the new workflow in the importer's trusted overlay so daily imports keep it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `current-source-build`: Adds an optional native Raspberry Pi build on a self-hosted worker, its trusted triggers, and its isolation from the hosted builds.

## Impact

- Release repository `kfiry77/live555`, `import` branch: new `.github/workflows/live555-build-raspberry-pi.yml`, the importer's trusted file list and tests, and `.github/build/README.md`.
- Operations: the repository owner registers and maintains the Pi runner under a dedicated unprivileged account with the build tools preinstalled. Runs stay queued while the worker is offline.
- No change to release tags, published sources, historical validation, or the hosted build matrix.
