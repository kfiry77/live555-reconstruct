# Current Source Build Delta

## Purpose

Give maintainers cross-platform compile and link results for the current upstream LIVE555 source on the public release repository's `import` branch.

## ADDED Requirements

### Requirement: Build the selected import revision
The release repository SHALL build `import` daily, on ordinary pushes to `import`, on manual runs for `import`, and after an automated import publishes a new release. Each platform SHALL build the same exact commit selected for that run.

#### Scenario: An ordinary build starts
- **WHEN** a scheduled build starts, an ordinary push updates `import`, or a maintainer starts a build on `import`
- **THEN** the workflow builds the selected `import` commit and reports its full SHA even if the branch advances during the run

#### Scenario: The daily importer publishes a new release
- **WHEN** the importer successfully publishes a new release on `import`
- **THEN** the build runs for the exact published revision even though the built-in Actions token does not emit a normal push-workflow run

#### Scenario: The daily importer makes no update
- **WHEN** an import run fails or the latest release is already present
- **THEN** it starts no import-triggered build, and the independent daily schedule remains enabled

### Requirement: Build common targets on each supported profile
The workflow SHALL compile and link the common LIVE555 libraries, test programs, media server, proxy server, and HLS proxy on Linux x64, Linux ARM64, macOS, Windows with MSVC, and Windows with MinGW-w64. Windows MSVC SHALL use the upstream Windows Makefile generator, and Windows MinGW-w64 SHALL use the upstream POSIX generator; each SHALL use hosted-runner compatibility settings.

#### Scenario: All build profiles are available
- **WHEN** a build runs for a selected revision
- **THEN** each platform attempts its Makefile build in a clean workspace and checks that the expected libraries and programs were produced

#### Scenario: One platform cannot complete the build
- **WHEN** a platform cannot configure, compile, link, or produce the expected outputs
- **THEN** that platform reports a failure, the overall run is not successful, and the other platforms can finish

### Requirement: Build without changing release state
The workflow SHALL report the selected source SHA, build profile, and outcome for each platform. It SHALL NOT publish binaries, run runtime smoke tests, modify repository refs or release tags, or affect historical validation or promotion.

#### Scenario: The cross-platform run finishes
- **WHEN** the run reports build results, including a failed build after an automated import
- **THEN** the published source and tags remain intact and the separate validation and promotion process is unaffected
