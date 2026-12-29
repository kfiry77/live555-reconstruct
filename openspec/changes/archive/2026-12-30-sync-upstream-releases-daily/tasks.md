# Tasks

## 1. Official archive discovery and verification

- [x] 1.1 Implement dated archive discovery from the official HTTPS index and verify the published checksum and embedded version date. Test invalid dates and origins, unavailable downloads, and checksum or version mismatches.
- [x] 1.2 Reuse archive preflight and snapshot fingerprints. Test extraction limits, rejection of workflow and reserved tooling paths, and preservation of source files and links.

## 2. Append-only import

- [x] 2.1 Verify the expected source diff and provenance, matching-tree no-ops, same-date conflicts, missing older dates, and inconsistent import tips using fixture repositories.
- [x] 2.2 Verify that the branch and new source-only tag publish atomically and that competing updates or a one-ref rejection leave no partial publication.

## 3. GitHub Actions and rollout

- [x] 3.1 Configure daily and manual triggers, serialized runs, checkout credentials, and summaries. Keep the workflow independent of validation and `main`.
- [x] 3.2 Deploy the workflow and tooling under `.github` on the default `import` branch and verify a successful manual run with no new release to publish.
