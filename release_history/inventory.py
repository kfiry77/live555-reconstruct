import hashlib
import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

MIRROR_URL = "https://github.com/museoa/live555-backups"
MIRROR_REVISION = "51de9d2f9c25df0ed47ff041edff6051c2fb1632"
ARCHIVE_PATH = re.compile(
    r"yearly/([0-9]{4})/live\.([0-9]{4}\.[0-9]{2}\.[0-9]{2})[a-z]?\.tar(?:\.gz)?"
)


class InventoryError(Exception):
    pass


def git(repository, *args, stdout=subprocess.PIPE, stdin=None, input=None, env=None, timeout=None):
    location = (
        ["--git-dir", str(repository)]
        if (repository / "HEAD").is_file() and (repository / "objects").is_dir()
        else ["-C", str(repository)]
    )
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", *location, *args],
            stdout=stdout, stderr=subprocess.PIPE, stdin=stdin, input=input,
            env=env, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise InventoryError(f"{repository}: git {args[0]} timed out") from exc
    if result.returncode:
        error = result.stderr.decode(errors="replace").strip()
        raise InventoryError(f"{repository}: git {args[0]} exited {result.returncode}: {error}")
    return result.stdout


def _release_dates(tree):
    releases = {}
    for record in tree.decode("utf-8", errors="surrogateescape").split("\0"):
        if not record:
            continue
        metadata, path = record.split("\t", 1)
        mode, kind, oid = metadata.split()
        match = ARCHIVE_PATH.fullmatch(path)
        if match is None:
            continue
        year, release = match.groups()
        try:
            parsed = date.fromisoformat(release.replace(".", "-"))
        except ValueError as exc:
            raise InventoryError(f"{path}: invalid release date") from exc
        if int(year) != parsed.year or kind != "blob" or mode not in {"100644", "100755"}:
            raise InventoryError(f"{path}: expected a regular archive in its release year")
        if release in releases:
            raise InventoryError(f"ambiguous release {release}: {releases[release][0]} and {path}")
        releases[release] = (path, oid)
    if not releases:
        raise InventoryError("the pinned mirror contains no dated release archives")
    return sorted(releases.items())


def sha256(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def cache_archive(cache, write):
    cache.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache) as temp:
        write(temp.file)
        temp.flush()
        temp.seek(0)
        digest = sha256(temp)
        target = cache / digest
        try:
            os.link(temp.name, target)
        except FileExistsError:
            with target.open("rb") as existing:
                if sha256(existing) != digest:
                    raise InventoryError(f"{target}: cached archive SHA-256 mismatch")
    return digest


def mirror_entries(mirror, cache, revision=MIRROR_REVISION):
    name = git(mirror, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    if name != revision:
        raise InventoryError(f"expected a full pinned commit ID, got {revision}")
    tree = git(mirror, "ls-tree", "-rz", name, "--", "yearly/")
    entries = []
    for release, (path, oid) in _release_dates(tree):
        digest = cache_archive(cache, lambda stream: git(mirror, "cat-file", "blob", oid, stdout=stream))
        entries.append({
            "date": release,
            "source": {"url": MIRROR_URL, "revision": name, "path": path},
            "sha256": digest,
        })
    return entries


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise InventoryError(f"{path}: {exc}") from exc


def read_manifest(path):
    data = read_json(path)
    entries = data.get("releases") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise InventoryError(f"{path}: expected a nonempty release inventory")
    previous = ""
    for entry in entries:
        if not isinstance(entry, dict):
            raise InventoryError(f"{path}: expected a release record")
        release, digest, source = (entry.get(key) for key in ("date", "sha256", "source"))
        if not isinstance(release, str) or not re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}", release):
            raise InventoryError(f"{path}: invalid release date {release!r}")
        try:
            date.fromisoformat(release.replace(".", "-"))
        except ValueError as exc:
            raise InventoryError(f"{path}: invalid release date {release}") from exc
        if release <= previous:
            raise InventoryError(f"{path}: inventory must have unique dates in chronological order")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise InventoryError(f"{path}: invalid SHA-256 for {release}")
        if not isinstance(source, dict) or not isinstance(source.get("url"), str) or not source["url"]:
            raise InventoryError(f"{path}: missing archive source for {release}")
        previous = release
    return entries


def freeze(path: Path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as temp:
        json.dump({"releases": entries}, temp, indent=2)
        temp.write("\n")
        temp.flush()
        os.fsync(temp.fileno())
        try:
            os.link(temp.name, path)
        except FileExistsError as exc:
            raise InventoryError(f"{path}: manifest already exists; refusing to replace it") from exc
