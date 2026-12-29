# Proposal

## Why

The reconstructed LIVE555 history is a point-in-time import. A daily check of the official download site keeps the public release repository current without manual imports or changes to historical tags.

## What Changes

- Run a daily GitHub Actions check in `kfiry77/live555` against the [official LIVE555 HTTPS download site](https://download.live555.com/).
- Verify the latest official archive and, if it is a new release, create an immutable `live.YYYY.MM.DD` tag on a source-only commit and fast-forward `import` to a merge commit that carries the sync files. Commit the complete snapshot on the source-only history so Git records additions, modifications, and deletions as a diff from its predecessor.
- Treat an existing date with the same source tree as a no-op, even if the archive was repacked. Report same-date source conflicts without changing any published refs.
- Run the scheduled workflow from the default `import` branch, using the checkout's repository-scoped credentials. Keep the workflow and helpers under `.github` in the release repository. The daily job does not build releases, dispatch validation, or update `main`.

## Capabilities

### New Capabilities

- `daily-upstream-sync`: Scheduled, append-only imports from the official upstream download site.

### Modified Capabilities

None.

## Impact

The public release repository owns the scheduled workflow and its Python tooling. The reconstruction repository retains the historical inventory, import, and independent validation tools. The daily check cannot recover releases that upstream superseded between runs.
