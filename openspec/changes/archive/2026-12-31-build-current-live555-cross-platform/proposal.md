# Proposal

## Why

The public `import` branch stays current, but the daily importer does not compile what it publishes. A cross-platform build will give maintainers prompt feedback when the current upstream code fails on any supported runner.

## What Changes

- Add a compile-only GitHub Actions workflow for `kfiry77/live555` that builds the current `import` source on Linux x64, Linux ARM64, macOS, Windows with MSVC, and Windows with MinGW-w64, using the upstream Makefile families.
- Run daily, on ordinary pushes to `import`, on manual requests for `import`, and after a successful automated import of a new release. Build the exact triggering revision on every platform.
- Report each platform's result independently. Do not publish binaries, run runtime smoke tests, promote releases, or write to repository refs from the build.

## Capabilities

### New Capabilities

- `current-source-build`: Cross-platform compile feedback for the release repository's current `import` source.

### Modified Capabilities

None. The daily sync still publishes verified source independently of build outcomes, and the historical validation and promotion workflow remains separate.

## Impact

- Deployment targets the release repository's `import` branch, not the reconstruction repository. It adds a workflow under `.github/workflows` and coordinates with the existing daily importer.
- Uses hosted Linux (x64 and ARM64), macOS, and Windows runners, native compilers and build tools, MSYS2 for MinGW-w64, and required build dependencies. The checked-in Windows Makefile config predates modern MSVC, and the checked-in MinGW config needs modern library and interface settings; both need build-only compatibility configurations. Self-hosted targets such as Raspberry Pi are out of scope for this change.
- Does not require a separate build branch, a personal token, or any changes to upstream snapshots.
