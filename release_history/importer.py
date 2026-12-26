import calendar
import fcntl
import json
import re
import subprocess
from contextlib import contextmanager
from datetime import date
from shutil import copyfileobj
from tempfile import TemporaryFile

from .inventory import InventoryError, git
from .snapshot import extracted, fingerprint

IMPORT_REF = "refs/heads/import"
STAGING_REF = "refs/live555/staged"
ZERO = "0" * 40
IDENTITY = "LIVE555 Archive Import <archive@example.invalid>"
TRAILER = "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"


def tag_ref(entry):
    return f"refs/tags/live.{entry['date']}"


def _init(output):
    output.mkdir(parents=True)
    result = subprocess.run(
        ["git", "init", "--bare", "--object-format=sha1", "--initial-branch=import",
         "--template=", str(output)],
        capture_output=True, check=False,
    )
    if result.returncode:
        raise InventoryError(f"{output}: git init: {result.stderr.decode(errors='replace').strip()}")


def _message(entry):
    return (
        f"Import LIVE555 {entry['date']}\n\n"
        f"Archive: {json.dumps(entry, sort_keys=True)}\n\n{TRAILER}\n"
    ).encode("ascii")


def _quoted(path):
    def quote(byte):
        if byte in (34, 92):
            return b"\\" + bytes([byte])
        if byte < 32 or byte >= 127:
            return f"\\{byte:03o}".encode()
        return bytes([byte])
    return b'"' + b"".join(map(quote, path)) + b'"'


def _data(stream, data, size):
    stream.write(f"data {size}\n".encode())
    if isinstance(data, bytes):
        stream.write(data)
    else:
        with data.open("rb") as source:
            copyfileobj(source, stream)
    stream.write(b"\n")


def tree_entries(repository, revision):
    entries = {}
    for record in git(repository, "ls-tree", "-r", "-z", "--full-tree", revision).split(b"\0"):
        if record:
            metadata, path = record.split(b"\t", 1)
            mode, _, oid = metadata.decode("ascii").split()
            entries[path] = (mode, oid)
    return entries


def _commit(repository, entry, files, parent, known_blobs):
    timestamp = calendar.timegm(date.fromisoformat(entry["date"].replace(".", "-")).timetuple())
    message = _message(entry)
    with TemporaryFile() as stream:
        stream.write(f"commit {STAGING_REF}\nmark :1\ncommitter {IDENTITY} {timestamp} +0000\n".encode())
        _data(stream, message, len(message))
        if parent:
            stream.write(f"from {parent}\n".encode())
        stream.write(b"deleteall\n")
        for path, blob in sorted(files.items()):
            source = blob.oid if blob.oid in known_blobs else "inline"
            stream.write(f"M {blob.mode} {source} ".encode() + _quoted(path) + b"\n")
            if source == "inline":
                _data(stream, blob.content, blob.size)
        stream.write(f"\nget-mark :1\nreset {STAGING_REF}\n\ndone\n".encode())
        stream.seek(0)
        result = git(repository, "fast-import", "--quiet", stdin=stream).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", result):
        raise InventoryError(f"git fast-import did not return a commit for {entry['date']}")
    if tree_entries(repository, result) != fingerprint(files):
        raise InventoryError(f"{entry['date']}: staged Git tree does not match its archive")
    return result


def _append(repository, cache, entry, parent, known_blobs):
    with extracted(cache, entry) as files:
        commit = _commit(repository, entry, files, parent, known_blobs)
    updates = (
        f"start\nupdate {IMPORT_REF} {commit} {parent or ZERO}\n"
        f"create {tag_ref(entry)} {commit}\nprepare\ncommit\n"
    ).encode()
    git(repository, "update-ref", "--stdin", input=updates)
    return commit, {blob.oid for blob in files.values()}


@contextmanager
def _lock(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.with_name(f".{output.name}.import.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InventoryError(f"{output}: another import or audit is active") from exc
        yield


def _verify_prefix(output, cache, entries):
    if (
        output.is_symlink()
        or not (output / "objects").is_dir()
        or not (output / "HEAD").is_file()
        or git(output, "rev-parse", "--is-bare-repository", "--show-object-format").splitlines()
        != [b"true", b"sha1"]
        or git(output, "symbolic-ref", "HEAD").decode().strip() != IMPORT_REF
    ):
        raise InventoryError(f"{output}: expected a dedicated SHA-1 bare repository with HEAD at import")

    refs = dict(
        line.split(" ", 1)
        for line in git(output, "for-each-ref", "--format=%(refname) %(objectname)",
                        IMPORT_REF, STAGING_REF, "refs/tags").decode().splitlines()
    )
    if STAGING_REF in refs:
        raise InventoryError(f"{output}: unexpected staging ref; refusing to overwrite it")
    tip = refs.pop(IMPORT_REF, None)
    commits = (
        git(output, "rev-list", "--first-parent", "--reverse", "--parents", tip)
        .decode().splitlines() if tip else []
    )
    if len(commits) > len(entries):
        raise InventoryError(f"{output}: import has more commits than the frozen inventory")

    expected_tags = {tag_ref(entry) for entry in entries[:len(commits)]}
    if extra := refs.keys() - expected_tags:
        raise InventoryError(f"{output}: unexpected release ref: {sorted(extra)[0]}")
    previous, known_blobs = None, set()
    for entry, commit_line in zip(entries, commits):
        oid, *parents = commit_line.split()
        tag = tag_ref(entry)
        if parents != ([previous] if previous else []) or refs.get(tag) != oid:
            raise InventoryError(f"{output}: conflicting or missing tag or parent for {tag}")
        if git(output, "show", "-s", "--format=%B", oid).rstrip(b"\n") != _message(entry).rstrip(b"\n"):
            raise InventoryError(f"{output}: archive provenance mismatch for {tag}")
        tree = tree_entries(output, oid)
        with extracted(cache, entry) as files:
            if tree != fingerprint(files):
                raise InventoryError(f"{output}: tagged tree does not match its archive for {tag}")
        previous = oid
        known_blobs = {blob for _, blob in tree.values()}
    return len(commits), previous, known_blobs


def import_history(output, cache, entries, log):
    with _lock(output):
        if output.exists() or output.is_symlink():
            completed, parent, known_blobs = _verify_prefix(output, cache, entries)
            log(f"Verified {completed} existing release commits and tags")
        else:
            _init(output)
            completed, parent, known_blobs = 0, None, set()
        for entry in entries[completed:]:
            parent, known_blobs = _append(output, cache, entry, parent, known_blobs)
            log(f"Imported live.{entry['date']} {parent}")


def audit_history(output, cache, entries):
    if not output.is_dir():
        raise InventoryError(f"{output}: release repository does not exist")
    with _lock(output):
        count, _, _ = _verify_prefix(output, cache, entries)
        if count != len(entries):
            raise InventoryError(f"{output}: verified {count}/{len(entries)} releases; import is incomplete")
    return count
