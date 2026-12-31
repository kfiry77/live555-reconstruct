# Spec Delta

## ADDED Requirements

### Requirement: Build natively on a self-hosted Raspberry Pi
The release repository SHALL build `import` natively on a self-hosted 64-bit Raspberry Pi OS worker. It SHALL use the upstream Raspberry Pi Makefile profile, with only the compatibility settings needed for the current source to compile, and check the same libraries and programs as the hosted builds. The worker SHALL build each selected commit in a clean workspace and report the full SHA, profile, and result.

#### Scenario: The Pi worker builds a selected revision
- **WHEN** a Pi build runs for an `import` commit
- **THEN** the worker builds that exact commit from a clean checkout and reports whether the expected libraries and programs were produced

#### Scenario: The Pi toolchain is incomplete
- **WHEN** a required compiler or build tool is missing on the worker
- **THEN** the Pi build fails with a message naming the missing tool and does not install software itself

### Requirement: Run Pi builds only from trusted events
The Pi build SHALL run only from the daily schedule, ordinary pushes to `import`, and manual runs on `import` in `kfiry77/live555`. It SHALL NOT run for pull requests or other refs. It SHALL check out without persisted credentials, have read-only repository access, and use no repository secrets.

#### Scenario: An ordinary Pi build starts
- **WHEN** the Pi schedule fires, an ordinary push updates `import`, or a maintainer starts the Pi build on `import`
- **THEN** the Pi worker builds the selected `import` commit

#### Scenario: An untrusted ref requests the Pi build
- **WHEN** the Pi workflow starts for a ref other than `import` or in another repository
- **THEN** no job is sent to the Pi worker

#### Scenario: The daily importer publishes a new release
- **WHEN** the importer publishes a new release on `import`
- **THEN** the importer does not wait for the Pi worker, and the next scheduled Pi build covers the published commit

### Requirement: Keep the Pi build optional
The Pi build SHALL run independently of the hosted cross-platform build and the daily sync. Its failure, delay, or unavailable worker SHALL NOT change their results or hold them up. At most one Pi build SHALL wait for the worker at a time.

#### Scenario: The Pi worker is offline
- **WHEN** Pi builds are requested while no matching worker is online
- **THEN** the hosted builds and the daily sync finish as usual, and only the newest pending Pi build stays queued

#### Scenario: The Pi build fails
- **WHEN** the Pi build cannot configure, compile, link, or produce the expected outputs
- **THEN** the Pi run fails without changing the hosted build result, published source, tags, or release validation
