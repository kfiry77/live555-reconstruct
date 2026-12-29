# LIVE555 release history

This workspace holds the tooling, not the generated release repository.

## Pinned mirror inventory

Use Python 3.12+ and Git. Fetch the archive mirror without checking out the
archived code. The inventory reads Git objects at the fixed revision, even if the
mirror branch has moved:

```sh
git init --bare work/mirror.git
git --git-dir=work/mirror.git fetch --depth=1 \
  https://github.com/museoa/live555-backups.git \
  51de9d2f9c25df0ed47ff041edff6051c2fb1632
python3 -m release_history inventory \
  --mirror work/mirror.git --cache work/archives --manifest work/manifest.json \
  --supplements supplements.json
```

The baseline lists available `live.YYYY.MM.DD.tar[.gz]` snapshots in
date order; it does not infer releases for missing years. It records the mirror
revision and path and a SHA-256 of the exact archive bytes. Cached archives
are named by their SHA-256. The command refuses to overwrite a manifest.
Letter-suffixed archive names are grouped by the date in the name: the sole
`2018.08.28a` archive declares the upstream version `2018.08.28`.

The optional supplement list records reviewed downloads and published checksums.
For VideoLAN, evidence is `contrib/src/live555/SHA512SUMS` inside the linked VLC
source release. For Debian, use the `Checksums-Sha256` line for the `.orig.tar.gz`
in the linked `.dsc`, not Debian patches. Each candidate must also declare its
release date in the upstream version header. Matching trees for one date are
coalesced; different trees stop the inventory from being frozen. The older
Debian 2005-2007 leads and VideoLAN `2013.11.26` were not included because
no matching strong published checksum or corroborating copy was established.
Years absent from the combined inventory remain gaps, not inferred releases.

Each snapshot is checksum-verified and preflighted before extraction into a
fresh temporary directory. Snapshot comparisons include bytes, executable
bits, and symlink targets, not ownership, timestamps, or empty directories.
Symlinks, including upstream links to external test media, are stored as Git
metadata without being materialized on the import host. Malformed archives or
entries that would escape extraction are rejected. Historical checkouts should
be materialized only within an isolated validation environment.

## Source-only repository

```sh
python3 -m release_history import \
  --manifest work/manifest.json --cache work/archives --output work/releases.git
git --git-dir=work/releases.git log --oneline --decorate import
```

The output is a separate bare Git repository. `import` is a linear branch;
`live.YYYY.MM.DD` tags point to unchanged upstream trees. Import constructs and
checks complete Git trees, so removed files stay removed and Git attributes do
not rewrite archived bytes. Each release gets its own commit, even when its
tree is identical to the previous release. Commit metadata is synthetic and
records archive provenance, not original authorship.

Rerun `import` with the same manifest and output to resume. It verifies the
complete imported prefix before appending anything and stops on conflicts.
Use `audit` with the same options to independently verify every tagged tree,
the linear history, the provenance, and the exact release count. The audit
also reports years with no verified snapshots between the oldest and newest
covered years; it cannot infer which other releases were made.

The [daily upstream sync](https://github.com/kfiry77/live555/actions/workflows/live555-sync-upstream.yml)
is maintained separately on the release repository's `import` branch. Its
behavior is documented in the [daily upstream sync spec](openspec/specs/daily-upstream-sync/spec.md).

## Supervising validation

The supervisor keeps its checkpoint and event log in `work/supervisor/`.
Use `python3 -m release_history status` to inspect the current release, phase,
run ID, and recorded results, and `python3 -m release_history logs` for
the event log and links to the GitHub Actions logs. Use
`python3 -m release_history stop` to pause the queue and mark the active
attempt ineligible to merge; the supervising process then reconciles and
cancels the tracked run. An unconfirmed dispatch blocks further work instead
of submitting a duplicate. An already accepted GitHub merge cannot be undone
by `stop` and is reconciled as a completed merge.

The control repository runs `.github/workflows/live555-validate.yml` on
GitHub-hosted Ubuntu 24.04 with Docker. It needs a repository variable
`LIVE555_RELEASE_REPOSITORY` (the release repository's `owner/name`) and a
secret `LIVE555_RELEASE_READ_TOKEN` with read-only access to the release
repository. The trusted workflow fetches the exact Git object without a
checkout and tests it in an unprivileged container with a read-only Git
object store, disposable build storage, and only loopback networking.
Archived build processes receive neither credential. The run logs list
toolchain packages and record build and smoke test as separate steps.

### Operator setup (no publishing is done by the importer)

1. Use two authorized private repositories: push this tooling and its workflow
   to the control repository's default branch. Create a lightweight
   `live555-ci-*` tag at that trusted workflow commit and record its full SHA.
   Configure the control repository variable and read-only secret listed above.
2. Push the audited `import` branch and `live.*` tags to the release repository
   explicitly. Bootstrap `main` with a separate empty root commit, not a
   commit from `import`. Enable merge commits and protect `main`: require the
   `LIVE555 release validation` check from your GitHub App, require branches to
   be up to date, and enforce protection for administrators. Do not grant
   bypasses or enable GitHub auto-merge for promotion PRs. If GitHub requires
   a check to be present before selecting it, the App can publish a non-passing
   setup check against the empty bootstrap commit. Use a GitHub plan that
   supports required checks on private repositories.
3. Install a GitHub App on the release repository. It needs write access to
   Checks, Contents, and Pull requests, and read access to Administration.
   Set `LIVE555_APP_KEY` to the path to its securely stored PEM (OpenSSL is
   required); do not put the key in the workspace. The supervisor refreshes
   the installation token. Set `LIVE555_CONTROL_TOKEN` through your secret
   manager to a token with Contents read and Actions write on the control
   repository only.
4. Save non-secret settings outside Git, for example `work/github.json`:

   ```json
   {
     "control_repository": "owner/control-repo",
     "release_repository": "owner/release-repo",
     "workflow_ref": "live555-ci-initial",
     "workflow_sha": "<full commit SHA>",
     "app_id": 123,
     "installation_id": 456
   }
   ```

Start the supervisor with:

```sh
python3 -m release_history run \
  --config work/github.json --manifest work/manifest.json \
  --cache work/archives --output work/releases.git
```

Use `resume` with the same arguments after a stop or interruption. Fix a
failing release on its `validation/live.YYYY.MM.DD` branch (without changing
its tag), then resume to retry the earliest blocked promotion. Later releases
can be independently validated while it is blocked. A passing promotion PR
contains the validated source and any applicable fixes, not earlier import
commits or validation records. An exit status of `2` reports pending or
blocked promotion; `0` means all releases merged. Keep the supervisor process
running while monitoring it from another terminal or agent session.

Run the local tests with `python3 -m unittest discover -s tests`.
