# release-history Specification

## Purpose

Reconstruct a reviewable Git history of archived LIVE555 releases while preserving the upstream snapshots and recording independent validation results.

## Requirements

### Requirement: Pinned archive inventory
The workflow SHALL enumerate every dated release archive at a pinned revision of the LIVE555 backup mirror and allow verified upstream archives from other sources to fill missing dates. Before import, it SHALL freeze the combined inventory in release-date order and record each archive's source and SHA-256. It SHALL report unresolved gaps and reject ambiguous dates rather than silently selecting an archive.

#### Scenario: The archive inventory has gaps
- **WHEN** the mirror contains dated plain and gzip-compressed tar archives with missing dates or years
- **THEN** the inventory includes both archive formats in chronological order and does not invent entries for missing releases

#### Scenario: A supplemental source fills a gap
- **WHEN** a supplemental archive is verified as an unmodified upstream snapshot for a date absent from the baseline
- **THEN** the workflow adds it in chronological order and records its source and checksum

#### Scenario: Two different snapshots claim one release date
- **WHEN** candidates claim the same release date but their upstream source trees differ
- **THEN** the workflow reports both sources and stops before importing the inventory until the conflict is resolved

### Requirement: Linear source-only release history
The workflow SHALL create one chronological import commit and one date-based tag per inventory entry in a separate Git repository. Each tagged tree SHALL match the Git-representable contents of its archive, without build output, validation records, or workflow files added by the importer.

#### Scenario: An upstream file is removed
- **WHEN** a file in the previous snapshot is absent from the next archive
- **THEN** the newer release commit records the deletion and its tagged tree does not contain the file

#### Scenario: Consecutive releases have identical source
- **WHEN** two consecutive archives have identical Git-representable contents
- **THEN** each has a distinct tagged release commit with no file changes in the later commit

### Requirement: Invalid archives do not create release tags
The workflow SHALL reject unreadable, malformed, or unsafe archives before creating a commit or tag for them, report the archive path and reason, and leave previously completed releases intact.

#### Scenario: An archive attempts to escape extraction
- **WHEN** an archive member path escapes extraction, a hard link targets an external path, or an entry descends through a symlink
- **THEN** no outside path is modified and the offending release is not tagged

#### Scenario: An upstream symlink points outside the source tree
- **WHEN** a symlink entry has a safe member path but its target is absolute or leads outside the source tree
- **THEN** the import records its exact target bytes as a Git symlink object without creating the link on the host or following its target

### Requirement: Independent per-release validation
The workflow SHALL create one validation branch per release rooted at its import tag and use GitHub Actions for the Linux build and loopback-only runtime smoke test. It SHALL keep compatibility fixes and result records separate from the tagged snapshot, and identify the exact tested revision and Actions run in each result.

#### Scenario: Build and runtime validation succeed
- **WHEN** the selected release builds and its executable answers a valid RTSP request on loopback
- **THEN** the validation branch records both checks as passed without modifying the import commit or tag

#### Scenario: A release does not build
- **WHEN** a build remains unsuccessful
- **THEN** its validation branch records the failure and marks the runtime check not run, and the workflow continues with later releases without changing the import history

#### Scenario: The built executable does not respond
- **WHEN** a release builds but exits early or fails to produce the expected RTSP response within the test timeout
- **THEN** the validation branch records a runtime failure and the tagged snapshot remains unchanged

### Requirement: Supervised release execution
The workflow SHALL run as a long-running, resumable script that processes one release at a time. It SHALL expose the active release, stage, logs, and Actions run ID when assigned. An operator or supervising agent SHALL be able to stop the active attempt, cancel its Actions run, and pause the queue. Timeouts and persistent checkpoints SHALL work without an active agent session.

#### Scenario: The agent stops during validation
- **WHEN** the agent stops the script while an Actions run is active
- **THEN** the script disables promotion for that attempt, requests cancellation of the tracked run, records its outcome, and starts no new release until explicitly resumed

#### Scenario: The script is restarted
- **WHEN** a run is resumed after interruption
- **THEN** the script reconciles its checkpoint with Git refs, Actions runs, and pull requests before resuming, without duplicating completed work or treating unknown results as success

### Requirement: Ordered promotion to main
The workflow SHALL automatically merge a release PR into protected `main` only after GitHub Actions passes the build and smoke test for the exact candidate against the current base. It SHALL not merge failed, canceled, stale, or unverified candidates. A release that has not passed and merged SHALL block later merges, but not later validation.

#### Scenario: An earlier release fails and a later release passes
- **WHEN** a later release passes while an earlier release is failed or canceled
- **THEN** the later result is recorded without merging either release out of order
- **AND** after the earlier release passes and merges, the later candidate is validated against the updated base before it can merge

#### Scenario: A candidate or its base changes after validation
- **WHEN** the candidate revision or target base differs from the successful Actions run
- **THEN** the workflow requires a fresh passing run before merging

### Requirement: History audit
The workflow SHALL report whether the complete inventory matches the import commits and tags and whether every tag has its own validation result. The report SHALL distinguish import completeness, validation outcomes, and promotion status, including the earliest release blocking `main`.

#### Scenario: All snapshots are imported with some validation failures
- **WHEN** tags match every inventory entry and each validation branch records a result, including failed results
- **THEN** the report marks the import complete and identifies releases that did not pass both checks
