# Tasks

## 1. Archive Inventory and Extraction

- [x] 1.1 Implement and document the pinned baseline inventory with source locations, validated dates, and SHA-256 checksums. Test plain and compressed tarballs and ordering across year gaps.
- [x] 1.2 Implement fresh, preflighted extraction and snapshot comparison. Test byte and executable-bit fidelity, record external symlink targets without materializing them, and verify unsafe or malformed entry paths cannot write outside staging or produce release refs.
- [x] 1.3 Check VideoLAN, Debian's original source archives, and other GitHub or web archives for missing releases. Document the evidence for accepted gap fillers and freeze the combined manifest. Test that a verified missing date is added, matching copies are coalesced, and conflicting source trees stop the import.

## 2. Source-Only Git Import

- [x] 2.1 Implement commits and tags in the dedicated output repository and document its branch and tag naming. Verify a fixture sequence produces one linear commit and tag per archive, including deletions, intentional ignored files, and identical snapshots.
- [x] 2.2 Implement safe resume and provenance checks. Verify an interrupted fixture import resumes without rewriting completed refs and stops on conflicts.

## 3. Supervised Script and GitHub Actions

- [x] 3.1 Implement and document the one-release-at-a-time script with persistent checkpoints, status, logs, stop, and resume. Test cancellation, timeout, restart, and unknown remote state; verify a stopped attempt cannot promote and starts no new release.
- [x] 3.2 Implement the trusted GitHub Actions workflow with an isolated Linux build and bounded loopback RTSP smoke test. Document runner prerequisites and verify that a valid response passes while early exit, incorrect response, and timeout do not.
- [x] 3.3 Implement dispatch, run reconciliation, and tag-rooted validation records. Verify a result is tied to its exact attempt and revision, a failed build skips the smoke test, and a branch-local fix leaves import tags unchanged.

## 4. Ordered Promotion

- [x] 4.1 Implement and document promotion PRs from protected `main` and the trusted required check. Verify only the exact passing candidate can merge, including its fixes and deletions but not archival ancestors or validation records; verify head or base changes require revalidation.
- [x] 4.2 Test a failed or canceled release followed by a passing release. Verify the latter can finish validation but neither can merge out of order; after the blocker passes and merges, verify the later PR is retested against the new base before merging.

## 5. Full Archive Run

- [x] 5.1 Run the importer against the frozen combined manifest and verify archive-to-tag tree equality, provenance, ordering, and exact commit and tag counts. Report gaps that remain.
- [ ] 5.2 Run the supervised script against the authorized GitHub repositories. Verify one result branch per tag and report import completeness, build and smoke-test outcomes, promotion status, and the earliest release blocking `main`.
