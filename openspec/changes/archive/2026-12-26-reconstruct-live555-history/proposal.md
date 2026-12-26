# Proposal

## Why

The LIVE555 backup mirror provides release tarballs, not a source history that can be reviewed with Git. Reconstructing that history will make changes between available releases visible while keeping build and runtime evidence separate from the original source.

## What Changes

- Use the pinned [GitHub backup mirror](https://github.com/museoa/live555-backups/tree/trunk) as the baseline. Consult other GitHub mirrors and web archives, such as [VideoLAN's LIVE555 archive](https://download.videolan.org/contrib/live555/) and [Debian's liblivemedia source index](https://sources.debian.org/src/liblivemedia/), to fill gaps when verified upstream tarballs are available. Import the combined inventory from the oldest confirmed release and report gaps that remain.
- Produce a separate source-only Git repository with a linear import branch and one tag per unmodified snapshot. Each release commit records only the changes from its predecessor, including files removed upstream.
- Run releases one at a time through a long-running, resumable script that an agent can monitor and stop. Use GitHub Actions for the Linux build and runtime smoke test, with one validation branch per release tag for results and compatibility fixes.
- Automatically merge a release into protected `main` through a pull request only after its exact candidate passes. Failed or canceled releases do not block imports or later validation, but they block later merges until they pass. Release tags remain unchanged.

## Capabilities

### New Capabilities

- `release-history`: Reconstructs verifiable LIVE555 release history from archived snapshots and records isolated validation for each release.

### Modified Capabilities

None.

## Impact

The planning workspace will hold the release script, trusted Actions workflow, and documentation. The generated release repository will hold upstream snapshots, validation branches, and a protected `main` for passing releases. Validation and merges require authorized GitHub repositories and a Linux Actions runner. Public distribution is out of scope.
