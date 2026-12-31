# Design

## Context

The public release checkout (`kfiry77/live555`, `import`) contains `genMakefiles`, `config.linux`, `config.macosx-bigsur`, `genWindowsMakefiles.cmd`, and `win32config`. The POSIX generator writes a root Makefile and component Makefiles. The Windows generator writes eight component `.mak` files and no root Makefile. The existing historical Windows config references `ntwin32.mak`, DevStudio, and legacy runtime libraries that cannot be assumed on a modern hosted runner.

The daily importer uses the built-in GitHub Actions token to publish, which does not start workflows listening for `push`. It also accepts only explicitly trusted files on top of tagged source; adding a second workflow without updating that check would cause the next sync to fail.

## Goals / Non-Goals

**Goals:** Use one build definition from all entry points, identify the built commit, and keep build configuration outside the tagged upstream tree.

**Non-Goals:** Cover every legacy or cross-compilation profile, build on self-hosted runners (a Raspberry Pi runner may be added later), build the optional Windows audio input component, package binaries, run server smoke tests, or gate import and promotion.

## Decisions

1. **One reusable workflow on `import`.** Add `.github/workflows/live555-build-current.yml` with an `import` push filter, a daily schedule (proposed 06:17 UTC, after the current 04:17 UTC sync schedule), manual dispatch restricted to `import`, and `workflow_call`. For direct events use the event commit, not a fresh branch lookup in each matrix job. For an automated import, return the successfully published `import` merge SHA as a structured output from the publish job. Only on that output, call the reusable workflow as a separate read-only job with that SHA. Leave the output empty on a no-op and do not call the build after a rejected push. A reusable call avoids a personal token and avoids launching builds after no-op `workflow_run` events. Scheduling is independent of import timing; a delayed import still gets its own build.
2. **Use native hosted runners and upstream Makefile families.** Build with `genMakefiles linux` on Ubuntu 24.04 for both x64 (`ubuntu-24.04`) and ARM64 (`ubuntu-24.04-arm`), and on a supported Apple Silicon macOS image with `genMakefiles macosx-bigsur`, supplying compiler and OpenSSL include/link settings for each runner. Generate the complete component set and build in dependency order. Invoke the component Makefiles directly so the top-level Makefile's network-based version check does not decide whether compilation succeeds. On Windows, initialize the Visual Studio x64 developer environment and generate the `.mak` files with `genWindowsMakefiles.cmd`. Use a checked-in, build-only MSVC compatibility config under `.github/build/` to replace the legacy config in the disposable build workspace before generation. Set the modern compiler, linker and SDK flags, and use NMake in each component directory in dependency order. Retain the upstream Windows profile's no-OpenSSL build scope; report it as such rather than presenting it as equivalent TLS coverage. Separately, build a Windows MinGW-w64 profile in MSYS2 UCRT64 with GCC, GNU Make and MSYS2's OpenSSL, using a build-only replacement for `config.mingw` with `genMakefiles mingw`. The MinGW job checks out with LF line endings so the POSIX generator and Makefiles run unchanged. It is additional coverage and not a substitute for the MSVC build. Windows has no `getifaddrs`, so both Windows profiles use LIVE555's `NO_GETIFADDRS` fallback.
3. **Carry trusted build files without changing source-tag rules.** Extend the sync overlay with the exact build workflow, MSVC config, and MinGW config paths, not a wildcard for all workflows or helpers. Reserve the build config paths against upstream collisions at archive preflight and keep rejecting upstream workflow definitions. Preserve the existing overlay checks and verify that each new tag remains source-only while the import merge carries both workflows and the build configs.
4. **Separate publishing permissions from source execution.** Run each build on an isolated hosted runner with read-only repository access, no persisted checkout credentials, and no inherited secrets. Check out the selected SHA and run generators and compilation in a disposable workspace. Fail on configuration, generator, build, or output checks; keep matrix fail-fast disabled so another platform can still report. Only logs and run summaries are retained. The importer alone can publish; a build failure cannot roll back or rewrite a published release.

## Risks / Trade-offs

- **Legacy Makefile assumptions:** Modern Xcode, MSVC, or hosted runner images may expose stale flags. Verify every runner build during implementation, keep required overrides in the build config, and surface unsupported revisions as failures rather than silently skipping a platform.
- **Runner cost:** Daily and push builds may legitimately test the same SHA. Keep timeouts per platform; do not make a green run on one platform stand in for another.
- **Scope of a green build:** Compiling the Windows no-OpenSSL profile is not evidence of TLS coverage or runtime correctness.

## Migration Plan

Apply and verify the implementation in the release repository checkout. Deploy the build workflow, trusted-overlay changes, and workflow-call wiring in one `import` update so the importer never sees an unrecognized build file or an unavailable reusable workflow. Verify a manual cross-platform build, an ordinary push, and a no-op sync on GitHub Actions; verify the exact-SHA automated publication handoff with fixtures until a live new release is available. If necessary, roll back the workflow and its importer integration together, preserving release tags and published source.
