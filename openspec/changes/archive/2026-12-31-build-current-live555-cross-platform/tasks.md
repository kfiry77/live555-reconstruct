# Tasks

## 1. Build the current source

- [x] 1.1 Add the reusable build workflow in the release checkout with daily, `import` push, `import` manual, and reusable entry points. Validate the workflow and confirm each job checks out the same full SHA without persisted credentials or write permissions.
- [x] 1.2 Set up Linux x64, Linux ARM64, and macOS with the upstream Makefile profiles and their build dependencies. Run the generated component Makefiles in dependency order and verify the four libraries, test programs, media server, proxy server, and HLS proxy build on each runner.
- [x] 1.3 Add the MSVC compatibility config, generate the Windows `.mak` files in the disposable workspace, and build with x64 MSVC/NMake. Verify the four `.lib` outputs and native test and server `.exe` files on the hosted Windows runner; report the no-OpenSSL build scope.
- [x] 1.4 Add the MinGW compatibility config and an MSYS2 UCRT64 job that checks out with LF line endings, generates Makefiles with `genMakefiles mingw`, and builds with GCC, GNU Make, and OpenSSL. Verify the four libraries and native test and server `.exe` files on the hosted Windows runner.
- [x] 1.5 Report the commit, profile, and result for each platform. Exercise a failing build step and verify its job and the run fail without canceling the other platforms or publishing binaries.

## 2. Integrate with daily publishing

- [x] 2.1 Update the importer's overlay allowlist and archive preflight for the exact build workflow and config paths (MSVC and MinGW). In a Git fixture, verify both workflows and the config survive on `import`, published tag trees remain source-only, and conflicting upstream files or unexpected workflow additions fail.
- [x] 2.2 Pass the successful publish's exact `import` SHA to the reusable build in a separate read-only job. Verify the published SHA is used even if the branch moves, and that no-op and rejected-push cases do not start a build.
- [x] 2.3 Document trigger behavior, platform coverage, and the difference between current-source builds and historical release validation. Verify the documented manual run selects `import` and the run summaries show the described output.

## 3. Verify deployment

- [x] 3.1 With repository-owner approval, deploy the workflow and importer updates together to `import`. Confirm the manual and ordinary push build paths in GitHub Actions, confirm the daily schedule is configured independently, and verify a no-op sync still succeeds without a second build.
