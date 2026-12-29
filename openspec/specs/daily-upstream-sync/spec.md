# daily-upstream-sync Specification

## Purpose

Keep the public release repository current with verified upstream LIVE555 snapshots without changing historical tags or triggering release validation.

## Requirements

### Requirement: Daily official upstream check
The release repository SHALL check the official LIVE555 HTTPS download site daily from its default `import` branch. The workflow and tooling SHALL reside under `.github` and use the Actions checkout's repository-scoped credentials without a personal token. The check SHALL verify the latest dated archive's upstream checksum and embedded release date and preflight it without executing its contents.

#### Scenario: The official download is invalid or unavailable
- **WHEN** discovery or download fails, the published checksum does not match, the archive date disagrees with its metadata, or archive preflight fails
- **THEN** the run reports the failure and leaves all published refs unchanged

### Requirement: Scheduled import is append-only
For an untagged release newer than the latest tagged release, the workflow SHALL atomically publish a source-only commit under its new date-based tag and fast-forward `import` to a merge commit containing that release and the trusted sync files. The source-only commit SHALL descend directly from the previous release and record the official archive URL and SHA-256. The workflow SHALL NOT rewrite existing tags, modify `main` or validation branches, or dispatch release validation.

#### Scenario: A verified newer release is available
- **WHEN** upstream publishes a verified release whose date is newer than the last imported date
- **THEN** the workflow creates a commit and tag pointing to the verified snapshot, preserving deletions as well as additions and changes
- **AND** the branch and tag become visible together without updating any other ref

#### Scenario: The release is already imported
- **WHEN** the archive date has an existing tag with the same source tree, even if the compressed bytes differ
- **THEN** the run reports that it is up to date and creates no commits or tags

#### Scenario: The official archive conflicts with an existing tag
- **WHEN** an existing release tag for the same date points to a different source tree
- **THEN** the run fails visibly and leaves all published refs unchanged

#### Scenario: A missing release predates the latest tagged release
- **WHEN** the latest upstream archive is older than the latest tagged release and has no matching tag
- **THEN** the run reports that the date cannot be appended and does not insert a commit into existing history

#### Scenario: Another writer updates the target
- **WHEN** `import` advances or the target tag is created after the run inspects the remote
- **THEN** the run cannot overwrite the competing update or publish a partial release
